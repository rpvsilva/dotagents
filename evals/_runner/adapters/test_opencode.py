"""Tests for the OpenCode adapter (`adapters/opencode.py`), on the JSON event streams in `fixtures/opencode/` (from
opencode 2.5.1 runs against a stub model), a hand-written session database in the run's home, and through `run.py`
with a fake `opencode` on `PATH`."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNNER = HERE.parent
EVALS = RUNNER.parent
REPO = EVALS.parent
sys.path.insert(0, str(RUNNER))
sys.path.insert(0, str(EVALS))

import adapters  # noqa: E402
import results  # noqa: E402
import run  # noqa: E402
from testlib import EvalSandbox  # noqa: E402

FIXTURES = HERE / "fixtures" / "opencode"
MINIMAL = RUNNER / "fixtures" / "cases" / "good" / "configure" / "minimal"
CAPS = {"turns": 12, "secs": 300.0, "cost_usd": 1.5}
MODEL = "qwen3-8-27b"
URL = "https://gateway.example/v1"
ROOT = "ses_d9043771fffeFet1HJecgICaM4"  # the session of fixtures/opencode/pass.jsonl
RUN = ["opencode", "run", "--standalone", "--auto", "--format", "json"]


def settings(*args):
    subprocess.run(["bash", str(REPO / "scripts" / "settings.sh"), *args], check=True, capture_output=True)


def write_db(home, sessions):
    """An OpenCode database in `home`: sessions as {id: (parent id, version, [(model id, tokens)])}, beside a
    credential table the adapter must never read."""
    db = Path(home) / ".local" / "share" / "opencode" / "opencode.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db)
    conn.executescript("""
        create table session_v2 (id text primary key, parent_id text, version text not null);
        create table session_message (id text primary key, session_id text not null, type text not null,
          seq integer not null, data text not null);
        create table credential (id text primary key, value text not null);
        insert into credential values ('c', 'sk-secret');""")
    seq = 0
    for sid, (parent, version, replies) in sessions.items():
        conn.execute("insert into session_v2 values (?, ?, ?)", (sid, parent, version))
        conn.execute("insert into session_message values (?, ?, 'user', ?, '{}')", (f"u{sid}", sid, seq))
        for model, tokens in replies:
            seq += 1
            conn.execute("insert into session_message values (?, ?, 'assistant', ?, ?)",
                         (f"m{seq}", sid, seq, json.dumps({"model": {"id": model, "providerID": "gateway"},
                                                           "tokens": tokens})))
    conn.commit()
    conn.close()


def tokens(i, o, r=0, read=0, write=0):
    return {"input": i, "output": o, "reasoning": r, "cache": {"read": read, "write": write}}


class AdapterTest(EvalSandbox):
    def setUp(self):
        super().setUp()
        self.oc = adapters.load("opencode")
        self.eval_home = self.tmp / "eval-home"
        self.eval_home.mkdir()

    def test_installs_for_opencode_and_needs_a_model_given(self):
        self.assertEqual(self.oc.INSTALL_WORD, "opencode")
        self.assertFalse(self.oc.USES_CASE_MODEL)
        self.assertEqual(tuple(self.oc.AUTH_VARS), ("GATEWAY_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"))
        self.assertIn("GATEWAY_API_KEY", self.oc.RENEW)

    def test_prepare_home_makes_the_config_folder_install_sh_needs(self):
        self.oc.prepare_home(self.eval_home)
        folder = self.eval_home / ".config" / "opencode"
        self.assertTrue(folder.is_dir())
        self.assertEqual(list(folder.iterdir()), [])

    def test_command_without_a_gateway_picks_opencodes_own_provider(self):
        self.assertEqual(self.oc.command("set max_parallel to 2", "claude-sonnet-5-5", CAPS, self.tmp / "work"),
                         [*RUN, "-m", "anthropic/claude-sonnet-5-5", "set max_parallel to 2"])
        self.assertEqual(self.oc.command("go", "gpt-5", CAPS, self.tmp / "work"), [*RUN, "-m", "openai/gpt-5", "go"])

    def test_command_goes_through_the_gateway_listing_the_model(self):
        settings("set", "remote", "base_url", URL, "--machine")
        settings("set", "remote", "gateway_api", "anthropic", "--machine")
        argv = self.oc.command("go", MODEL, CAPS, self.tmp / "work")
        self.assertEqual(argv[0], "env")
        name, _, content = argv[1].partition("=")
        self.assertEqual(name, "OPENCODE_CONFIG_CONTENT")
        self.assertEqual(json.loads(content), {"providers": {"gateway": {
            "name": "gateway", "env": ["GATEWAY_API_KEY"], "package": "@opencode/ai/providers/anthropic-compatible",
            "settings": {"baseURL": URL}, "models": {MODEL: {"name": MODEL}}}}})
        self.assertEqual(argv[2:], [*RUN, "-m", f"gateway/{MODEL}", "go"])

    def test_the_anthropic_api_gets_the_url_with_v1_once(self):
        settings("set", "remote", "gateway_api", "anthropic", "--machine")
        for url, want in [("https://gw.example/", "https://gw.example/v1"), ("https://gw.example/v1", "https://gw.example/v1"),
                          ("https://gw.example/anthropic", "https://gw.example/anthropic/v1")]:
            settings("set", "remote", "base_url", url, "--machine")
            content = json.loads(self.oc.command("go", MODEL, CAPS, self.tmp)[1].partition("=")[2])
            self.assertEqual(content["providers"]["gateway"]["settings"]["baseURL"], want, url)
        # The Chat API takes the URL as it is.
        settings("set", "remote", "gateway_api", "openai-chat", "--machine")
        settings("set", "remote", "base_url", "https://gw.example/", "--machine")
        content = json.loads(self.oc.command("go", MODEL, CAPS, self.tmp)[1].partition("=")[2])
        self.assertEqual(content["providers"]["gateway"]["settings"]["baseURL"], "https://gw.example/")

    def test_remote_models_renames_the_model_for_the_gateway(self):
        settings("set", "remote", "base_url", URL, "--machine")
        settings("set", "remote", "models", "claude-haiku-5-5=openrouter/anthropic/claude-haiku-5.5,other=x/y",
                 "--machine")
        argv = self.oc.command("go", "claude-haiku-5-5", CAPS, self.tmp)
        content = json.loads(argv[1].partition("=")[2])
        self.assertEqual(content["providers"]["gateway"]["models"],
                         {"openrouter/anthropic/claude-haiku-5.5": {"name": "openrouter/anthropic/claude-haiku-5.5"}})
        self.assertEqual(argv[-3:], ["-m", "gateway/openrouter/anthropic/claude-haiku-5.5", "go"])
        # A model with no entry keeps its name; without a gateway nothing is renamed.
        self.assertEqual(self.oc.command("go", MODEL, CAPS, self.tmp)[-2], f"gateway/{MODEL}")
        settings("unset", "remote", "base_url", "--machine")
        self.assertEqual(self.oc.command("go", "claude-haiku-5-5", CAPS, self.tmp)[-2], "anthropic/claude-haiku-5-5")

    def test_the_gateway_api_defaults_to_openai_chat(self):
        settings("set", "remote", "base_url", URL, "--machine")
        content = json.loads(self.oc.command("go", MODEL, CAPS, self.tmp)[1].partition("=")[2])
        self.assertEqual(content["providers"]["gateway"]["package"], "@opencode/ai/providers/openai-compatible")

    def test_command_never_holds_a_key(self):
        settings("set", "remote", "base_url", URL, "--machine")
        argv = " ".join(self.oc.command("go", MODEL, CAPS, self.tmp))
        for token in self.tokens.values():
            self.assertNotIn(token, argv)

    def test_command_refuses_a_prompt_read_as_an_option(self):
        for prompt in ("-p", "--help me", "  -x"):
            with self.assertRaises(ValueError):
                self.oc.command(prompt, MODEL, CAPS, self.tmp)


class ParseTest(EvalSandbox):
    def setUp(self):
        super().setUp()
        self.oc = adapters.load("opencode")
        self.run_dir = self.tmp / "run"
        self.run_dir.mkdir()
        self.eval_home = self.tmp / "eval-home"

    def parse(self, transcript=None):
        if transcript:
            shutil.copy(FIXTURES / f"{transcript}.jsonl", self.run_dir / adapters.TRANSCRIPT)
        return self.oc.parse(self.run_dir, self.eval_home, self.tmp / "work")

    def answer(self, transcript=None):
        if transcript:
            shutil.copy(FIXTURES / f"{transcript}.jsonl", self.run_dir / adapters.TRANSCRIPT)
        return self.oc.answer(self.run_dir)

    def test_pass_counts_turns_and_reads_tokens_subagents_and_version_from_the_database(self):
        write_db(self.eval_home, {
            ROOT: (None, "2.5.1", [(MODEL, tokens(10, 5, 2, 100, 3)), (MODEL, tokens(20, 5))]),
            "ses_kid": (ROOT, "2.5.1", [("claude-haiku-5-5", tokens(7, 3))]),
            "ses_grandkid": ("ses_kid", "2.5.1", [(MODEL, tokens(1, 1))]),
            "ses_other": (None, "2.5.0", [(MODEL, tokens(1000, 1000))]),
        })
        self.assertEqual(self.parse("pass"), {
            "tokens": {MODEL: {"input": 31, "output": 13, "cacheRead": 100, "cacheWrite5m": 3, "cacheWrite1h": 0},
                       "claude-haiku-5-5": {"input": 7, "output": 3, "cacheRead": 0, "cacheWrite5m": 0,
                                            "cacheWrite1h": 0}},
            "turns": 4, "duration_s": None, "capped": None, "tool_version": "2.5.1", "spawned_agents": 2,
            "error": None})

    def test_tokens_under_a_renamed_models_gateway_name_go_back_under_its_name(self):
        settings("set", "remote", "models", "claude-haiku-5-5=openrouter/anthropic/claude-haiku-5.5", "--machine")
        write_db(self.eval_home, {
            ROOT: (None, "2.5.1", [("openrouter/anthropic/claude-haiku-5.5", tokens(10, 5)), (MODEL, tokens(1, 1))]),
            "ses_kid": (ROOT, "2.5.1", [("openrouter/anthropic/claude-haiku-5.5", tokens(3, 2, 1, 7, 4))]),
        })
        self.assertEqual(self.parse("pass")["tokens"], {
            "claude-haiku-5-5": {"input": 13, "output": 8, "cacheRead": 7, "cacheWrite5m": 4, "cacheWrite1h": 0},
            MODEL: {"input": 1, "output": 1, "cacheRead": 0, "cacheWrite5m": 0, "cacheWrite1h": 0}})

    def test_without_the_database_the_streams_tokens_count_under_unknown(self):
        got = self.parse("pass")
        self.assertEqual(got["tokens"], {"unknown": {"input": 40, "output": 20, "cacheRead": 0, "cacheWrite5m": 0,
                                                     "cacheWrite1h": 0}})
        self.assertEqual((got["turns"], got["spawned_agents"], got["tool_version"], got["error"]), (4, 1, None, None))

    def test_a_database_without_the_runs_session_is_not_read(self):
        write_db(self.eval_home, {"ses_other": (None, "2.5.0", [(MODEL, tokens(1000, 1000))])})
        self.assertEqual(list(self.parse("pass")["tokens"]), ["unknown"])

    def test_an_error_with_http_status_401_is_an_auth_error(self):
        got = self.parse("auth")
        self.assertEqual((got["error"], got["turns"]), ("auth", None))

    def test_any_other_error_is_a_tool_error(self):
        # OpenCode named this 500 provider.auth from its body; only the status makes it auth.
        self.assertEqual(self.parse("server-error")["error"], "tool")

    def test_a_stream_cut_before_a_step_finished_is_a_tool_error(self):
        got = self.parse("cut")
        self.assertEqual((got["error"], got["turns"]), ("tool", None))

    def test_no_transcript_is_a_tool_error(self):
        got = self.parse()
        self.assertEqual((got["error"], got["turns"], got["tokens"], got["spawned_agents"]), ("tool", None, None, 0))

    def test_answer_is_the_last_text_part(self):
        self.assertEqual(self.answer("pass"), "Done: max_parallel is 2 in this repo.")

    def test_answer_is_none_without_a_text_part_or_a_transcript(self):
        self.assertIsNone(self.answer())
        self.assertIsNone(self.answer("auth"))


class RunTest(EvalSandbox):
    """`run.py --tool opencode` on an unchanged case, with a fake `opencode` that writes the setting the case's check
    looks for and prints a fixture stream."""

    def setUp(self):
        super().setUp()
        self.evals = self.tmp / "evals"
        self.seen = self.tmp / "seen"
        self.out = self.tmp / "out.txt"
        self.case = self.evals / "configure" / "quick"
        shutil.copytree(MINIMAL, self.case)

    def fake_opencode(self, stream, extra=""):
        self.fake_bin("opencode", f'printf "%s\\n" "$@" >"{self.seen}.argv"\n'
                                  f'{{ pwd; echo "$GATEWAY_API_KEY"; echo "$CURSOR_API_KEY"; echo "$CODEX_API_KEY"; '
                                  f'test -d "$HOME/.config/opencode" && echo oc-dir; }} >"{self.seen}"\n'
                                  "mkdir -p .agents && echo '{}' >.agents/settings.json\n"
                                  f'{extra}\ncat "{FIXTURES / stream}"\n')

    def run_cases(self, model=MODEL):
        with open(self.out, "a") as out:
            got = run.run_cases("opencode", "HEAD", [self.case], runs=1, model=model, out=out)
        entry = got["runs"][0]
        return entry["dir"], results.read(entry["dir"])

    def test_a_passing_run_saves_its_tokens_and_turns(self):
        self.fake_opencode("pass.jsonl")
        d, res = self.run_cases()
        self.assertEqual(d.relative_to(self.results).parts[0], "opencode")
        self.assertEqual((res["tool"], res["model"]), ("opencode", MODEL))
        self.assertTrue(res["passed"])
        self.assertEqual(res["tokens"]["unknown"]["input"], 40)
        self.assertEqual((res["turns"], res["capped"], res["error"]), (4, None, None))
        self.assertEqual((d / adapters.TRANSCRIPT).read_text(), (FIXTURES / "pass.jsonl").read_text())

    def test_the_tool_runs_in_the_work_folder_with_its_config_folder_made(self):
        self.fake_opencode("pass.jsonl")
        self.run_cases()
        work, *_, oc_dir = self.seen.read_text().splitlines()
        argv = Path(f"{self.seen}.argv").read_text().splitlines()
        self.assertEqual(Path(work).name, "work")
        self.assertEqual(argv[argv.index("-m") + 1], f"openai/{MODEL}")
        self.assertEqual(oc_dir, "oc-dir")

    def test_a_failed_run_saves_a_tool_error(self):
        self.fake_opencode("server-error.jsonl")
        _, res = self.run_cases()
        self.assertFalse(res["passed"])
        self.assertEqual(res["error"], "tool")

    def test_the_key_reaches_only_the_tool_and_no_kept_file(self):
        self.fake_opencode("pass.jsonl", 'echo "$GATEWAY_API_KEY" >leak.txt; echo "key $GATEWAY_API_KEY"\n'
                                         'echo "$GATEWAY_API_KEY" >"$HOME/.config/opencode/leak.txt"; '
                                         'echo "$GATEWAY_API_KEY" >&2')
        d, _ = self.run_cases()
        key, cursor_key, codex_key = self.seen.read_text().splitlines()[1:4]
        self.assertEqual(key, self.tokens["GATEWAY_API_KEY"])
        self.assertEqual((cursor_key, codex_key), ("", ""))
        self.assertTrue((d / "work" / "leak.txt").is_file())
        kept = [p for p in d.rglob("*") if p.is_file()] + [self.out]
        for path in kept:
            for token in self.tokens.values():
                self.assertNotIn(token.encode(), path.read_bytes(), str(path))

    def test_a_run_without_a_model_is_refused(self):
        self.fake_opencode("pass.jsonl")
        with self.assertRaises(run.RunError) as caught:
            with open(os.devnull, "w") as out:
                run.run_cases("opencode", "HEAD", [self.case], runs=1, out=out)
        self.assertIn("--model", str(caught.exception))
        self.assertFalse(self.seen.exists())
