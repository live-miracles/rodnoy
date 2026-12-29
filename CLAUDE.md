# Agent Guide

- `GLOSSARY.md`: the project's terms, used in code, UI and issues.
- `docs/adr/`: decisions and why. Read the ones that touch the area, and say so when you contradict one.
- `docs/agents/issue-tracker.md`: GitHub Issues and triage labels. The work is planned there, in build order.

Rodnoy supports Windows only. Code must run there; develop on any OS.

Checks, also run by the pre-commit hook (`git config core.hooksPath .githooks`) and CI:

```sh
uv run ruff format
uv run ruff check
uv run ty check
uv run pytest
```
