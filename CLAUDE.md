# Agent Guide

- `GLOSSARY.md`: the project's terms, used in code, UI and issues.
- `docs/adr/`: decisions and why. Read the ones that touch the area, and say so when you contradict one.
- `scripts/screenshots.py`: see the window in any state. Use it after changing `src/rodnoy/web/`. Its states are the scenes in `tests/fake_window.py`, which `tests/test_page.py` shares.
- `docs/agents/issue-tracker.md`: GitHub Issues and triage labels. The work is planned there, in build order.

Rodnoy supports Windows only. Code must run there; develop on any OS.

CI runs all these checks. The pre-commit hook (`git config core.hooksPath .githooks`) skips `pytest`, so run it yourself:

```sh
uv run ruff format
uv run ruff check
npm run format # Biome: the page, Markdown, JSON and YAML
npm run lint   # oxlint: the page
uv run ty check
uv run pytest
```
