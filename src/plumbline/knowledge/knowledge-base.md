# The knowledge base

Documentation works for an AI when it can find the right page without reading everything. The pattern is three steps: the rules file lists the areas, each area has an index, and the index points to the document.

## What good looks like

- `docs/` is split into folders by subject, such as `payments` or `database`, not by document type.
- Every folder has one `INDEX.md` that lists all its documents. Each description is specific enough to decide whether to open the page. "Tables, columns and enums for orders" helps. "Technical details" doesn't.
- The rules file has a table of the areas, their paths and what they cover.
- Every document opens with a sentence that says what it covers and when to read it.
- Tables hold structured facts: routes, columns, settings, servers.
- Documents stay under about 500 lines and are split when they grow.
- There is a written rule for updating: which change requires which document to change.
- The README is for people. It says what the project is, how to start it and where to read more.

## Signs of trouble

- A flat folder of files with names like `notes2.md`.
- Several documents that describe the same thing differently.
- An index that misses documents, or links that lead nowhere.
- A README left over from a framework's template.
- Plans and finished work mixed together, so a reader can't tell what exists.
