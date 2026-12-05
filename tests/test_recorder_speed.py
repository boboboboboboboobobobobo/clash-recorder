"""Speed work on the recorder: results must equal the plain implementation, and the latency fields must be there."""
import glob
import json
import os
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from clash_recorder import recorder, vision as v
from clash_recorder.analyze import SlotCache, analyze_window_image, load_config
from clash_recorder.fastident import FastIdentifier
from clash_recorder.identify import Identifier
from clash_recorder.units import detect_units
from clash_recorder.window import Rect

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
CFG = load_config(ROOT / "config.json")
IDENT = Identifier(ROOT / "exemplars", CFG["slot_inner_margin"])
FAST = FastIdentifier(IDENT)


def img(name):
    im = cv2.imread(str(FIX / name))
    assert im is not None
    return im


def slot_crops_of(im):
    ref, size = tuple(CFG["ref_size"]), (im.shape[1], im.shape[0])
    return [v.crop(im, v.scale_box(tuple(b), ref, size)) for b in CFG["slots"]]


BATTLE = ["towers_all_full.png", "elixir4_full_hand.png", "elixir5_full_hand.png", "units_7_enemies.png",
          "sand_arena_battle.png", "king_109hp.png"]


def test_fast_identifier_gives_the_same_answers_as_the_template_loop():
    n = 0
    for name in BATTLE:
        for crop in slot_crops_of(img(name)):
            a, b = IDENT.identify(crop), FAST.identify(crop)
            assert a[0] == b[0] and abs(a[1] - b[1]) < 1e-3
            key = IDENT.examples[3].key
            assert IDENT.identify(crop, key)[0] == FAST.identify(crop, key)[0]
            n += 1
    for f in sorted(glob.glob(str(ROOT / "state" / "ends" / "*last_hud.jpg")))[:4]:
        im = cv2.imread(f)
        if im is None:
            continue
        for crop in slot_crops_of(im):
            assert IDENT.identify(crop)[0] == FAST.identify(crop)[0]
            n += 1
    assert n >= 24


def test_fast_identifier_agrees_on_the_exemplars_themselves():
    for d in sorted(p for p in (ROOT / "exemplars").iterdir() if p.is_dir())[:6]:
        c = cv2.imread(str(sorted(d.glob("*.png"))[0]))
        assert FAST.identify(c)[0] == IDENT.identify(c)[0]


def test_slot_cache_reuses_an_unchanged_slot_and_not_a_changed_one():
    calls = {"n": 0}

    class Counting:
        def identify(self, crop):
            calls["n"] += 1
            return FAST.identify(crop)

    im = img("elixir4_full_hand.png")
    cache = SlotCache(4)
    first = analyze_window_image(im, CFG, Counting(), slot_cache=cache)
    n_first = calls["n"]
    assert n_first == sum(not s.empty for s in first.slots) > 0
    again = analyze_window_image(im.copy(), CFG, Counting(), slot_cache=cache)
    assert calls["n"] == n_first                                      # nothing re-identified
    assert [(s.empty, s.hash, s.name) for s in again.slots] == [(s.empty, s.hash, s.name) for s in first.slots]
    other = img("elixir5_full_hand.png")
    plain = analyze_window_image(other, CFG, FAST)
    swapped = analyze_window_image(other, CFG, Counting(), slot_cache=cache)
    assert [s.name for s in swapped.slots] == [s.name for s in plain.slots]   # a different picture is never answered from the cache


def test_slot_cache_refreshes_and_resets():
    cache = SlotCache(1, refresh_every=3)
    t = np.full((25, 20), 100, np.uint8)
    cache.store(0, t, "Giant")
    assert [cache.lookup(0, t)[0] for _ in range(5)] == [True, True, True, False, False]
    cache.store(0, t, None)
    assert cache.lookup(0, t) == (True, None)                          # an unrecognised card stays unrecognised for the same picture
    assert cache.lookup(0, t + 40) == (False, None)
    cache.reset()
    assert cache.lookup(0, t) == (False, None)


def test_pooled_analysis_equals_the_serial_one():
    pool = ThreadPoolExecutor(4)
    try:
        for name in ["units_7_enemies.png", "towers_all_full.png", "units_4_enemies.png", "sand_swarm_left_lane.png",
                     "menu_full_no_hud.png"]:
            im = img(name)
            a = analyze_window_image(im, CFG, IDENT)
            tm: dict = {}
            b = analyze_window_image(im, CFG, FAST, tm, SlotCache(4), pool, True)
            assert (a.in_battle_hud, a.elixir, a.towers, a.units) == (b.in_battle_hud, b.elixir, b.towers, b.units)
            assert [(s.empty, s.hash, s.name) for s in a.slots] == [(s.empty, s.hash, s.name) for s in b.slots]
            assert detect_units(im, CFG, pool) == detect_units(im, CFG)
            if b.in_battle_hud:
                assert b.clocks is not None and {"hud", "towers", "units", "clocks"} <= set(tm)
            else:
                assert b.clocks is None
    finally:
        pool.shutdown()


def test_timings_are_reported_per_stage():
    tm: dict = {}
    analyze_window_image(img("towers_all_full.png"), CFG, FAST, tm)
    assert all(tm[k] >= 0 for k in ("hud", "towers", "elixir", "hand", "units"))


# ---- atomic write ----

def test_atomic_write_never_reuses_a_temp_name_and_leaves_none_behind(monkeypatch, tmp_path):
    names = set()
    real = os.replace

    def spy(src, dst):
        names.add(Path(src).name)
        return real(src, dst)

    monkeypatch.setattr(os, "replace", spy)
    for i in range(5):
        assert recorder._atomic_write(tmp_path / "latest.json", json.dumps({"i": i}))
    assert len(names) == 5
    assert [p.name for p in tmp_path.iterdir()] == ["latest.json"]
    assert json.loads((tmp_path / "latest.json").read_text())["i"] == 4


def test_a_stale_locked_temp_file_does_not_block_the_write(tmp_path):
    # the old fixed name "latest.json.tmp" raised PermissionError while another process held it open
    held = open(tmp_path / "latest.json.tmp", "w")
    try:
        assert recorder._atomic_write(tmp_path / "latest.json", "{}")
    finally:
        held.close()


def test_a_failed_replace_removes_its_temp_file_and_reports_it(monkeypatch, tmp_path):
    def locked(src, dst):
        raise PermissionError("in use")

    monkeypatch.setattr(os, "replace", locked)
    monkeypatch.setattr(recorder, "time", types.SimpleNamespace(sleep=lambda s: None))
    assert recorder._atomic_write(tmp_path / "latest.json", "{}") is False
    assert list(tmp_path.iterdir()) == []


def test_concurrent_writers_and_a_reader_never_see_a_torn_file(tmp_path):
    target = tmp_path / "latest.json"
    recorder._atomic_write(target, json.dumps({"i": 0, "pad": "x" * 5000}))
    stop = threading.Event()
    bad = []

    def reader():
        while not stop.is_set():
            try:
                json.loads(target.read_text(encoding="utf-8"))
            except FileNotFoundError:
                bad.append("missing")
            except PermissionError:
                pass                                   # a replace in progress; a real reader retries
            except ValueError:
                bad.append("torn")

    th = threading.Thread(target=reader)
    th.start()
    try:
        for i in range(150):
            recorder._atomic_write(target, json.dumps({"i": i, "pad": "x" * 5000}))
    finally:
        stop.set()
        th.join()
    assert bad == []


# ---- threaded loop ----

class _Cap:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _fake_window(monkeypatch, frames, grab_s=0.016):
    n = {"v": 0}

    def grab(rect, sct):
        time.sleep(grab_s)
        n["v"] += 1
        return frames[(n["v"] // 5) % len(frames)].copy()

    w = recorder.win
    monkeypatch.setattr(w, "enable_dpi_awareness", lambda: None)
    monkeypatch.setattr(w, "find_window", lambda *a, **k: 1)
    monkeypatch.setattr(w, "get_rect", lambda h: Rect(0, 0, frames[0].shape[1], frames[0].shape[0]))
    monkeypatch.setattr(w, "is_covered", lambda h, r: False)
    monkeypatch.setattr(w, "new_capturer", lambda: _Cap())
    monkeypatch.setattr(w, "grab", grab)
    monkeypatch.setattr(w, "user32", types.SimpleNamespace(IsWindow=lambda h: True, IsIconic=lambda h: False,
                                                           GetSystemMetrics=lambda i: 1000))
    return n


def test_threaded_loop_keeps_latest_json_fresh_and_reports_latency(monkeypatch, tmp_path):
    frames = [img("towers_all_full.png"), img("units_7_enemies.png"), img("elixir5_full_hand.png")]
    n = _fake_window(monkeypatch, frames)
    out = tmp_path / "state"
    stop = threading.Event()
    th = threading.Thread(target=lambda: recorder.run(CFG, out, ROOT / "exemplars", 30.0, threaded=True, stop_event=stop))
    th.start()
    states, fasts = [], []
    try:
        end = time.time() + 8.0
        while time.time() < end and len(states) < 25:
            for name, bucket in (("latest.json", states), ("fast.json", fasts)):
                try:
                    st = json.loads((out / name).read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if st.get("status") == "ok" and st.get("in_match") and (not bucket or bucket[-1]["capture_wall"] != st["capture_wall"]):
                    bucket.append(st)
            time.sleep(0.003)
    finally:
        stop.set()
        th.join(timeout=10)
    assert not th.is_alive()
    assert len(states) >= 10, f"only {len(states)} distinct states in 8 s"
    for st in states:
        assert st["capture_wall"] <= st["wall"] + 1e-6 and 0 <= st["latency_ms"] < 2000
        assert {"capture", "hud", "towers", "hand", "units", "track", "write"} <= set(st["timing_ms"])
        assert st["frame_age_ms"] >= 0 and st["fps"] > 0
    assert [s["capture_wall"] for s in states] == sorted(s["capture_wall"] for s in states)
    assert fasts and {"elixir", "hand", "towers", "enemy_units", "opponent", "capture_wall", "latency_ms"} <= set(fasts[-1])
    assert "deck" not in fasts[-1]["opponent"]
    assert not (out / "errors.log").exists()
    assert not [p for p in out.iterdir() if ".tmp" in p.name]
    assert n["v"] > len(states)              # frames were grabbed while earlier ones were being analysed


def test_capture_thread_hands_over_only_the_newest_frame(monkeypatch):
    class G:
        def capture(self, sct):
            time.sleep(0.002)
            return recorder.Cap("ok", np.zeros((2, 2, 3), np.uint8), None, time.time(), time.perf_counter(), 0.0, 0.0)

    monkeypatch.setattr(recorder.win, "new_capturer", lambda: _Cap())
    th = recorder._CaptureThread(G(), idle_period=0.05, min_period=0.002)
    th.start()
    try:
        cap, seq = th.wait_newer(0, 2.0)
        time.sleep(0.15)                          # a slow consumer
        cap2, seq2 = th.wait_newer(seq, 2.0)
        assert seq2 > seq + 5                     # many frames were grabbed meanwhile ...
        assert cap2 is th.cap                     # ... and only the newest one is kept
    finally:
        th.stop_flag = True
        th.join(timeout=2)


def test_capture_errors_reach_the_loop_instead_of_killing_the_thread(monkeypatch):
    class G:
        def capture(self, sct):
            raise RuntimeError("grab failed")

    monkeypatch.setattr(recorder.win, "new_capturer", lambda: _Cap())
    th = recorder._CaptureThread(G(), idle_period=0.01, min_period=0.01)
    th.start()
    try:
        cap, _ = th.wait_newer(0, 2.0)
        assert isinstance(cap.error, RuntimeError)
        _, seq2 = th.wait_newer(1, 2.0)
        assert seq2 >= 2 and th.is_alive()        # still grabbing
    finally:
        th.stop_flag = True
        th.join(timeout=2)


def test_fast_state_is_a_compact_subset():
    state = {"status": "ok", "in_match": True, "match": 1, "t": 5.0, "elixir": 4.0, "hand": [], "towers": {}, "enemy_units": [],
             "friendly_units": [], "window": {}, "wall": 1.0, "capture_wall": 1.0, "latency_ms": 30.0, "loop_ms": 20,
             "timing_ms": {"hud": 1}, "timing_avg_ms": {}, "opponent": {"elixir_est": 5.0, "deck": {"x": 1}, "cycle": {"verdict": None}}}
    fast = recorder._fast_state(state)
    assert "timing_ms" not in fast and "deck" not in fast["opponent"] and fast["opponent"]["cycle"] == {"verdict": None}
    assert fast["elixir"] == 4.0
