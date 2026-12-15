"""Saved runs: the `result.json` every eval run writes, the store holding them and the reuse lookup.

Store root: `--results`, else `EVALS_RESULTS`, else `~/.agents/evals/results`; never inside the repo. One run's folder:
`<root>/<tool>/<ref sha>/<model>/<case>/<case hash>/run-<n>/`, so a saved run is reused only when the tool, the
ref's commit, the model and every case file that changes a run (`case_hash`) are unchanged (spec open question
20). A remote run adds its backend to the tool folder: `<root>/<tool>@<backend>/...` (`claude@docker`, one segment, so the
depth is the same), so local and remote runs, and runs of two backends, are never reused for each other; its
`result.json` keeps `tool` plain (the judge loads the adapter from it) and says `remote: true` and the `backend`.
A run is finished once its `result.json` exists: `write()` puts it in place last, in one rename.

Unknown values are `null`, never 0: a field the caller leaves out is saved as `null`.
"""
import hashlib
import json
import os
import re
from pathlib import Path

SCHEMA = 1
RESULT = "result.json"
FIELDS = ("schema", "tool", "tool_version", "model", "ref", "ref_sha", "case", "case_hash", "run", "checks",
          "checks_hash", "passed", "tokens", "cost_usd", "cost_basis", "pricing_as_of", "turns", "duration_s", "capped",
          "subagents", "error", "rubric", "transcript", "remote", "backend", "unenforced")


def write(result_dir, result):
    """Save `result` as `<result_dir>/result.json`, every field present, `null` where unknown."""
    unknown = sorted(set(result) - set(FIELDS))
    if unknown:
        raise ValueError(f"unknown result field(s): {', '.join(unknown)}")
    full = {field: result.get(field) for field in FIELDS}
    if full["schema"] is None:
        full["schema"] = SCHEMA
    result_dir = Path(result_dir)
    result_dir.mkdir(parents=True, exist_ok=True)
    tmp = result_dir / (RESULT + ".tmp")
    tmp.write_text(json.dumps(full, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, result_dir / RESULT)


def read(result_dir):
    """The saved result, with any field missing from the file as `null`."""
    saved = json.loads((Path(result_dir) / RESULT).read_text())
    return {field: saved.get(field) for field in FIELDS}


# `case.json` fields that change no run: grading redoes the rubric's, and run n of a case is the same whatever `runs`.
GRADING_FIELDS = ("rubric", "judge_model", "runs")


def _case_json(case_dir):
    """`case.json`'s bytes as hashed: without `GRADING_FIELDS`, keys sorted; as they are when not a JSON object.
    Returns the bytes and the rubric file it names (`rubric.md` by default)."""
    raw = (case_dir / "case.json").read_bytes() if (case_dir / "case.json").is_file() else b""
    try:
        data = json.loads(raw)
    except ValueError:
        return raw, "rubric.md"
    if not isinstance(data, dict):
        return raw, "rubric.md"
    rubric = data.get("rubric") if isinstance(data.get("rubric"), str) else "rubric.md"
    kept = {k: v for k, v in data.items() if k not in GRADING_FIELDS}
    return json.dumps(kept, sort_keys=True, separators=(",", ":")).encode("utf-8"), rubric


def case_hash(case_dir):
    """sha256 over what changes a run of the case: each relative path and the sha256 of its contents, in path order,
    leaving out what grading redoes with no run (`checks/`, `rubric.md` and the rubric file `case.json` names, and
    `case.json`'s `GRADING_FIELDS`). A run's checks and rubric are hashed apart, as `checks_hash` and
    `rubric.rubric_hash`."""
    case_dir = Path(case_dir)
    case_json, rubric = _case_json(case_dir)
    skip = {"rubric.md", rubric}
    files = sorted(rel for rel in (p.relative_to(case_dir).as_posix() for p in case_dir.rglob("*") if p.is_file())
                   if rel not in skip and not rel.startswith("checks/"))
    h = hashlib.sha256()
    for rel in files:
        data = case_json if rel == "case.json" else (case_dir / rel).read_bytes()
        h.update(rel.encode("utf-8") + b"\0" + hashlib.sha256(data).digest())
    return h.hexdigest()


def store_root(results=None):
    """The `--results` value, else `EVALS_RESULTS`, else `~/.agents/evals/results`."""
    root = results or os.environ.get("EVALS_RESULTS") or Path.home() / ".agents" / "evals" / "results"
    return Path(root).expanduser()


def _parts(value):
    parts = str(value).split("/")
    if not value or value.startswith("/") or any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"not a store key: {value!r}")
    return parts


BACKEND = re.compile(r"[a-z][a-z0-9_-]*")


def model_folder(model):
    """`model` as one folder name: a gateway's ids may hold a `/` (`openrouter/openai/...`), kept as `%2F` (and `%` as
    `%25`, so it reads back); an id with neither keeps its name."""
    return str(model).replace("%", "%25").replace("/", "%2F")


def key_dir(root, tool, sha, model, case, case_hash, backend=None):
    """The folder holding every run of one key; `case` may hold a `/` (`<skill>/<case>`), `model` too (`model_folder`).
    With a `backend` (one plain segment, `[a-z][a-z0-9_-]*`) the tool folder is `<tool>@<backend>`."""
    model = model_folder(model) if model else model
    for value in (tool, sha, model, case_hash):
        if len(_parts(value)) != 1:
            raise ValueError(f"not a store key: {value!r}")
    if backend is not None:
        if not isinstance(backend, str) or not BACKEND.fullmatch(backend):
            raise ValueError(f"not a backend: {backend!r}")
        tool = f"{tool}@{backend}"
    return Path(root).joinpath(tool, sha, model, *_parts(case), case_hash)


def run_dir(root, tool, sha, model, case, case_hash, n, backend=None):
    """The folder of run `n` (from 1) of one key."""
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError(f"not a run number: {n!r}")
    return key_dir(root, tool, sha, model, case, case_hash, backend) / f"run-{n}"


def saved_runs(root, tool, sha, model, case, case_hash, backend=None):
    """The folders of the key's finished runs (those holding `result.json`), in run order."""
    d = key_dir(root, tool, sha, model, case, case_hash, backend)
    if not d.is_dir():
        return []
    runs = [(int(m.group(1)), p) for p in d.iterdir() if (m := re.fullmatch(r"run-([1-9][0-9]*)", p.name))]
    return [p for _, p in sorted(runs) if (p / RESULT).is_file()]
