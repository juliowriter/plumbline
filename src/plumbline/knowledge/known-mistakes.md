# Known mistakes

An AI repeats a mistake in every new session unless the project writes it down. A short list of known mistakes in the rules file prevents the most expensive ones.

## What good looks like

- Each entry names a trap that is specific to this project: a library that returns booleans as `0` and `1`, a build command that must not run while the app is live, a setting that needs a full restart.
- It says what goes wrong, and what to do instead. Ideally it names the function or file to use.
- The list holds traps that can't be seen by reading the code nearby. If the code makes it obvious, it doesn't belong there.
- Entries come from real incidents. The bug log holds the full story, and the rules file holds one line.
- Old entries are removed once the cause is gone.

## Signs of trouble

- No such list, although the bug log or commit history shows repeated problems.
- Entries that restate language basics.
- Warnings without a reason or an alternative, such as "be careful with dates".
