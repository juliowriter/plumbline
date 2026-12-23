# Tests

Tests are how an AI finds out that it broke something. They matter most where a mistake costs money, loses data or exposes someone.

## What good looks like

- Business rules live in plain functions, apart from the web framework and the database, so they are easy to test. A folder such as `domain/` makes this visible.
- Tests cover the rules that matter: prices, permissions, limits, state changes, dates and money.
- Tests check outcomes and edge cases, such as an empty input, a repeated payment message or an expired link.
- Test names say what must hold, so a failure explains itself.
- Every fixed bug that could return has a test.
- One command runs everything quickly, without real outside services.
- Failing tests stop a change: on every push, or at least before a deploy.

## Signs of trouble

- Only a sample test from the framework.
- Tests that check that a page loads, while pricing or access rules have none.
- Tests that repeat the code, or replace so much with fakes that nothing real is checked.
- Tests that exist but aren't run by anything.

Many shallow tests are worth less than a few that protect the important rules.
