"""End-to-end test of the live loop with a fake window and a fake clock fed from saved frames."""
import json
import os
import time as real_time
import types
from pathlib import Path

import cv2
import pytest

from clash_recorder import recorder
from clash_recorder.analyze import load_config
from clash_recorder.window import Rect

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
CFG = load_config(ROOT / "config.json")


class _Stop(BaseException):
    """Ends the otherwise endless loop; not an Exception, so the loop's error guard does not swallow it."""


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def time(self):
        return 1_800_000_000.0 + self.now

    def sleep(self, dt):
        self.now += max(dt, 0.0)

    strftime = staticmethod(real_time.strftime)


def img(name):
    im = cv2.imread(str(FIX / name))
    assert im is not None
    return im


def run_loop(monkeypatch, tmp_path, frames, covered=(), cfg=None):
    """frames: list of images, or an Exception instance to raise from the capture on that iteration."""
    n = {"v": 0}                    # 1-based loop iteration, advanced once per loop by get_rect

    def fake_get_rect(h):
        n["v"] += 1
        if n["v"] > len(frames):
            raise _Stop()
        return Rect(0, 0, 524, 868)

    def fake_grab(rect, sct):
        f = frames[n["v"] - 1]
        if isinstance(f, Exception):
            raise f
        return f

    class Cap:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    w = recorder.win
    monkeypatch.setattr(w, "enable_dpi_awareness", lambda: None)
    monkeypatch.setattr(w, "find_window", lambda *a, **k: 1)
    monkeypatch.setattr(w, "get_rect", fake_get_rect)
    monkeypatch.setattr(w, "is_covered", lambda h, r: n["v"] in covered)
    monkeypatch.setattr(w, "new_capturer", lambda: Cap())
    monkeypatch.setattr(w, "grab", fake_grab)
    monkeypatch.setattr(w, "user32", types.SimpleNamespace(IsWindow=lambda h: True, IsIconic=lambda h: False))
    monkeypatch.setattr(recorder, "time", FakeClock())
    monkeypatch.setattr(recorder, "_errors_logged", 0)
    out = tmp_path / "state"
    with pytest.raises(_Stop):
        recorder.run(cfg or CFG, out, ROOT / "exemplars", 10.0)
    return out


def jl(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def test_a_match_start_to_end_with_result(monkeypatch, tmp_path):
    menu, battle, result = img("menu_full_no_hud.png"), img("towers_all_full.png"), img("result_3_crowns_1.png")
    frames = [menu] * 5 + [battle] * 25 + [result] * 60
    out = run_loop(monkeypatch, tmp_path, frames)
    events = jl(out / "events.jsonl")
    kinds = [e["type"] for e in events]
    assert kinds.count("match_start") == 1 and kinds.count("match_end") == 1
    end = next(e for e in events if e["type"] == "match_end")
    assert end["you_crowns"] == 3 and end["result_hint"] == "three_crown_win"
    assert 2.0 <= end["duration_s"] <= 3.5          # 25 battle frames at 0.1 s
    for name in end["end_frames"]:
        assert (out / "ends" / name).exists()
    assert len(end["end_frames"]) == 4          # last HUD frame, first non-HUD, 2 s later, at match end
    tl = jl(out / "timeline.jsonl")
    assert tl and all("towers" in r and "elixir" in r for r in tl)
    assert 3.5 <= max(r["elixir"] for r in tl) <= 4.5   # the fixture frame shows 4 elixir
    latest = json.loads((out / "latest.json").read_text(encoding="utf-8"))
    assert latest["status"] == "ok" and latest["in_match"] is False and "loop_ms" in latest


def test_menu_only_never_starts_a_match(monkeypatch, tmp_path):
    out = run_loop(monkeypatch, tmp_path, [img("menu_full_no_hud.png")] * 40)
    assert not (out / "events.jsonl").exists() or jl(out / "events.jsonl") == []


def test_a_bad_frame_does_not_kill_the_recording(monkeypatch, tmp_path):
    battle = img("towers_all_full.png")
    frames = [battle] * 5 + [RuntimeError("capture failed")] + [battle] * 5
    out = run_loop(monkeypatch, tmp_path, frames)
    assert "capture failed" in (out / "errors.log").read_text(encoding="utf-8")
    events = jl(out / "events.jsonl")
    assert sum(e["type"] == "match_start" for e in events) == 1   # the match carried on across the error
    assert json.loads((out / "latest.json").read_text(encoding="utf-8"))["status"] in ("ok", "error")


def test_a_covered_window_pauses_instead_of_ending_the_match(monkeypatch, tmp_path):
    battle = img("towers_all_full.png")
    frames = [battle] * 10 + [battle] * 80 + [battle] * 5
    covered = set(range(12, 92))                      # covered for 8 s, longer than the grace period
    out = run_loop(monkeypatch, tmp_path, frames, covered)
    kinds = [e["type"] for e in jl(out / "events.jsonl")]
    assert kinds.count("match_start") == 1 and kinds.count("match_end") == 0


def test_replace_retries_when_the_file_is_open(monkeypatch, tmp_path):
    calls = {"n": 0}
    real_replace = os.replace

    def flaky(src, dst):
        calls["n"] += 1
        if calls["n"] <= 3:
            raise PermissionError("in use")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", flaky)
    monkeypatch.setattr(recorder, "time", types.SimpleNamespace(sleep=lambda s: None))
    target = tmp_path / "latest.json"
    recorder._atomic_write(target, '{"a": 1}')
    assert json.loads(target.read_text(encoding="utf-8")) == {"a": 1} and calls["n"] == 4


def test_replace_gives_up_quietly_when_the_file_stays_locked(monkeypatch, tmp_path):
    def locked(src, dst):
        raise PermissionError("in use")

    monkeypatch.setattr(os, "replace", locked)
    monkeypatch.setattr(recorder, "time", types.SimpleNamespace(sleep=lambda s: None))
    recorder._atomic_write(tmp_path / "latest.json", "{}")   # must not raise


def test_enemy_deploys_and_the_opponent_estimate_reach_the_log(monkeypatch, tmp_path):
    quiet, busy = img("towers_all_full.png"), img("units_7_enemies.png")
    frames = [quiet] * 25 + [busy] * 12 + [quiet] * 40      # troops appear after the static-learning window
    out = run_loop(monkeypatch, tmp_path, frames)
    deploys = [e for e in jl(out / "events.jsonl") if e["type"] == "enemy_deploy"]
    assert deploys and all(1 <= d["assumed_cost"] <= 8 and "typed" in d and "types" in d for d in deploys)
    units = jl(out / "units.jsonl")
    assert any(any(u["team"] == "enemy" for u in r["units"]) for r in units)
    assert all("hp" in u for r in units for u in r["units"])


def with_deploy(**kw):
    return {**CFG, "deploy": kw}


def clock_frame():
    c = cv2.imread(str(FIX / "clocks" / "crop_197.png"))
    c = cv2.resize(c, None, fx=1 / 1.39, fy=1 / 1.39, interpolation=cv2.INTER_AREA)
    im = img("towers_all_full.png").copy()
    im[250:250 + c.shape[0], 240:240 + c.shape[1]] = c
    return im


def test_clock_is_logged_and_tagged_but_does_not_move_the_deploy_when_not_fed(monkeypatch, tmp_path):
    quiet, clock, busy = img("towers_all_full.png"), clock_frame(), img("units_7_enemies.png")
    frames = [quiet] * 25 + [clock] * 6 + [busy] * 12 + [quiet] * 40
    out = run_loop(monkeypatch, tmp_path, frames)                      # defaults: detect and log, do not feed
    ev = jl(out / "events.jsonl")
    assert any(e["type"] == "deploy_clock" for e in ev)
    deploys = [e for e in ev if e["type"] == "enemy_deploy"]
    assert deploys and all(d["first_seen"] == "badge" for d in deploys)


def test_fed_clock_makes_the_deploy_clock_first(monkeypatch, tmp_path):
    quiet, clock = img("towers_all_full.png"), clock_frame()
    frames = [quiet] * 25 + [clock] * 8 + [quiet] * 40
    out = run_loop(monkeypatch, tmp_path, frames, cfg=with_deploy(use_clocks=True))
    deploys = [e for e in jl(out / "events.jsonl") if e["type"] == "enemy_deploy"]
    assert len(deploys) == 1 and deploys[0]["first_seen"] == "clock"
    assert 2.0 <= deploys[0]["t"] <= 3.6  # the pasted crop also carries a badge: same deployment, not a second one


def test_clock_detection_can_be_switched_off(monkeypatch, tmp_path):
    quiet, clock = img("towers_all_full.png"), clock_frame()
    out = run_loop(monkeypatch, tmp_path, [quiet] * 25 + [clock] * 8 + [quiet] * 20, cfg=with_deploy(clock_detect=False))
    assert not any(e["type"] == "deploy_clock" for e in jl(out / "events.jsonl"))


def test_dataset_capture_is_off_by_default_and_bounded_when_on(monkeypatch, tmp_path):
    quiet, busy = img("towers_all_full.png"), img("units_7_enemies.png")
    frames = [quiet] * 25 + [busy] * 12 + [quiet] * 40
    out = run_loop(monkeypatch, tmp_path / "a", frames)
    assert not (out / "dataset").exists()
    out = run_loop(monkeypatch, tmp_path / "b", frames, cfg=with_deploy(capture_dataset=True, dataset_max_files=5))
    run_dirs = list((out / "dataset").iterdir())
    assert len(run_dirs) == 1
    pngs = list(run_dirs[0].glob("*.png"))
    assert 1 <= len(pngs) <= 5
    rows = jl(run_dirs[0] / "deployments.jsonl")
    assert rows and all({"t", "x", "y", "first_seen"} <= set(r) for r in rows)
