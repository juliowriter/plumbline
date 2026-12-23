"""Reads a repository through the GitHub API. Never clones it, never runs its code."""

import base64
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from urllib.parse import quote

import httpx

from plumbline.domain.models import Commit, Release, RepoSnapshot
from plumbline.domain.selection import Limits, select_files

API = "https://api.github.com"
BATCH = 50  # files per request
RAW = "https://raw.githubusercontent.com"
REPO = re.compile(
    r"^(?:https?://(?:www\.)?github\.com/)?"
    r"([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([A-Za-z0-9._-]{1,100}?)(?:\.git)?/?$"
)

LIMITED = "GitHub's request limit was reached; try again later"


class RepoError(Exception):
    """A problem that is safe to show to the user."""


def parse_repo(value: str) -> str:
    match = REPO.match(value.strip())
    if not match or match.group(2) in (".", ".."):
        raise RepoError("Enter a repository as https://github.com/owner/name")
    return f"{match.group(1)}/{match.group(2)}"


@dataclass(frozen=True)
class Head:
    """The latest state of a repository, before any file is read."""

    name: str
    private: bool
    commits: tuple[Commit, ...]
    date: str = ""

    @property
    def sha(self) -> str:
        return self.commits[0].sha


class GitHubReader:
    def __init__(
        self,
        token: str = "",
        limits: Limits | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._token = token
        self._limits = limits or Limits()
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "plumbline"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._http = httpx.Client(
            headers=headers, timeout=20, follow_redirects=True, transport=transport
        )

    def __enter__(self) -> "GitHubReader":
        return self

    def __exit__(self, *_: object) -> None:
        self._http.close()

    def read(self, repo: str, *, allow_private: bool = False) -> RepoSnapshot:
        return self.read_at(self.head(repo, allow_private=allow_private))

    def head(self, repo: str, *, allow_private: bool = False, ref: str = "") -> Head:
        """The latest commit, or the one that `ref` names."""
        info = self._json(f"/repos/{parse_repo(repo)}")
        private = info.get("private") is not False
        if private and not allow_private:
            raise RepoError("Only public repositories can be reviewed")
        name = info["full_name"]

        log = self._json(
            f"/repos/{name}/commits?per_page=50" + (f"&sha={quote(ref)}" if ref else "")
        )
        if not log:
            raise RepoError("The repository is empty")
        commits = tuple(Commit(c["sha"], c["commit"]["message"]) for c in log)
        date = log[0]["commit"].get("committer", {}).get("date", "")
        return Head(name, private, commits, date)

    def paths(self, head: Head) -> list[str]:
        """The file list only."""
        tree = self._json(f"/repos/{head.name}/git/trees/{head.sha}?recursive=1")
        return [item["path"] for item in tree["tree"] if item["type"] == "blob"]

    def count_commits(self, head: Head) -> int:
        page = self._get(f"{API}/repos/{head.name}/commits?per_page=1&sha={head.sha}")
        last = page.links.get("last", {}).get("url", "")
        return int(last.rpartition("page=")[2].split("&")[0]) if last else 1

    def read_at(self, head: Head) -> RepoSnapshot:
        name, sha = head.name, head.sha
        tree = self._json(f"/repos/{name}/git/trees/{sha}?recursive=1")
        blobs = {
            item["path"]: item for item in tree["tree"]
            if item["type"] == "blob" and item["mode"] != "120000"
        }  # fmt: skip
        chosen, unread = select_files({p: b.get("size", 0) for p, b in blobs.items()}, self._limits)

        releases = self._json(f"/repos/{name}/releases?per_page=30")
        texts = self._texts(name, sha, {p: blobs[p]["sha"] for p in chosen})
        return RepoSnapshot(
            full_name=name,
            commit_sha=sha,
            private=head.private,
            paths=tuple(blobs),
            files={p: t for p, t in texts.items() if t is not None},
            commits=head.commits,
            releases=tuple(
                Release(r["tag_name"], r.get("body") or "") for r in releases if not r.get("draft")
            ),
            tree_truncated=bool(tree.get("truncated")),
            unread=tuple(unread + [p for p, t in texts.items() if t is None]),
        )

    def _texts(self, name: str, sha: str, wanted: dict[str, str]) -> dict[str, str | None]:
        """Text by path, or None for binary files."""
        found: dict[str, str | None] = {}
        if self._token:  # many files per request; one each would use up the hourly limit
            paths = list(wanted)
            groups = [paths[i : i + BATCH] for i in range(0, len(paths), BATCH)]
            with ThreadPoolExecutor(max_workers=3) as pool:
                for part in pool.map(
                    lambda g: self._batch(name, {p: wanted[p] for p in g}), groups
                ):
                    found |= part
        rest = [p for p in wanted if p not in found]
        with ThreadPoolExecutor(max_workers=8) as pool:
            found |= zip(
                rest, pool.map(lambda p: self._content(name, sha, p, wanted[p]), rest), strict=True
            )
        return {p: found[p] for p in wanted}

    def _batch(self, name: str, wanted: dict[str, str]) -> dict[str, str | None]:
        """Leaves out files that GitHub cuts short or can't show as text."""
        owner, _, repo = name.partition("/")
        fields = " ".join(
            f'f{i}: object(oid: "{oid}") {{ ... on Blob {{ text isBinary isTruncated }} }}'
            for i, oid in enumerate(wanted.values())
        )
        query = (
            f"query($o: String!, $r: String!) {{ repository(owner: $o, name: $r) {{ {fields} }} }}"
        )
        body = {"query": query, "variables": {"o": owner, "r": repo}}
        answer = self._send("POST", f"{API}/graphql", json=body).json()
        if any(e.get("type") == "RATE_LIMITED" for e in answer.get("errors", ())):
            raise RepoError(LIMITED)
        blobs = (answer.get("data") or {}).get("repository") or {}
        found: dict[str, str | None] = {}
        for i, path in enumerate(wanted):
            blob = blobs.get(f"f{i}") or {}
            if blob.get("isBinary"):
                found[path] = None
            elif blob.get("text") is not None and not blob.get("isTruncated"):
                found[path] = blob["text"]
        return found

    def _content(self, name: str, sha: str, path: str, blob: str) -> str | None:
        """File text, or None for binary files."""
        if self._token:
            data = base64.b64decode(self._json(f"/repos/{name}/git/blobs/{blob}")["content"])
        else:  # raw files don't count against the small limit for anonymous API calls
            data = self._get(f"{RAW}/{name}/{sha}/{quote(path)}").content
        if b"\0" in data[:8000]:
            return None
        return data.decode("utf-8", errors="replace")

    def _json(self, path: str):
        return self._get(API + path).json()

    def _get(self, url: str) -> httpx.Response:
        return self._send("GET", url)

    def _send(self, method: str, url: str, **options) -> httpx.Response:
        try:
            response = self._http.request(method, url, **options)
        except httpx.HTTPError as error:
            raise RepoError("GitHub could not be reached") from error
        if response.status_code == 404:
            raise RepoError("Repository not found, or it is private")
        if response.status_code == 409:
            raise RepoError("The repository is empty")
        if response.status_code == 429 or (
            response.status_code == 403 and response.headers.get("x-ratelimit-remaining") == "0"
        ):
            raise RepoError(LIMITED)
        if response.status_code >= 400:
            raise RepoError(f"GitHub answered with an error ({response.status_code})")
        return response
