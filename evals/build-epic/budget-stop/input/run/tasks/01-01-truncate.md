# 01-01: truncate
Status: ready
Ticket: 01
Blocked by: none
Writes: todo/textutil/truncate.py, tests/textutil/truncate_test.py
Tier: low

## What to build
The `truncate(text, width)` helper, as spec behaviour 1 says.

## Acceptance criteria
- [ ] `todo/textutil/truncate.py` defines `truncate(text, width)` as spec behaviour 1 says.
- [ ] `tests/textutil/truncate_test.py` tests it on a normal case and an edge case.

## Check
`tests/textutil/truncate_test.py`, then the full Checks command in map.md.

## Pointers
Spec behaviour 1; map.md `Area: textutil`.
