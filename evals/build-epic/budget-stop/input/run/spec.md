# Spec: text helpers

## Goal

Add six small, independent text helpers to a new package `todo/textutil/`, one module each, with its own test file under `tests/textutil/`. Nothing in the CLI calls them yet.

## Behaviours

1. `truncate(text, width)` in `todo/textutil/truncate.py` returns `text` when it fits in `width`, else the first `width - 1` characters and `…`.
2. `pluralize(count, word)` in `todo/textutil/pluralize.py` returns `1 word` for 1 and `N words` otherwise.
3. `slugify(text)` in `todo/textutil/slugify.py` lowercases, turns each run of non-alphanumerics into one `-` and strips `-` from both ends.
4. `pad_table(rows)` in `todo/textutil/pad_table.py` pads each column of a list of string rows to its widest cell and joins cells with two spaces.
5. `wrap(text, width)` in `todo/textutil/wrap.py` returns the lines of `text` broken at spaces so none is longer than `width` (a longer word stays whole on its own line).
6. `initials(name)` in `todo/textutil/initials.py` returns the upper-cased first letter of each word of `name`.

## Out of scope

- Using the helpers in a command or in `README.md`.

## Open questions

1. Does `truncate` with `width` under 1 raise? [Assumed: yes, `ValueError`.]
