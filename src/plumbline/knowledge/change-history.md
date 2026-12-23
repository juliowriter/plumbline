# Change history

An AI sees what the code does, but not why. Without the reasons, it "fixes" things that were done on purpose.

## What good looks like

- A decision log records each important choice: the date, what was decided, why, and what was rejected. It says who decided when that matters.
- Decisions that were replaced stay in the log and point to the new one.
- A bug log records the cause and the lesson, not only that something was fixed.
- Open problems are listed, so nobody mistakes them for finished work.
- A page of key facts holds names, limits and addresses that are looked up often, without secrets.
- Commit messages say what changed, and why when it isn't obvious.
- Dependencies are pinned with a lockfile, so the same code gives the same result later.

## Other ways that work

The place and the name don't matter. These are just as good when they give the reasons:

- One page per decision, such as ADRs or RFCs.
- A "Decisions" section inside the document about that part of the system.
- Comments beside the code that give the reason for an unusual choice.
- Post-mortems, release notes or GitHub releases that explain what changed and why.

## Signs of trouble

- Entries without a reason: "Switched to PostgreSQL".
- A log that stopped long before the latest commits.
- Commits named "fix", "update" or "wip".
- One huge first commit that hides how the project came to be.
