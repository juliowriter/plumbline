# The rules file

A rules file (`CLAUDE.md`, `AGENTS.md` or similar) is read by the AI at the start of every task. It is the most valuable page in the repository, and every line in it has a cost, so it must be short and specific.

## What good looks like

- One or two sentences say what the product does and for whom.
- The stack is named with versions, because an AI otherwise guesses from older training data.
- Exact commands are given for running, testing, building, deploying and reading logs. Each has a short comment that says when to use it.
- Rules are concrete and checkable. "Pure logic goes in `src/domain/` with tests in `tests/`" can be followed. "Write clean code" can't.
- Rules that protect money, data or customers come first and say what must never happen without a person's approval.
- Where the code runs is clear: development, production, and what is different between them.
- It stays near 100 lines. Details live in the documentation, and the rules file points to them.

## Signs of trouble

- General advice that would fit any project.
- A long file that mixes rules, history and reference material.
- Commands that no longer exist, or a stack that doesn't match the dependency files.
- Generated text that nobody adapted to the project.
- Only backup or repository notes, with nothing about how to work on the code.
