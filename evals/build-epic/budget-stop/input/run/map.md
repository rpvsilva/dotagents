# Map: text helpers

No `notes/` (areas.md: no exploration needed).

## Area: textutil (new package)

- `todo/textutil/__init__.py` stays empty. One module per helper, as the spec names them. Tests: `tests/textutil/<name>_test.py`, one file per helper, in the style of `tests/storage/storage_test.py` (plain pytest functions).

## Checks

```
capped -- python3 -I -m pytest -q -c pyproject.toml
```

From `.github/workflows/ci.yml` and `AGENTS.md`; it always runs the full suite.

Setup: none (the run has no network: the `python3` on PATH holds pytest).

## Invariants

- Package code never exits or replaces the process and never imports `pytest`/`_pytest`/`pluggy` (`AGENTS.md`).
- A helper is pure: it reads no file and no env var.

## Field matrix

None: the epic adds no command that creates, copies or moves items.

## Test isolation

- None: no task reads an env var.

## Gaps

- None.

## Lanes

- Lane 1: 01.
