"""Stand-ins for the paid services."""

import json
import zlib

from plumbline.agent.prompts import Assessment, FindingOut, RatingOut, Synthesis
from plumbline.domain.chunking import Chunk
from plumbline.providers.base import Usage


class FakeEmbedder:
    """Words become positions, so texts that share words are close."""

    def embed(self, texts):
        vectors = []
        for text in texts:
            v = [0.0] * 1024
            for word in text.lower().split():
                v[zlib.crc32(word.strip(".,:#`").encode()) % 1024] += 1.0
            v[0] += 0.01
            vectors.append(v)
        return vectors


class FakeRetriever:
    def __init__(self):
        self.chunks = []

    def index(self, run_id, chunks):
        self.chunks = chunks

    def search(self, run_id, queries):
        return self.chunks

    def guides(self, text, limit=2):
        return [Chunk("guide.md", 1, "Good projects explain themselves.")]


class FakeModel:
    """Quotes the first long line it is shown. `script` can change any answer."""

    name = "fake"

    def __init__(self, script=None, rating=4, cost=0.01):
        self.script = script or (lambda step, message, answer: answer)
        self.rating = rating
        self.cost = cost
        self.calls = []

    def worst_case_usd(self, system, prompt):
        return self.cost

    def ask(self, step, system, prompt, schema):
        self.calls.append((step, prompt))
        message = json.loads(prompt)
        if schema is Synthesis:
            answer = Synthesis(summary="It works.", fixes=[])
        else:
            files = message["repository"]["files"] or message["repository"]["commits"]
            path, line = next(
                (f["path"], line.strip())
                for f in files
                for line in f.get("text", f.get("message")).splitlines()
                if len(line.strip()) >= 8
            )
            ids = [c["id"] for c in message["criteria"]]
            answer = Assessment(
                findings=[
                    FindingOut(criterion=i, kind="strength", title="Good", detail="It helps.",
                               path=path, quote=line)
                    for i in ids
                ],
                ratings=[RatingOut(criterion=i, rating=self.rating) for i in ids],
            )  # fmt: skip
        return self.script(step, message, answer), Usage(step, self.name, 10, 10, self.cost)
