# Repo Readiness Reviewer — Build brief

Dec 23, 2026 · @Julio Rocha

An agent that reads a public GitHub repository and scores how ready it is for AI-assisted development, with file-level evidence and a prioritized list of fixes. This brief is written to hand to Claude Code as the starting instruction for the project.

## What it does

A user pastes a public GitHub URL. The app queues a review, and a few minutes later shows a report:

- An overall score out of 100 and a score for each of five categories.
- Findings, each with a file path and a quoted line as evidence.
- A prioritized list of fixes, most valuable first.
- A Markdown version of the report to download.

The project must demonstrate, in one public repository: Python, an agent built with LangGraph, RAG on PostgreSQL, a deployment on AWS, at least one Azure service, and a measured evaluation.

## Scoring rubric

Five categories, each scored 0 to 4 and weighted equally, scaled to 100.

| Category | What it checks |
| --- | --- |
| Project rules | A rules file for AI agents exists (CLAUDE.md, AGENTS.md or similar) and covers the stack, commands, conventions and known mistakes |
| Documentation | README quality, a docs folder with architecture and operations, an index, and whether the docs match the code |
| Tests | A test runner is configured, business logic is covered, and CI runs the tests |
| Deploy safety | CI/CD workflows, a deploy script, smoke or health checks, rollback, an example env file, and no committed secrets |
| Change history | A decision log, a bug or change log, pinned dependencies with a lockfile, and readable commit messages |

Rules for scoring:

1. **Deterministic checks run first.** File presence, config parsing and workflow inspection are plain code in a pure, unit-tested module.
2. **The model judges quality only.** It reads what the checks found and rates how good it is.
3. **Every finding needs evidence.** A finding without a file path and a quote that exists in that file is rejected.
4. **The score is computed in code** from the checks and the model’s ratings. The model never outputs the final number.

## Agent graph and retrieval

Build the review as a LangGraph graph with a typed state object. Nodes, in order:

1. **fetch\_repo:** read the file tree and selected files through the GitHub API, within size limits. Never clone or run the code.
2. **index:** chunk the files, embed them, and store them in pgvector under this run’s id.
3. **static\_checks:** run the deterministic checks for all five categories.
4. **assess (one branch per category, in parallel):** retrieve the relevant chunks, then ask the model for a structured rating and findings, validated with Pydantic.
5. **verify:** confirm every quoted line exists in the named file. Drop findings that fail, and send a category back to assess once if too few survive.
6. **synthesize:** compute the scores in code, then have the model write the summary and the ordered fix list from the verified findings only.
7. **save:** store the run, findings and report, and write the Markdown report to S3.

Retrieval draws on two sources:

- **The repository under review:** its docs, configs, workflows and a sample of source files.
- **A knowledge base:** six to eight short Markdown guides describing what good looks like in each category, written from the framework this project itself follows.

Use hybrid search in PostgreSQL: pgvector similarity combined with full-text search. Put retrieval behind one interface so a second implementation, Azure AI Search, can be swapped in and compared.

## Stack and services

| Layer | Choice |
| --- | --- |
| Language and API | Python 3.12, FastAPI, Pydantic, pytest, ruff |
| Agent orchestration | LangGraph |
| Models | Claude for assessment, behind a provider interface; an embedding model through Amazon Bedrock |
| Database | PostgreSQL 16 with pgvector. Tables: runs, findings, chunks, eval\_cases, eval\_results |
| AWS compute | One container image in ECR, run as an API service and a worker (ECS, or a single small EC2 to save cost) |
| AWS services | SQS for the job queue, S3 for reports, CloudWatch for logs and metrics, Secrets Manager for keys |
| Infrastructure as code | Terraform, with deploys from GitHub Actions |
| Azure | Azure AI Search as the second retriever; Azure OpenAI as an optional fallback model provider |
| Tracing | LangSmith or Langfuse, recording every node, prompt, token count and cost |
| Front end | One server-rendered page with a URL field and the report view. Keep it plain |

Local development runs everything with Docker Compose: the API, the worker and PostgreSQL.

## Evaluation and guardrails

**Evaluation**

- **Golden set:** about 20 public repositories, each hand-scored 0 to 4 in every category.
- **Agreement:** share of category scores within one point of the hand score. Target 85%.
- **Evidence validity:** share of findings whose quote exists in the file. Must be 100% after the verify node.
- **Retrieval hit rate:** for a set of questions with known answers, how often the right file is in the top results. Report it for pgvector and for Azure AI Search.
- **Cost and time per review:** recorded for every run.
- **Regression gate:** CI runs a five-repository subset on every change and fails if agreement drops.

**Guardrails**

- Public repositories only, with caps on file count, file size and total tokens.
- Repository content is untrusted data. Instructions found inside reviewed files are never followed, and a test proves it with a repository that contains one.
- A cost ceiling per review and a rate limit per visitor.
- Secrets never appear in logs, traces or reports.

## Milestones

1. **Local skeleton.** Docker Compose with the API and PostgreSQL, the static checks as a tested module, and a command-line run that prints check results for a repository.
2. **The agent.** The LangGraph graph, indexing and retrieval in pgvector, structured findings, the verify node, and a saved report.
3. **Evaluation.** The golden set, the scoring script, tracing, and the CI regression gate.
4. **AWS.** Terraform for the queue, storage, database and compute, and a GitHub Actions deploy with a smoke test and rollback.
5. **Azure and write-up.** The Azure AI Search retriever, the comparison, and a README with the architecture, evaluation results, cost per review and a live demo link.

Each milestone ends with tests passing and the docs updated.

## Repo conventions

The project follows the same practices it scores:

- A `CLAUDE.md` with the stack, commands, rules and known mistakes.
- A `docs/` knowledge base with an index per area, updated with every change.
- `docs/project_notes/` with decisions, bugs, key facts and open issues.
- Scoring logic in a pure `domain` module with unit tests.
- A deploy script that smoke-tests and rolls back.
- Exact, pinned dependency versions.

## Definition of done

- A stranger can open the live URL, paste a repository and get a report.
- The reviewer scores its own repository at 90 or higher, checked in CI.
- The README shows evaluation results on the golden set and the cost of one review.
- One command brings the whole AWS environment up, and one takes it down.

## Decisions already made:

- [ ] **Name and repository.** A short public name for the project. -> Plumbline
- [ ] **Database hosting.** PostgreSQL in a container on the same small server to keep the bill near zero.
- [ ] **Knowledge base.** Who writes the six to eight guides. -> You will write them and I will review. The guides will take into consideration all the projects we've built in the last few months, along with the documentation guide we use for every project.
- [ ] **Golden set.** Which 20 repositories, mixing well-run projects with weak ones, and who scores them. -> we will use my own repositories in github, including the private ones for these. There are some old projects there that don't have this framework applied.
- [ ] **Model access.** Claude through the Anthropic API or through Amazon Bedrock. -> All Claude through the Anthropic API, where our existing credits work, and use Bedrock for the Amazon embedding model so the AWS credits cover it. 