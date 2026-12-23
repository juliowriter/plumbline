# Bugs and Lessons

Fixed bugs that taught something reusable, newest first.

---

- **Installing a test tool counted as running it.** `pip install pytest` in CI looked like a test gate. Commands are now split and install steps ignored. False credit on the gate matters most, because it sets two caps.
- **Example links counted as broken.** Links inside code blocks in documentation templates were checked. Code blocks are now skipped.
- **Headings were quoted as commands.** "Build & Deploy" was given as evidence of a deploy command. Only code is searched now.
- **Logs written as tables looked empty.** Entries are now counted as sections, bullets or table rows.
- **Config files weren't read.** Secrets in `.properties` or `.xml` files would have been missed.
