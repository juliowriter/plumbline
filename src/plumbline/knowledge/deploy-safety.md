# Deploy safety

A safe deploy can be run by anyone, stops when something is wrong, and can be undone.

## What good looks like

- One script does the whole deploy. It stops at the first error.
- Tests run first, and a failure ends the deploy before anything changes.
- The new version is built beside the running one, not on top of it.
- The new version is checked while the old one still serves visitors.
- After the switch, a health check confirms that the new version really answers. It checks that the process is new and stable, because a crashing app can look freshly started.
- If the check fails, the script puts the previous version back by itself.
- Database changes run in a safe order and are kept compatible with the previous version.
- Before a deploy changes the database, there is a recent backup, taken by the script or on a schedule. Someone has tested restoring it.
- Settings are listed in an example file, with a comment for each and no real values.
- Production needs a person's approval, and the rules say so.

## Signs of trouble

- Steps to type by hand from a document.
- A health check whose result is ignored.
- "Rollback" that only appears in a comment or a message.
- Migrations that delete or rewrite data, with no backup first.
- Building in the folder that is serving visitors.
- Copying files with a delete option and no list of what to keep.
- Real keys, passwords or customer data in the repository.
