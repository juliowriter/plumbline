"""The Azure search against a stand-in that answers as the REST API does."""

import json
from uuid import uuid4

import httpx
import pytest

from plumbline.domain.chunking import Chunk
from plumbline.providers.base import ModelError
from plumbline.retrieval import azure
from plumbline.retrieval.base import Query
from tests.fakes import FakeEmbedder

CHUNKS = [
    Chunk("docs/deploy.md", 1, "How to deploy"),
    Chunk("docs/deploy.md", 9, "Rolling back"),
    Chunk("it's.py", 1, "print()"),
]


class Service:
    """Returns every document in order; the last request is kept."""

    def __init__(self, stored=True, busy=0):
        self.stored, self.busy = stored, busy
        self.documents, self.deleted, self.query = [], [], None

    def __call__(self, request):
        assert request.headers["api-key"] == "k"
        assert request.url.params["api-version"] == azure.API_VERSION
        if self.busy:
            self.busy -= 1
            return httpx.Response(503)
        path = request.url.path
        if request.method == "DELETE":
            self.deleted.append(path)
            return httpx.Response(404)
        if path.endswith("/docs/index"):
            new = json.loads(request.content)["value"]
            self.documents += new
            return httpx.Response(200, json={"value": [{"status": self.stored} for _ in new]})
        if path.endswith("/$count"):
            return httpx.Response(200, content=f"\ufeff{len(self.documents)}".encode())
        if path.endswith("/docs/search"):
            self.query = json.loads(request.content)
            return httpx.Response(200, json={"value": self.documents[: self.query["top"]]})
        return httpx.Response(201, json={})


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(azure.time, "sleep", lambda _: None)


def retriever(service):
    transport = httpx.MockTransport(service)
    return azure.AzureRetriever("https://x.search.windows.net", "k", FakeEmbedder(), transport)


def test_files_are_ranked_once_by_their_best_piece():
    service, run = Service(), uuid4()
    search = retriever(service)
    search.index(run, CHUNKS)
    assert search.ranked_files(run, Query("deploy")) == ["docs/deploy.md", "it's.py"]
    assert service.query["search"] == "deploy"
    assert len(service.query["vectorQueries"][0]["vector"]) == 1024
    assert "filter" not in service.query


def test_path_patterns_become_a_list_of_paths():
    service, run = Service(), uuid4()
    search = retriever(service)
    search.index(run, CHUNKS)
    search.search(run, [Query("x", paths=r"\.PY$")])
    assert service.query["filter"] == "search.in(path, 'it''s.py', '|')"
    service.query = None
    assert search.search(run, [Query("x", paths="nothing")]) == []
    assert service.query is None


def test_busy_service_is_asked_again():
    search, run = retriever(Service(busy=2)), uuid4()
    search.index(run, CHUNKS)
    assert len(search.search(run, [Query("x")])) == 3


def test_a_piece_that_was_not_stored_stops_the_run():
    with pytest.raises(ModelError, match="every piece"):
        retriever(Service(stored=False)).index(uuid4(), CHUNKS)
