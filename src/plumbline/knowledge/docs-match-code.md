# Documentation that matches the code

Wrong documentation is worse than none. An AI trusts it and builds on it.

## How to judge it

Take concrete claims from the documentation and look for them in the code:

- Commands: does the named script exist in `package.json`, the Makefile or the scripts folder?
- Paths: do the named folders and files exist?
- Names: do the functions, tables, routes and settings in the documents appear in the code?
- Versions: does the stack described match the dependency files?
- Behavior: when a document says a job retries three times or a limit is 20, does the code say the same?

## What good looks like

- Claims that can be checked are correct, including the small ones.
- Documents name real files and functions, so they can be checked at all.
- Features that aren't built yet are marked as planned.
- Recent decisions show up in the documents they affect.

## Signs of trouble

- Setup steps that miss a required setting.
- Documents that describe an earlier design.
- Only general statements that nobody could prove wrong.

One wrong detail in an otherwise accurate set is a small problem. A wrong command, a wrong safety rule or a description of a different design is a serious one.
