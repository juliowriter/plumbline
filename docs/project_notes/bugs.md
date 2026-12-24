# Bugs and Lessons

Fixed bugs that taught something reusable, newest first.

---

- **Visitors' addresses were in the logs.** The database only had a hash, but uvicorn's access log wrote each address to CloudWatch. Found by reading the live logs.
- **The rollback started the broken version again.** Compose prefers exported variables to the `.env` file, and the deploy had exported the new image's name. Only a test with a worker that crashes after the switch showed it. Repeat that test after changing `deploy/deploy.sh`.
- **Private reviews left call records in Langfuse.** Langfuse registers itself for the whole process, and the Anthropic library then sends its own record of each call: tokens, cost and time, without text or names. Langfuse now has a separate provider. Reading back what was stored found it, not a test.
- **Reviews used up GitHub's hourly limit.** Reading one file per request took about 150 requests a review, and the limit is shared by all of a user's tokens. Files are now read 50 at a time through GraphQL.
- **New keys didn't reach a running worker.** Compose reads `.env` only when it creates a container, so nothing was traced. `make remote-keys` now applies them.
- **Common words decided searches.** The word search has no language, so "the" and "how" counted and long marketing texts won. They are now skipped. Asking questions with known answers found it.
- **Generated rules counted as documentation.** Next.js writes an `AGENTS.md` with its own advice, which looked like a project document. Text between a framework's markers is now ignored. Comparing old and new results on real projects found it; the unit tests didn't.
- **Fact checks could quote a secret.** Only the secrets check hid values; another check could quote the same line, such as a commit message or a heading. Every other check now gets a copy with secrets hidden.
- **Installing a test tool counted as running it.** `pip install pytest` in CI looked like a test gate. Commands are now split and install steps ignored. False credit on the gate matters most, because it sets two caps.
- **Example links counted as broken.** Links inside code blocks in documentation templates were checked. Code blocks are now skipped.
- **Headings were quoted as commands.** "Build & Deploy" was given as evidence of a deploy command. Only code is searched now.
- **Logs written as tables looked empty.** Entries are now counted as sections, bullets or table rows.
- **Config files weren't read.** Secrets in `.properties` or `.xml` files would have been missed.
