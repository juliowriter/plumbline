from plumbline.domain.models import Commit, RepoSnapshot


def repo(files: dict[str, str] | None = None, extra_paths=(), commits=("Add the first page",) * 5):
    files = files or {}
    return RepoSnapshot(
        full_name="owner/name",
        commit_sha="a" * 40,
        private=False,
        paths=(*files, *extra_paths),
        files=files,
        commits=tuple(Commit(f"{i:040x}", m) for i, m in enumerate(commits)),
    )
