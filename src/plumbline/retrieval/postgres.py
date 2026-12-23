"""Hybrid search in PostgreSQL: vector similarity and full text, merged by rank."""

from importlib.resources import files
from uuid import UUID

import psycopg

from plumbline.domain.chunking import Chunk, chunk_file
from plumbline.providers.base import Embedder
from plumbline.retrieval.base import Query

SEARCH = """
WITH pool AS MATERIALIZED (
    SELECT id, path, start_line, text, embedding, words FROM chunks
    WHERE run_id IS NOT DISTINCT FROM %(run)s AND (%(paths)s = '' OR path ~* %(paths)s)
),
near AS (
    SELECT id, row_number() OVER (ORDER BY embedding <=> %(vector)s::vector, id) AS place
    FROM pool ORDER BY place LIMIT 30
),
query AS (
    SELECT to_tsquery('simple', nullif(string_agg(quote_literal(lexeme), ' | '), '')) AS q
    FROM unnest(to_tsvector('simple', %(text)s))
    WHERE ts_lexize('english_stem', lexeme) <> '{}'  -- skips words like "the" and "how"
),
matching AS (
    SELECT id, row_number() OVER (ORDER BY ts_rank_cd(words, q) DESC, id) AS place
    FROM pool, query WHERE words @@ q ORDER BY place LIMIT 30
)
SELECT path, start_line, text
FROM pool
LEFT JOIN near USING (id)
LEFT JOIN matching USING (id)
WHERE near.id IS NOT NULL OR matching.id IS NOT NULL
ORDER BY coalesce(1.0 / (60 + near.place), 0) + coalesce(1.0 / (60 + matching.place), 0) DESC, id
LIMIT %(limit)s
"""


class PostgresRetriever:
    def __init__(self, conn: psycopg.Connection, embedder: Embedder) -> None:
        self._conn = conn
        self._embedder = embedder

    def index(self, run_id: UUID | None, chunks: list[Chunk]) -> None:
        vectors = self._embedder.embed([f"{c.path}\n{c.text}" for c in chunks])
        with self._conn.transaction(), self._conn.cursor() as cur:
            cur.execute("DELETE FROM chunks WHERE run_id IS NOT DISTINCT FROM %s", (run_id,))
            cur.executemany(
                "INSERT INTO chunks (run_id, path, start_line, text, embedding) "
                "VALUES (%s, %s, %s, %s, %s::vector)",
                [
                    (run_id, c.path, c.start_line, c.text.replace("\0", ""), str(v))
                    for c, v in zip(chunks, vectors, strict=True)
                ],
            )

    def index_guides(self) -> bool:
        """Load the guides, only when they changed."""
        folder = files("plumbline") / "knowledge"
        chunks = [
            chunk
            for f in sorted(folder.iterdir(), key=lambda f: f.name)
            if f.name.endswith(".md")
            for chunk in chunk_file(f.name, f.read_text())
        ]
        stored = self._conn.execute(
            "SELECT path, start_line, text FROM chunks WHERE run_id IS NULL"
        ).fetchall()
        if {(c.path, c.start_line, c.text) for c in chunks} == {
            (r["path"], r["start_line"], r["text"]) for r in stored
        }:
            return False
        self.index(None, chunks)
        return True

    def search(self, run_id: UUID | None, queries: list[Query]) -> list[Chunk]:
        """Best pieces for all queries, without repeats, in file order."""
        vectors = self._embedder.embed([q.text for q in queries])
        found: dict[tuple[str, int], Chunk] = {}
        for query, vector in zip(queries, vectors, strict=True):
            rows = self._conn.execute(
                SEARCH,
                {
                    "run": run_id,
                    "paths": query.paths,
                    "vector": str(vector),
                    "text": query.text,
                    "limit": query.limit,
                },
            )
            for r in rows:
                found[(r["path"], r["start_line"])] = Chunk(r["path"], r["start_line"], r["text"])
        return [found[key] for key in sorted(found)]

    def ranked_files(self, run_id: UUID, query: Query) -> list[str]:
        """Files in order of their best piece, for measuring the search."""
        vector = self._embedder.embed([query.text])[0]
        rows = self._conn.execute(
            SEARCH,
            {"run": run_id, "paths": query.paths, "vector": str(vector), "text": query.text,
             "limit": 30},
        )  # fmt: skip
        return list(dict.fromkeys(r["path"] for r in rows))[: query.limit]

    def guides(self, text: str, limit: int = 2) -> list[Chunk]:
        return self.search(None, [Query(text, limit=limit)])
