# Decisions

Decisions made after the build brief, newest first. They win over the brief.

---

## 2026-12-24 — Azure AI Search only for the comparison
It implements the same `Retriever` interface but is used only by `make eval-retrieval`. The live site stays on PostgreSQL, so it needs no second cloud and private code can't reach Azure. Rejected for now: Azure OpenAI as a fallback model, because its scores would need their own evaluation.

Azure then did better in the comparison (right file first: 15 of 24 against 9; in the top 5: 23 against 21). PostgreSQL stays, because the model reads several results, not only the first, and a second cloud adds cost and another place that receives code. Look again if reviews turn out to miss files that exist.

## 2026-12-24 — PolyForm Strict license
Chosen by the owner. The code can be read and used for noncommercial purposes, but not changed or redistributed.

## 2026-12-24 — Two Terraform parts
Reports, backups and images are in `infra/base`, which `make down` never touches, so the paid server can be removed and brought back without losing anything.

## 2026-12-24 — SQS carries only the run id
The table stays the source of truth, so the queue can be lost or deliver twice without harm. Rejected: the whole job in the message, which would split the state between two places.

## 2026-12-24 — A private working repository and a public copy without keys
The evaluation gate and the deploys need keys. They live only in `plumbline-dev`; the public repository gets the same commits after every check passes, and has nothing to steal. Rejected: encrypted keys in the public repository. The cost is that visitors can't see the gate run.

## 2026-12-23 — Scores judge only what is in the GitHub repository
The first hand scores partly described projects as they run on the owner's server, which the tool can't see: a rules file left out of git, for example. The sheet now says so on every screen, and the owner scores again. The tuning results were already known by then, so only the held-out group is a fair test.

## 2026-12-23 — Evaluation data lives in files, not in database tables
The brief lists `eval_cases` and `eval_results` tables. Files can be compared in git, and the hand scores and private names stay on one machine.

## 2026-12-23 — Repositories used while tuning are never held out
Held-out repositories were chosen only from projects that no check was adjusted on.

## 2026-12-23 — Comments in the code earn part of the credit
They explain a file once it is open, but not which file to open or how the parts fit. At most 2 of 4 for having documentation, more for finding it when a map leads to the files. Owner's decision.

## 2026-12-23 — Documents are recognized by content, not by folder name
A page counts when it is about this repository's own files or the README or rules lead to it. Counting every Markdown file was rejected: one real project has hundreds of help pages for customers. Decision and change logs follow the same idea. Owner's decision.

## 2026-12-23 — Documentation is judged by result, not format
Other formats earn full credit when an AI can find the right, current page: site menus, skills, or a search tool that is set up, named in the rules and kept current. Documents only outside the repository earn at most 2 of 4, because they can't be read. Owner's decision.

## 2026-12-23 — A rating without evidence is not a rating
When no quote for a criterion holds up after a second try, the criterion is left out of the average and named in the report. Scoring it 0 would punish the repository for the model's mistake.

## 2026-12-23 — Guides ship inside the package
They live in `src/plumbline/knowledge/`, not at the top level, so the container and any install always have them.

## 2026-12-23 — The model provider retries declined requests
Reviewed code can touch security topics. The provider's own fallback answers when Claude Sonnet declines a request.

## 2026-12-23 — Missing things are reported with the places searched
"No CI" has no line to quote. Only fact checks may report something missing, with the paths searched as evidence. The model can't.

## 2026-12-23 — A test gate counts with or without CI
A deploy script that stops on failed tests earns credit. The highest score still needs tests on every push. Owner's decision, because the framework deploys through scripts.

## 2026-12-23 — Private repositories stay on the command line
They may be sent to Anthropic and Bedrock, but never to Azure or the tracing service. Public results show them as `private-01`. CI uses public repositories only.

## 2026-12-23 — The owner scores the golden set first
20 repositories × 5 categories, scored by hand before seeing any tool result. 8 are for tuning and 12 are held out; agreement is reported for both.

## 2026-12-23 — Review limits
$0.50 per review, $5 per day, 3 reviews per visitor per day. An unchanged commit returns the saved report.

## 2026-12-23 — One small EC2, always on
API, worker and PostgreSQL in containers on one server, to keep the cost low and the link working.

## 2026-12-23 — Containers run on a separate server
The development server has about 1 GB of memory available and an almost full disk.

## 2026-12-23 — Private until milestone 3
The repository goes public after the evaluation works and its history has been checked for private details.
