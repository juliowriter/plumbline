# The knowledge base

Documentation works for an AI when it can find the right, current information without reading everything. Judge that result, not the format. A pattern that works well has three steps: the rules file lists the areas, each area has an index, and the index points to the document.

## What good looks like

This is what the pattern looks like when it is done well:

- `docs/` is split into folders by subject, such as `payments` or `database`, not by document type.
- Every folder has one `INDEX.md` that lists all its documents. Each description is specific enough to decide whether to open the page. "Tables, columns and enums for orders" helps. "Technical details" doesn't.
- The rules file has a table of the areas, their paths and what they cover.
- Every document opens with a sentence that says what it covers and when to read it.
- Tables hold structured facts: routes, columns, settings, servers.
- Documents stay under about 500 lines and are split when they grow.
- There is a written rule for updating: which change requires which document to change.
- The README is for people. It says what the project is, how to start it and where to read more.

## Other ways that work

These are just as good when they cover the same ground:

- Documents in any folder, with any name, as long as something leads to them.
- A documentation site with a menu, or an `llms.txt` that lists the pages.
- AI skills, or a rules file in each folder, that load when they apply.
- A search tool or RAG over the project's documents, when three things are true. It is set up in the repository. The rules tell the AI when to use it. Its index stays current, by itself or through a written step.

Three cases are different:

- Comments that say what each source file is for help once the file is open. They don't show how the parts fit together or how to run them. They earn part of the credit, and more when a map in the rules leads to the files.
- Search built for the product's customers, such as a chatbot, doesn't help anyone work on the code.
- Documents kept only outside the repository, such as in Notion or Confluence, can't be checked. They earn part of the credit, never all of it.

## Signs of trouble

- A search index that nobody updates. It gives old answers with confidence.
- A flat folder of files with names like `notes2.md`.
- Several documents that describe the same thing differently.
- An index that misses documents, or links that lead nowhere.
- A README left over from a framework's template.
- Plans and finished work mixed together, so a reader can't tell what exists.
