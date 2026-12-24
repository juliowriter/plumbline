"""Hybrid search in Azure AI Search, to compare with PostgreSQL. Public repositories only.

Gets the same pieces and the same vectors, so only the search itself differs. Azure merges
both rankings by itself. Uses the REST API, which needs no extra package.
"""

import re
import time
from uuid import UUID

import httpx

from plumbline.domain.chunking import Chunk
from plumbline.providers.base import Embedder, ModelError
from plumbline.retrieval.base import Query

API_VERSION = "2026-04-01"
BATCH = 200  # one request may hold 16 MB; a vector takes about 20 KB as text
POOL = 30  # as many candidates as the PostgreSQL search
WAIT_SECONDS = 60


def _schema(name: str) -> dict:
    return {
        "name": name,
        "fields": [
            {"name": "id", "type": "Edm.String", "key": True, "searchable": False},
            {"name": "path", "type": "Edm.String", "searchable": True, "filterable": True},
            {"name": "start_line", "type": "Edm.Int32"},
            {"name": "text", "type": "Edm.String", "searchable": True, "filterable": False,
             "sortable": False, "facetable": False},
            {"name": "embedding", "type": "Collection(Edm.Single)", "searchable": True,
             "retrievable": False, "stored": False, "dimensions": 1024,
             "vectorSearchProfile": "exact"},
        ],
        # Compares with every piece, as PostgreSQL does here, so neither side approximates
        "vectorSearch": {
            "algorithms": [
                {"name": "all", "kind": "exhaustiveKnn",
                 "exhaustiveKnnParameters": {"metric": "cosine"}}
            ],
            "profiles": [{"name": "exact", "algorithm": "all"}],
        },
    }  # fmt: skip


class AzureRetriever:
    def __init__(
        self,
        endpoint: str,
        key: str,
        embedder: Embedder,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._http = httpx.Client(
            base_url=endpoint.rstrip("/"),
            headers={"api-key": key},
            params={"api-version": API_VERSION},
            timeout=30,
            transport=transport,
        )
        self._embedder = embedder
        self._paths: dict[str, list[str]] = {}

    def _call(self, method: str, path: str, body: dict | None = None) -> httpx.Response:
        """One request. A busy service gets a few more tries. Errors never carry content."""
        for wait in (1, 2, 4, 8, None):
            try:
                response = self._http.request(method, path, json=body)
            except httpx.HTTPError as error:
                raise ModelError("Azure AI Search is unavailable") from error
            if response.status_code not in (429, 503) or wait is None:
                break
            time.sleep(wait)
        if response.is_error and not (method == "DELETE" and response.status_code == 404):
            raise ModelError(f"Azure AI Search answered {response.status_code}")
        return response

    @staticmethod
    def _name(run_id: UUID | None) -> str:
        return f"plumbline-{run_id or 'guides'}"

    def index(self, run_id: UUID | None, chunks: list[Chunk]) -> None:
        name = self._name(run_id)
        vectors = self._embedder.embed([f"{c.path}\n{c.text}" for c in chunks])
        self.remove(run_id)
        self._call("PUT", f"/indexes/{name}", _schema(name))
        documents = [
            {"@search.action": "upload", "id": str(i), "path": c.path,
             "start_line": c.start_line, "text": c.text, "embedding": v}
            for i, (c, v) in enumerate(zip(chunks, vectors, strict=True))
        ]  # fmt: skip
        for start in range(0, len(documents), BATCH):
            body = {"value": documents[start : start + BATCH]}
            answer = self._call("POST", f"/indexes/{name}/docs/index", body)
            if not all(item["status"] for item in answer.json()["value"]):
                raise ModelError("Azure AI Search did not store every piece")
        self._wait(name, len(documents))
        self._paths[name] = sorted({c.path for c in chunks})

    def _wait(self, name: str, expected: int) -> None:
        """New documents can be found only after a moment."""
        end = time.monotonic() + WAIT_SECONDS
        while True:
            count = self._call("GET", f"/indexes/{name}/docs/$count").content
            if int(count.decode("utf-8-sig")) == expected:
                return
            if time.monotonic() > end:
                raise ModelError("Azure AI Search did not finish storing the pieces")
            time.sleep(1)

    def _ranked(self, run_id: UUID | None, query: Query, vector: list[float], top: int) -> list:
        name = self._name(run_id)
        body = {
            "search": query.text,
            "searchFields": "path,text",
            "vectorQueries": [
                {"kind": "vector", "vector": vector, "fields": "embedding", "k": POOL}
            ],
            "select": "path,start_line,text",
            "top": top,
        }
        if query.paths:
            # Azure can't filter by a regular expression, so the matching paths are listed
            allowed = [p for p in self._paths[name] if re.search(query.paths, p, re.I)]
            if not allowed:
                return []
            listed = "|".join(allowed).replace("'", "''")
            body["filter"] = f"search.in(path, '{listed}', '|')"
        found = self._call("POST", f"/indexes/{name}/docs/search", body).json()["value"]
        return [Chunk(r["path"], r["start_line"], r["text"]) for r in found]

    def search(self, run_id: UUID | None, queries: list[Query]) -> list[Chunk]:
        """Best pieces for all queries, without repeats, in file order."""
        vectors = self._embedder.embed([q.text for q in queries])
        found = {
            (c.path, c.start_line): c
            for q, v in zip(queries, vectors, strict=True)
            for c in self._ranked(run_id, q, v, q.limit)
        }
        return [found[key] for key in sorted(found)]

    def ranked_files(self, run_id: UUID, query: Query) -> list[str]:
        """Files in order of their best piece, for measuring the search."""
        vector = self._embedder.embed([query.text])[0]
        ranked = self._ranked(run_id, query, vector, POOL)
        return list(dict.fromkeys(c.path for c in ranked))[: query.limit]

    def guides(self, text: str, limit: int = 2) -> list[Chunk]:
        return self.search(None, [Query(text, limit=limit)])

    def remove(self, run_id: UUID | None) -> None:
        self._call("DELETE", f"/indexes/{self._name(run_id)}")
