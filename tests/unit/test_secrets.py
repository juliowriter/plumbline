from plumbline.domain.checks import no_secrets
from plumbline.domain.evidence import all_valid
from tests.helpers import repo

# Joined at run time so this file never looks like it holds a real key.
FAKE_AWS = "AKIA" + "Q7R2M9KD4WTB6ZPL"


def test_secret_is_found_but_never_repeated():
    r = repo({"src/a.py": f"x = 1\nkey = '{FAKE_AWS}'\n"})
    result = no_secrets(r)
    assert result.score == 0
    assert (result.evidence[0].path, result.evidence[0].line) == ("src/a.py", 2)
    assert FAKE_AWS not in repr(result)
    assert all_valid(result.evidence, r)


def test_committed_env_file():
    assert no_secrets(repo({".env": "DB_PASSWORD=hunter22\n"})).score == 0


def test_placeholders_and_example_files_are_fine():
    files = {
        ".env": "DB_PASSWORD=\nAPI_KEY=change-me\n",
        ".env.example": "DB_PASSWORD=local\n",
        "README.md": "Use AKIA" + "IOSFODNN7EXAMPLE",
    }
    assert no_secrets(repo(files)).score == 4
