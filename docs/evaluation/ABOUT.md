# Evaluation

How the golden set, the hand scores and the measurements work. Read before changing `src/plumbline/evaluation/` or anything in `evals/`.

---

## Golden set

20 repositories at fixed commits: 8 for tuning and 12 held out.

| File | Holds | In git |
|---|---|---|
| `evals/golden.json` | Public repositories | Yes |
| `evals/local/golden.json` | Private repositories with their aliases | No |
| `evals/local/scores.json` | Hand scores | No |
| `evals/local/facts.json` | File counts and names shown while scoring | No |
| `evals/retrieval.json` | 24 questions about public repositories, with the files that answer them | Yes |
| `evals/results/` | Results, by alias | Yes |

A repository that was looked at while changing checks, prompts or guides belongs in the tuning group. Never move one from tuning to held out.

`evals/local/` exists only on the development server, so it needs its own backup.

## Hand scoring

`make score` shows each repository's links, file counts and the definition of every score, then asks for the five categories. It saves after each answer and continues where it stopped. It never shows a result of the tool. Scores judge only what the pinned commit shows, not the project as it runs on a server. The definitions are `CATEGORY_LEVELS` in `domain/rubric.py`.

## Measurements

`make eval GROUP=tuning|held_out|all` reviews the repositories on the container server, three at a time. Saved reviews are reused at no cost.

| Number | Meaning |
|---|---|
| Within one point | Share of category scores at most one point from the hand score. Target: 85% on the held-out group |
| Exact | Share of identical scores |
| Average difference | Above zero, the tool is more generous than the person |
| Constant guess | What always giving the same score would reach. The tool must beat it, or the agreement means little |
| Evidence valid | Share of all evidence found again in a fresh read of the repository. Target: 100% |

The set has one owner and one scorer. It shows agreement with that person's judgment, not general accuracy.

## Results

Version 6, 2026-12-24. The held-out group was run once, after the version was committed.

| | Held out (60 scores) | Tuning (40 scores) | Tuning with Haiku 5.5 |
|---|---|---|---|
| Within one point | 85% | 85% | 85% |
| Exact | 43% | 65% | 65% |
| Constant guess, within one point | 68% | 70% | 70% |
| Average difference | +0.18 | -0.17 | -0.17 |
| Evidence valid | 100% of 376 | 100% of 281 | 100% of 284 |
| Cost per review | $0.12 | $0.15 | $0.01 |

- Weakest held-out categories: Tests 67% and Deploy safety 75%. A constant guess reaches 83% and 75% there.
- The owner corrected hand scores after seeing the first tuning results, so the tuning column is not independent. No held-out result had been shown.
- One more held-out miss would have put the result under the 85% target.
- Haiku gave the same 40 scores as Sonnet. The quality of its written findings and fixes was not measured, so Sonnet stays the default.
- After any change to checks, prompts, guides or scoring, the held-out numbers describe the old version. A new claim needs new held-out repositories.
- The gate was proven with a pull request whose prompt always answered 0: exact agreement on the gate repositories fell from 68% to 48%, and the workflow failed.

## Search

`make eval-retrieval` asks the 24 questions with no hint about folders, and reports how often a right file is first, in the top 3 and in the top 5. Reviews do better than this, because they search in chosen files. With 24 questions, one question is 4 points, so small differences mean little.

`make eval-retrieval ENGINE=azure` asks the same questions of Azure AI Search, with the same pieces and the same vectors, so only the search differs. Both compare every vector and merge two rankings. Azure scores words with BM25 and its standard analyzer; PostgreSQL uses `ts_rank_cd` and skips common words. The repositories must be public.

| Date | Change | Top 1 | Top 3 | Top 5 |
|---|---|---|---|---|
| 2026-12-23 | First measurement | 42% | 71% | 83% |
| 2026-12-23 | Common words such as "the" and "how" ignored | 38% | 79% | 88% |
| 2026-12-24 | PostgreSQL again, same day as Azure | 38% | 79% | 88% |
| 2026-12-24 | Azure AI Search, free tier | 63% | 83% | 96% |

Azure left one question without a right file in the top 5; PostgreSQL left three, including that one. Which part of Azure's ranking makes the difference wasn't tested. Its indexes are deleted after each run.

## Regression gate

`.github/workflows/evaluation.yml` reviews five public repositories when code, guides or the baseline change, and compares them with `evals/baseline.json`. It fails when a review fails, any evidence is invalid, or agreement drops by more than 8 points (two of the 25 scores). It also reviews Plumbline itself at the same commit and fails below 90 of 100. That is a check on this repository, not proof of accuracy: the same person wrote the tool and the project. It costs under a dollar a run and never runs for pull requests from forks. It runs only in the private working repository, which holds the keys.

After an accepted change in scoring, run `make eval GROUP=tuning` and then `uv run python -m plumbline.evaluation.report baseline`, and commit the new baseline. Never do that only to make a failing gate pass.

## Tracing

With `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` set, each public review records its steps, prompts, tokens and cost in Langfuse. Private reviews are never traced. Langfuse gets its own OpenTelemetry provider, or the Anthropic library would send a record of every call. Secrets are hidden before a prompt is built and masked again before sending. Tracing errors are logged and never stop a review.
