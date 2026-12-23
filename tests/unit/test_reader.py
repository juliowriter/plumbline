import base64
import json
import re

import httpx
import pytest

from plumbline.github.reader import GitHubReader, RepoError, parse_repo

SHA = "c" * 40


def handler(private=False, blobs=None):
    blobs = blobs or {"README.md": b"# Hi", "logo.py": b"\0\1"}

    def handle(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.url.host == "raw.githubusercontent.com":
            assert "authorization" not in request.headers
            return httpx.Response(200, content=blobs[path.split(SHA + "/")[1]])
        if path == "/repos/o/r":
            return httpx.Response(200, json={"full_name": "o/r", "private": private})
        if path.endswith("/commits"):
            return httpx.Response(200, json=[{"sha": SHA, "commit": {"message": "Add it"}}])
        if path.endswith("/releases"):
            notes = [{"tag_name": "v1", "body": "Adds login"}, {"tag_name": "v2", "draft": True}]
            return httpx.Response(200, json=notes)
        if "/git/trees/" in path:
            tree = [
                {"path": p, "type": "blob", "mode": "100644", "size": len(b), "sha": p}
                for p, b in blobs.items()
            ]
            tree.append({"path": "CLAUDE.md", "type": "blob", "mode": "120000", "sha": "link"})
            return httpx.Response(200, json={"tree": tree, "truncated": False})
        if path == "/graphql":
            query = json.loads(request.content)["query"]
            answer = {}
            for i, oid in enumerate(re.findall(r'oid: "([^"]+)"', query)):
                binary = b"\0" in blobs[oid]
                answer[f"f{i}"] = {
                    "text": None if binary else blobs[oid].decode()[:20],
                    "isBinary": binary,
                    "isTruncated": len(blobs[oid]) > 20,
                }
            return httpx.Response(200, json={"data": {"repository": answer}})
        if "/git/blobs/" in path:
            content = base64.b64encode(blobs[path.split("/blobs/")[1]]).decode()
            return httpx.Response(200, json={"content": content})
        return httpx.Response(404)

    return httpx.MockTransport(handle)


@pytest.mark.parametrize("token", ["", "t"])
def test_reads_text_and_skips_binaries_and_symlinks(token):
    with GitHubReader(token, transport=handler()) as reader:
        r = reader.read("https://github.com/o/r")
    assert r.files == {"README.md": "# Hi"}
    assert r.unread == ("logo.py",)
    assert [(x.tag, x.notes) for x in r.releases] == [("v1", "Adds login")]
    assert "CLAUDE.md" not in r.paths


def test_files_cut_short_by_a_batch_are_read_whole():
    blobs = {f"src/a{i}.py": f"x = {i}".encode() for i in range(60)} | {"README.md": b"long " * 9}
    with GitHubReader("t", transport=handler(blobs=blobs)) as reader:
        files = reader.read("o/r").files
    assert files == {p: b.decode() for p, b in blobs.items()}


def test_private_repo_needs_explicit_permission():
    with GitHubReader("t", transport=handler(private=True)) as reader:
        with pytest.raises(RepoError, match="Only public"):
            reader.read("o/r")
        assert reader.read("o/r", allow_private=True).private


@pytest.mark.parametrize(
    "value", ["o/r", "https://github.com/o/r", "https://github.com/o/r.git", "github.com/o/r/ "]
)
def test_accepted_addresses(value):
    if value.startswith("github.com"):
        value = "https://" + value
    assert parse_repo(value) == "o/r"


@pytest.mark.parametrize(
    "value",
    ["", "o", "o/..", "o/r/../../user", "https://evil.com/o/r", "https://github.com@evil.com/o/r",
     "o/r?x=1", "o/r#x"],
)  # fmt: skip
def test_refused_addresses(value):
    with pytest.raises(RepoError):
        parse_repo(value)


def test_rate_limit_message():
    limited = httpx.MockTransport(
        lambda _: httpx.Response(403, headers={"x-ratelimit-remaining": "0"})
    )
    with GitHubReader(transport=limited) as reader, pytest.raises(RepoError, match="limit"):
        reader.read("o/r")
