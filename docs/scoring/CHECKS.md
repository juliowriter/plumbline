# Checks and Scoring

Every fact check, what earns each score, and the caps. Read before changing `domain/checks.py` or `domain/scoring.py`.

---

## Project rules

| Check | Steps |
|---|---|
| `rules_file` | 4 when a rules file for AI agents exists and has content, else 0 |
| `rules_commands` | Commands for test, build or run, and deploy, in code: all three 4, two 3, one 2, none 0 |
| `rules_length` | Up to 100 lines 4, 200 lines 3, 400 lines 2, longer 1 |
| `rules_navigation` | Share of documentation paths in the rules that exist: all 4, 80% 3, 50% 2, any 1. Without paths: a documentation search or skills 4, documents outside the repository 2 |

## Documentation

| Check | Steps |
|---|---|
| `readme` | One point each: content, 20 lines, sections, a command example |
| `docs_folder` | Documents besides indexes, wherever they are, including AI skills and folder rules: 10 or more 4, 5 or more 3, 2 or more 2, one 1. Documents outside the repository: at most 2 |
| `docs_index` | Whether an AI can find the right page. The best way counts; see below |
| `docs_links` | Share of internal links that work: all 4, 95% 3, 80% 2, 50% 1. Links in code blocks are ignored |

`docs_index` accepts any of these:

| Way | Steps |
|---|---|
| Indexes, menus and lists: an index in the document's folder, or its name in a main index, README, rules file, site menu or `llms.txt`. AI skills and folder rules load by themselves | Share of documents reached: 90% 4, 70% 3, 40% 2, any 1 |
| A search tool or RAG over documents in the repository | 4 when it is set up, the rules say to use it and its index is kept current; 2 when nothing says how it stays current |
| Documents outside the repository | 2 when the rules point to them, 1 when only the README does; reported as "not verified" |

### Comments in the code

A source file is commented when it opens with a note of six words or more. License headers, tool settings and notes repeated in several files don't count. `domain/comments.py` decides.

- `docs_folder`: 60% of the source files read 2, 30% 1. Only raises the score.
- `docs_index`: when there are fewer than two documents, the way to the commented files counts. That is a map in the rules or README that names at least three places in the code (same steps, by share of source files), or a documentation generator's settings (4).
- Comments that give reasons are searched for `history_quality`.

### What counts as a document

Places and names are only hints. `domain/docs.py` decides:

- Everything in a folder named `docs`, `documentation` or `wiki`.
- Any other page that is about this repository: the README or rules link to it, or it names at least two files or folders that exist here.
- A whole folder when most of its pages that were read qualify.

Blog posts, help pages for customers and prompts don't name the repository's files, so they stay out. So do tests, examples, templates, licenses and security policies.

Text that a framework generated into a rules file doesn't count as a document.

Search that the rules don't mention gets nothing, because it may be a product feature.

## Tests

| Check | Steps |
|---|---|
| `test_runner` | 4 when a test runner is configured, else 0 |
| `test_files` | Test files per source file: 0.25 4, 0.1 3, 0.03 2, any 1 |
| `test_gate` | Tests run by CI on push 4, able to stop a deploy 3, CI on demand only 2, else 0 |

A deploy script counts as a gate only when a failed test stops it: `set -e`, `&&` or `|| exit`. A step whose failure is ignored doesn't count.

## Deploy safety

| Check | Steps |
|---|---|
| `deploy_automation` | 4 when a deploy script or workflow exists, else 0 |
| `deploy_smoke` | 4 when the deploy checks health, else 0 |
| `deploy_rollback` | 4 when the deploy mentions rolling back outside a comment, else 0 |
| `env_example` | 4 when an example env file exists, 0 when code reads settings without one |
| `no_secrets` | 4 when no secret was seen in the files read, else 0 |

## Change history

| Check | Steps |
|---|---|
| `decision_log`, `change_log` | Entries: 5 or more 4, 3 or more 3, any 2, none 0 |
| `lockfile` | 4 with a lockfile, 0 for dependencies without one |
| `commit_messages` | Share of the last 50 that say what changed: 95% 4, 80% 3, 60% 2, 30% 1. Not scored with fewer than 5 commits |

Entries are looked for in several places and added up:

| | Decisions | Bugs and changes |
|---|---|---|
| A log of its own (sections, bullets, numbers or table rows) | `decisions`, `decision-log`, `rationale` and similar | `bugs`, `changelog`, `history`, `release-notes`, `lessons-learned` and similar |
| One page per entry | `adr/`, `rfcs/`, `decisions/`, or a page shaped like a decision record | `post-mortems/`, `incidents/`, `bugs/` |
| A section with two or more entries in any document | "Decisions", "Design choices", "Rationale", "Trade-offs" | "Bug log", "Release notes", "Lessons learned" and similar |
| GitHub releases | | Releases whose notes say something; the generated comparison link doesn't count |

## Quality ratings

The model rates these 0-4. `domain/rubric.py` defines every level: `rules_coverage`, `rules_known_mistakes`, `docs_quality`, `docs_match_code`, `business_logic_covered`, `deploy_quality`, `history_quality`.

A rating without confirmed evidence is left out of the average. A criterion with nothing to rate is 0.

## Caps

| Fact | Highest score |
|---|---|
| No rules file | Project rules 0 |
| `test_gate` below 3 | Tests 2 |
| `test_gate` below 4 | Tests 3, Deploy safety 3 |
| A committed secret | Deploy safety 1 |

## Evidence types

| Kind | Holds |
|---|---|
| `file` | Path, line and quote |
| `commit` | SHA and quoted message |
| `release` | Tag and quoted release notes |
| `path` | A file that exists but wasn't read |
| `absence` | Where we looked |
| `redacted` | Path and line of a secret, never its value |

## What is read

At most 150 files, 100 KB per file and 1.5 MB in total. Order: rules and README; workflows, deploy scripts and manifests; env examples and notes; doc indexes; docs; config; up to 40 other pages; then source, spread across folders. The 30 latest GitHub releases are read too. Skipped files are listed in `unread`.

## Known blind spots

- A page outside a docs folder that explains the project in general words, without naming a file and without a link to it, is missed.
- Log sections are recognized by English headings.
- Whether a file's opening comment is any good is judged by the model, not by the checks. Comments further down are not counted.
- A saved report is reused while the commit is the same, even if a release was added since.
- A documentation search is recognized by its name and by the wording of the rules. Whether its answers are good can't be tested.
- Outside documents are recognized on common services and the repository's own GitHub wiki only.
- Secrets are only searched for in the files read at one commit, not in history.
- `deploy_smoke` and `deploy_rollback` look for words, not behavior. `deploy_quality` judges whether they work.
- Only GitHub Actions workflows are examined for test gates.
