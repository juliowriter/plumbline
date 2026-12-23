"""Looks for committed credentials. Results never contain the value."""

import re
from dataclasses import replace

from plumbline.domain.models import Evidence, EvidenceKind, RepoSnapshot
from plumbline.domain.selection import ENV_REAL

TOKENS = {
    "AWS access key": re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"),
    "GitHub token": re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{36,}|github_pat_\w{40,})\b"),
    "Anthropic key": re.compile(r"\bsk-ant-[\w-]{20,}"),
    "OpenAI key": re.compile(r"\bsk-(proj-)?[A-Za-z0-9_-]{32,}"),
    "Stripe live key": re.compile(r"\b(sk|rk)_live_[A-Za-z0-9]{16,}"),
    "Slack token": re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{20,}"),
    "private key": re.compile(r"-----BEGIN ([A-Z]+ )?PRIVATE KEY-----"),
}
ENV_SECRET = re.compile(
    r"^\s*\w*(SECRET|TOKEN|PASSWORD|PASSWD|API_?KEY|PRIVATE_KEY)\w*\s*=\s*(.+)$"
)
PLACEHOLDER = re.compile(
    r"example|placeholder|change.?me|your[-_ ]|x{4,}|<[^>]+>|\.\.\.|\$\{", re.I
)


def find_secrets(repo: RepoSnapshot) -> list[tuple[str, Evidence]]:
    """Return (kind of secret, redacted evidence)."""
    found: list[tuple[str, Evidence]] = []
    for path, text in repo.files.items():
        real_env = bool(ENV_REAL.search(path))
        for number, line in enumerate(text.splitlines(), 1):
            if PLACEHOLDER.search(line):
                continue
            kind = next((k for k, p in TOKENS.items() if p.search(line)), None)
            if kind is None and real_env:
                match = ENV_SECRET.match(line)
                if match and match.group(2).strip(" \"'") not in ("", "null", "false", "true"):
                    kind = "value in an env file"
            if kind:
                found.append((kind, Evidence(EvidenceKind.REDACTED, path, number)))
    return found


HIDDEN = "[secret hidden]"


def redact(repo: RepoSnapshot) -> RepoSnapshot:
    """A copy that is safe to index, send to a model and quote."""
    lines: dict[str, set[int]] = {}
    for _, evidence in find_secrets(repo):
        lines.setdefault(evidence.path, set()).add(evidence.line or 0)
    files = dict(repo.files)
    for path, numbers in lines.items():
        out: list[str] = []
        in_key = False
        for number, line in enumerate(files[path].splitlines(), 1):
            if number in numbers:
                in_key = "-----BEGIN" in line and "-----END" not in line
                out.append(HIDDEN)
            elif in_key:
                in_key = "-----END" not in line
            else:
                out.append(line)
        files[path] = "\n".join(out)
    commits = tuple(replace(c, message=_hide_tokens(c.message)) for c in repo.commits)
    releases = tuple(replace(r, notes=_hide_tokens(r.notes)) for r in repo.releases)
    return replace(repo, files=files, commits=commits, releases=releases)


def _hide_tokens(text: str) -> str:
    for pattern in TOKENS.values():
        text = pattern.sub(HIDDEN, text)
    return text
