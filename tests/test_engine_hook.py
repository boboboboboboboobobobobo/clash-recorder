"""engine_hook.py: the advise / planner / shadow switch play.py uses."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import engine_hook as H  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))


class FakeEx:
    def __init__(self):
        self.kb, self.memory, self.logs = KB, {}, []

    def log(self, rec):
        self.logs.append(rec)


def _set(engine, monkeypatch):
    monkeypatch.setattr(H, "engine", lambda: engine)


def test_advise_mode_is_plain_advise(monkeypatch):
    _set("advise", monkeypatch)
    calls = []
    monkeypatch.setattr(H.advise, "advise", lambda s, kb, fs, m: calls.append(1) or {"action": "wait", "why": "x"})
    out = H.decide(FakeEx(), {"status": "ok"})
    assert out["why"] == "x" and calls == [1]


def test_planner_error_falls_back_to_advise(monkeypatch):
    _set("planner", monkeypatch)
    import planner
    monkeypatch.setattr(planner, "plan", lambda *a, **k: {"action": "wait", "planner_error": "boom"})
    monkeypatch.setattr(H.advise, "advise", lambda s, kb, fs, m: {"action": "wait", "why": "advise"})
    ex = FakeEx()
    assert H.decide(ex, {"status": "ok"})["why"] == "advise"
    assert ex.logs and ex.logs[0]["event"] == "planner_error"


def test_shadow_plays_advise_and_logs_planner(monkeypatch, tmp_path):
    _set("shadow", monkeypatch)
    monkeypatch.setattr(H, "SHADOW_LOG", tmp_path / "shadow.jsonl")
    monkeypatch.setattr(H.advise, "advise", lambda s, kb, fs, m: {"action": "wait", "why": "advise"})
    import planner
    monkeypatch.setattr(planner, "plan", lambda *a, **k: {"action": "wait", "why": "planner says wait"})
    ex = FakeEx()
    assert H.decide(ex, {"status": "ok", "t": 3})["why"] == "advise"
    H.after_tick(ex)
    rec = json.loads((tmp_path / "shadow.jsonl").read_text().splitlines()[0])
    assert rec["advise"]["why"] == "advise" and rec["planner"]["why"] == "planner says wait"


def test_invalid_engine_value_means_advise(monkeypatch, tmp_path):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"engine": "bogus"}))
    monkeypatch.setattr(H, "CONFIG", cfg)
    monkeypatch.setitem(H._cfg, "t", -1e9)
    assert H.engine() == "advise"
