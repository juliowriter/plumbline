from plumbline.domain.evidence import is_valid
from plumbline.domain.models import Evidence, EvidenceKind
from plumbline.domain.selection import Limits, select_files
from tests.helpers import repo


def test_quotes_must_exist():
    r = repo({"a.md": "one  two\nthree"}, commits=("Add login",))
    sha = r.commits[0].sha
    assert is_valid(Evidence(EvidenceKind.FILE, "a.md", 1, "one two"), r)
    assert not is_valid(Evidence(EvidenceKind.FILE, "a.md", 1, "one four"), r)
    assert not is_valid(Evidence(EvidenceKind.FILE, "a.md", 1, ""), r)
    assert not is_valid(Evidence(EvidenceKind.FILE, "b.md", 1, "one"), r)
    assert is_valid(Evidence(EvidenceKind.COMMIT, sha, None, "Add login"), r)
    assert not is_valid(Evidence(EvidenceKind.COMMIT, sha, None, "Remove login"), r)
    assert not is_valid(Evidence(EvidenceKind.ABSENCE), r)


def test_important_files_come_first_and_limits_hold():
    sizes = {f"src/{i}.py": 10 for i in range(50)} | {"CLAUDE.md": 10, "README.md": 10}
    chosen, skipped = select_files(sizes, Limits(max_files=5))
    assert set(chosen[:2]) == {"CLAUDE.md", "README.md"}
    assert (len(chosen), len(skipped)) == (5, 47)


def test_size_limits():
    sizes = {"CLAUDE.md": 500, "README.md": 60, "docs/a.md": 60}
    chosen, skipped = select_files(sizes, Limits(max_file_bytes=100, max_total_bytes=100))
    assert (chosen, skipped) == (["README.md"], ["CLAUDE.md", "docs/a.md"])


def test_source_sample_covers_every_folder():
    sizes = {f"src/a/{i}.py": 1 for i in range(9)} | {"src/b/x.py": 1, "node_modules/y.js": 1}
    chosen, _ = select_files(sizes, Limits(max_files=2))
    assert set(chosen) == {"src/a/0.py", "src/b/x.py"}


def test_config_files_are_read_so_secrets_in_them_are_seen():
    chosen, _ = select_files({"conf/db.properties": 1, "logo.png": 1}, Limits())
    assert chosen == ["conf/db.properties"]
