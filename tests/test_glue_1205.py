"""Glue fixes of 2026-12-05 (play.py, autopilot.py, dashboard.py): see notes in each docstring."""
import json
import sys
import time
from pathlib import Path

import cv2
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import autopilot as ap  # noqa: E402
import dashboard  # noqa: E402
import play  # noqa: E402
from clash_recorder import screens  # noqa: E402

CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
ENDS = ROOT / "state" / "ends"
RECT = (100, 50, 100 + 524, 50 + 868)
WIN = {"left": 555, "top": 0, "width": 730, "height": 1200, "screen_w": 1920, "screen_h": 1200}
# result pages saved by the recorder, with the result the archive gave them (crown banner / towers)
PAGES = {"20261204-213230_m42_after_grace.jpg": "win", "20261205-164853_m1_after_grace.jpg": "win",
         "20261204-162636_m5_after_grace.jpg": "loss", "20261204-213230_m117_after_grace.jpg": "loss"}


def page(name):
    p = ENDS / name
    if not p.exists():
        pytest.skip(f"{name} is not on this machine")
    return cv2.imread(str(p))


# ---------------------------------------------------------------- play.py

class PlayBackend:
    def __init__(self):
        self.drags, self.released = [], 0

    def key_down(self, vk):
        return False

    def foreground_root(self):
        return 1

    def drag(self, a, b):
        self.drags.append((a, b))

    def bring_to_front(self, hwnd):
        pass

    def release(self, force=False):
        self.released += 1


def executor(dry=False):
    log = []
    return play.Executor(KB, PlayBackend(), "training", dry, log.append, lambda: 1), log


def test_play_limit_never_stops_mid_match_and_zero_means_no_limit():
    assert not play.limit_reached(10_000, 0, in_match=False)
    assert not play.limit_reached(400, 400, in_match=True)          # the 400th play of a running match: keep playing
    assert play.limit_reached(400, 400, in_match=False)
    assert not play.limit_reached(399, 400, in_match=False)


def test_panel_starts_the_executor_without_a_play_limit():
    cmd = dashboard.Supervisor()._cmd("executor")
    assert cmd[cmd.index("--max-plays") + 1] == "0"


def test_wait_next_tick_returns_as_soon_as_a_new_frame_is_published(tmp_path):
    latest = tmp_path / "latest.json"
    latest.write_text("{}", encoding="utf-8")
    stamp = play.state_stamp(latest)
    clock = {"t": 0.0, "sleeps": 0}

    def sleep(s):
        clock["t"] += s
        clock["sleeps"] += 1
        if clock["sleeps"] == 2:                                     # the recorder publishes fast.json after 2 polls
            (tmp_path / "fast.json").write_text('{"wall": 1}', encoding="utf-8")

    play.wait_next_tick(latest, stamp, 0.02, fast=True, poll_s=0.004, clock=lambda: clock["t"], sleep=sleep)
    assert clock["sleeps"] == 2 and clock["t"] == pytest.approx(0.008)
    assert play.state_stamp(latest) != stamp


def test_wait_next_tick_keeps_the_period_without_a_new_frame_and_outside_a_match(tmp_path):
    latest = tmp_path / "latest.json"
    latest.write_text("{}", encoding="utf-8")
    stamp = play.state_stamp(latest)
    clock = {"t": 0.0}
    slept = []

    def sleep(s):
        clock["t"] += s
        slept.append(s)

    play.wait_next_tick(latest, stamp, 0.02, fast=True, poll_s=0.004, clock=lambda: clock["t"], sleep=sleep)
    assert sum(slept) == pytest.approx(0.02) and len(slept) >= 5
    slept.clear()
    play.wait_next_tick(latest, stamp, 0.02, fast=False, clock=lambda: clock["t"], sleep=sleep)
    assert slept == [0.02]                                           # between matches: one plain sleep, no polling


def test_advisor_rule_errors_reach_the_log_once_per_match():
    ex, log = executor()
    ex.in_match_seen, ex.match_key = True, 7
    ex.memory = {"r21_error": "KeyError('x')", "answers": [], "draft_error": "ValueError('y')"}
    ex._log_advisor_errors()
    ex._log_advisor_errors()                                         # the advisor writes the same key every tick
    errs = [r for r in log if r["event"] == "advisor_error"]
    assert sorted(r["key"] for r in errs) == ["draft_error", "r21_error"] and errs[0]["match"] == 7
    ex.memory["r21_error"] = "KeyError('z')"                         # a different error under the same key is new
    ex._log_advisor_errors()
    assert len([r for r in log if r["event"] == "advisor_error"]) == 3
    ex._end_match(50.0)
    summary = [r for r in log if r["event"] == "match_summary"][-1]
    assert summary["advisor_errors"] == 3
    ex.memory = {"r21_error": "KeyError('x')"}                       # next match: reported again
    ex._log_advisor_errors()
    assert len([r for r in log if r["event"] == "advisor_error"]) == 4


def test_advisor_error_memory_is_logged_by_a_real_tick(monkeypatch):
    ex, log = executor(dry=True)

    def decide(executor_, state):
        executor_.memory["r99_error"] = "RuntimeError('boom')"
        return {"plan": [], "why": "hold"}

    monkeypatch.setattr(play.engine_hook, "decide", decide)
    monkeypatch.setattr(play.engine_hook, "after_tick", lambda e: None)
    st = {"status": "ok", "in_match": True, "elixir": 5.0, "wall": 100.0, "window": WIN, "match": 3,
          "hand": [{"slot": i, "state": "card", "card": n} for i, n in enumerate(["Knight", "Archers", "Bomber", "Arrows"])],
          "towers": {}, "enemy_units": []}
    for k in range(3):
        ex.tick(dict(st, wall=100.0 + k * 0.03), now=10.0 + k * 0.03, wall=100.05 + k * 0.03)
    errs = [r for r in log if r["event"] == "advisor_error"]
    assert len(errs) == 1 and errs[0]["key"] == "r99_error" and "boom" in errs[0]["error"]


def test_a_raising_advisor_is_logged_once_not_every_tick(monkeypatch):
    ex, log = executor(dry=True)

    def decide(executor_, state):
        raise ZeroDivisionError("bad state")

    monkeypatch.setattr(play.engine_hook, "decide", decide)
    monkeypatch.setattr(play.engine_hook, "after_tick", lambda e: None)
    st = {"status": "ok", "in_match": True, "elixir": 5.0, "wall": 100.0, "window": WIN, "match": 3, "hand": [], "towers": {},
          "enemy_units": []}
    outs = [ex.tick(dict(st, wall=100.0 + k * 0.03), now=10.0 + k * 0.03, wall=100.05 + k * 0.03) for k in range(5)]
    assert all(o["result"] == "hold" for o in outs)
    assert len([r for r in log if r["event"] == "advise_error"]) == 1


def test_no_sleep_after_the_last_drag_of_a_batch(monkeypatch):
    ex, log = executor()
    slept = []
    monkeypatch.setattr(play.time, "sleep", slept.append)
    monkeypatch.setattr(play.engine_hook, "after_tick", lambda e: None)

    def plan_of(n):
        return {"why": "test", "plan": [{"action": "play", "slot": s, "card": c, "cost": 1, "lane": "left",
                                         "from_frame": [600 + 100 * s, 1100], "to_frame": [800, 700], "to_ref": [200, 500], "why": "t"}
                                        for s, c in list(enumerate(["Knight", "Archers", "Bomber"]))[:n]]}

    st = {"status": "ok", "in_match": True, "elixir": 9.0, "wall": 100.0, "window": WIN, "match": 3,
          "hand": [{"slot": i, "state": "card", "card": n} for i, n in enumerate(["Knight", "Archers", "Bomber", "Arrows"])],
          "towers": {}, "enemy_units": []}
    monkeypatch.setattr(play.engine_hook, "decide", lambda e, s: plan_of(1))
    assert ex.tick(dict(st), now=10.0, wall=100.05)["result"] == "played"
    assert slept == [] and len(ex.backend.drags) == 1                # one play: nothing to wait for
    ex2, _ = executor()
    monkeypatch.setattr(play.engine_hook, "decide", lambda e, s: plan_of(3))
    assert ex2.tick(dict(st), now=10.0, wall=100.05)["result"] == "played"
    assert len(ex2.backend.drags) == 3 and slept == [play.GAP_BETWEEN_PLAYS_S] * 2


# ---------------------------------------------------------------- autopilot.py

class Backend:
    def __init__(self):
        self.fg, self.clicks = 7, []

    def key_down(self, vk):
        return False

    def foreground_root(self):
        return self.fg

    def bring_to_front(self, h):
        self.fg = h

    def click(self, p):
        self.clicks.append(p)


def pilot(img, **kw):
    be, logs = Backend(), []
    frame = {"img": img}
    grab = kw.pop("grab", None) or (lambda: (frame["img"], RECT))
    p = ap.Autopilot(CFG, be, grab, kw.pop("game_root", lambda: 7), kw.pop("covered", lambda: False), logs.append, **kw)
    return p, be, logs, frame


@pytest.mark.parametrize("name,expected", sorted(PAGES.items()))
def test_winner_word_gives_the_result_of_saved_result_pages(name, expected):
    img = page(name)
    assert screens.classify(img, CFG).name in ap.RESULT_PAGES
    assert ap.winner_label(img) == expected


def test_winner_word_needs_the_shape_of_the_word():
    for f in ("home_menu_full.png", "battle_hud.png", "vs_page.png", "result_page.png", "transition_after_battle.png",
              "matchmaking.png"):
        img = cv2.imread(str(ROOT / "data" / "screens" / f))
        assert img is not None and ap.winner_label(img) is None, f
    assert ap.winner_label(None) is None
    # the banner the recorder's last end frame usually shows (crowns not on it yet): no result
    assert ap.winner_label(page("20261205-141945_m7_after_grace.jpg")) is None
    # a result page whose word is still fading in (grey): not read yet
    assert ap.winner_label(page("20261204-213230_m155_after_grace.jpg")) is None
    # a solid gold patch where the word would be (a unit, a pile of confetti) is not the word
    img = page("20261204-213230_m42_after_grace.jpg").copy()
    h, w = img.shape[:2]
    for x0, y0, x1, y1 in ap.WINNER_BOXES.values():
        img[int(y0 * h / 868):int(y1 * h / 868), int(x0 * w / 524):int(x1 * w / 524)] = 90
    x0, y0, x1, y1 = ap.WINNER_BOXES["loss"]
    img[int((y0 + 5) * h / 868):int((y1 - 5) * h / 868), int((x0 + 40) * w / 524):int((x1 - 40) * w / 524)] = (40, 200, 255)
    assert ap.winner_label(img) is None


def test_crowns_that_contradict_the_word_leave_the_result_unread(monkeypatch):
    import clash_recorder.result as result
    img = page("20261204-213230_m42_after_grace.jpg")
    assert ap.result_from_page(img, CFG) == "win"
    monkeypatch.setattr(result, "end_screen", lambda im, cfg: {"you": 0, "enemy": 2})
    assert ap.result_from_page(img, CFG) is None
    monkeypatch.setattr(result, "end_screen", lambda im, cfg: {"you": 0, "enemy": 0})      # a hidden crown: no opinion
    assert ap.result_from_page(img, CFG) == "win"


def _events(tmp_path, wall, hint=None, match=12):
    rec = {"run": "20261205-185706", "type": "match_end", "match": match, "duration_s": 89.8, "wall": wall,
           "you_crowns": None, "result_hint": hint, "end_frames": []}
    with open(tmp_path / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"run": rec["run"], "type": "card_played", "match": match, "wall": wall - 20}) + "\n")
        f.write(json.dumps(rec) + "\n")
    return rec


def _lines(tmp_path):
    return [json.loads(x) for x in (tmp_path / "events.jsonl").read_text(encoding="utf-8").splitlines()]


def test_result_page_is_read_then_tapped_and_the_result_reaches_the_match(tmp_path):
    img = page("20261204-162636_m5_after_grace.jpg")                 # a loss with Play Again + OK
    clock = {"w": 5000.0}
    archived = []
    p, be, logs, _ = pilot(img, farm=True, state_dir=tmp_path, wall=lambda: clock["w"],
                           archiver=lambda run, m: archived.append((run, m)) or {"pile": "loss"})
    p.tick(100.0)
    assert p.tick(100.6)["result"] == "skip" and be.clicks == []     # first reading of the word: held for a second one
    out = p.tick(101.2)                                              # same reading again: recorded, then tapped in the same tick
    assert out["result"] == "tapped" and len(be.clicks) == 1
    assert [r["result"] for r in logs if r["event"] == "result_read"] == ["loss"]
    assert p.result_pending is not None
    p.tick(102.0)                                                    # the recorder has not written its match_end yet
    assert p.result_pending is not None and not archived
    _events(tmp_path, wall=5001.0)
    clock["w"] = 5003.0
    p.tick(104.0)                                                    # match_end is 2 s old: the recorder's own archive may still run
    assert p.result_pending is not None and len(_lines(tmp_path)) == 2
    clock["w"] = 5008.0
    p.tick(109.0)
    rows = _lines(tmp_path)
    assert len(rows) == 3 and rows[-1]["type"] == "match_end" and rows[-1]["result_hint"] == "loss"
    assert rows[-1]["run"] == "20261205-185706" and rows[-1]["match"] == 12 and rows[-1]["duration_s"] == 89.8
    assert rows[-1]["hint_source"] == "autopilot_winner_label"
    assert archived == [("20261205-185706", 12)]
    done = [r for r in logs if r["event"] == "result_recorded"]
    assert len(done) == 1 and done[0]["pile"] == "loss" and p.result_pending is None
    for k in range(5):                                               # still the same page: nothing is written twice
        clock["w"] += 1.5
        p.tick(110.5 + 1.5 * k)
    assert len(_lines(tmp_path)) == 3 and len(archived) == 1


def test_the_archive_really_files_the_match_under_the_read_result(tmp_path):
    """End to end with clash_recorder.archive on a temporary state folder: an unread match becomes a loss."""
    from clash_recorder.archive import archive_after_match
    run = "20261205-185706"
    with open(tmp_path / "events.jsonl", "w", encoding="utf-8") as f:
        f.write(json.dumps({"run": run, "type": "match_start", "match": 12, "wall": 4900.0}) + "\n")
    _events(tmp_path, wall=5001.0)
    with open(tmp_path / "timeline.jsonl", "w", encoding="utf-8") as f:
        for t in range(0, 90, 10):
            f.write(json.dumps({"run": run, "match": 12, "t": float(t), "elixir": 5.0, "wall": 4900.0 + t,
                                "towers": {"enemy_left": 1.0, "enemy_right": 1.0, "your_left": 1.0, "your_right": 1.0}}) + "\n")
    for n in ("units.jsonl", "exec_log.jsonl"):
        (tmp_path / n).write_text("", encoding="utf-8")
    assert archive_after_match(tmp_path, run, 12, CFG)["pile"] == "unknown"
    clock = {"w": 5008.0}
    p, be, logs, _ = pilot(page("20261204-162636_m5_after_grace.jpg"), farm=True, state_dir=tmp_path, wall=lambda: clock["w"],
                           archiver=lambda r, m: archive_after_match(tmp_path, r, m, CFG))
    for k in range(5):
        p.tick(100.0 + 0.6 * k)
        clock["w"] += 0.6
    rec = [r for r in logs if r["event"] == "result_recorded"]
    assert rec and rec[0]["pile"] == "loss" and "error" not in rec[0]
    idx = [json.loads(x) for x in (tmp_path / "matches" / "index.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(r["name"], r["pile"], r["source"]) for r in idx] == [(run + "_m12", "loss", "match_end.result_hint")]
    assert not (tmp_path / "matches" / "unknown" / (run + "_m12")).exists()


def test_result_is_not_given_to_an_older_match_and_is_dropped_after_a_while(tmp_path):
    clock = {"w": 5000.0}
    archived = []
    _events(tmp_path, wall=5000.0 - 200.0, match=11)                 # the PREVIOUS match ended 200 s ago
    p, be, logs, frame = pilot(page("20261204-213230_m42_after_grace.jpg"), farm=True, state_dir=tmp_path, wall=lambda: clock["w"],
                               archiver=lambda run, m: archived.append((run, m)))
    for k in range(40):
        if k == 3:                                                   # Play Again worked: the next battle is on
            frame["img"] = cv2.imread(str(ROOT / "data" / "screens" / "battle_hud.png"))
        p.tick(100.0 + 3.0 * k)
        clock["w"] += 3.0
    assert not p.stopped
    assert not archived and len(_lines(tmp_path)) == 2
    assert [r["result"] for r in logs if r["event"] == "result_unmatched"] == ["win"] and p.result_pending is None


def test_recorders_own_result_hint_is_kept(tmp_path):
    clock = {"w": 5010.0}
    _events(tmp_path, wall=5001.0, hint="three_crown_win")
    archived = []
    p, be, logs, _ = pilot(page("20261204-213230_m42_after_grace.jpg"), farm=True, state_dir=tmp_path, wall=lambda: clock["w"],
                           archiver=lambda run, m: archived.append((run, m)))
    for k in range(5):
        p.tick(100.0 + 0.6 * k)
        clock["w"] += 0.6
    assert len(_lines(tmp_path)) == 2 and not archived
    assert [r.get("kept_hint") for r in logs if r["event"] == "result_recorded"] == ["three_crown_win"]


def test_dry_run_reads_the_result_but_writes_nothing(tmp_path):
    clock = {"w": 5010.0}
    _events(tmp_path, wall=5001.0)
    archived = []
    p, be, logs, _ = pilot(page("20261204-213230_m42_after_grace.jpg"), farm=True, dry_run=True, state_dir=tmp_path,
                           wall=lambda: clock["w"], archiver=lambda run, m: archived.append((run, m)))
    for k in range(5):
        p.tick(100.0 + 0.6 * k)
        clock["w"] += 0.6
    assert be.clicks == [] and not archived and len(_lines(tmp_path)) == 2
    assert [r["result"] for r in logs if r["event"] == "result_recorded"] == ["win"]


def test_result_page_without_the_word_is_held_briefly_then_tapped(tmp_path):
    img = page("20261204-213230_m42_after_grace.jpg").copy()
    h, w = img.shape[:2]
    for x0, y0, x1, y1 in ap.WINNER_BOXES.values():                  # paint the word's places grey: a page that has not shown it yet
        img[int(y0 * h / 868):int(y1 * h / 868), int(x0 * w / 524):int(x1 * w / 524)] = 90
    assert screens.classify(img, CFG).name == "result_play_again" and ap.winner_label(img) is None
    p, be, logs, _ = pilot(img, farm=True, state_dir=tmp_path)
    outs = [p.tick(100.0 + 0.6 * k) for k in range(8)]
    assert outs[1]["result"] == "skip" and "reading the result" in outs[1]["why"]
    assert be.clicks and [o["result"] for o in outs].index("tapped") * 0.6 <= ap.RESULT_WAIT_S + 1.2
    assert [r["event"] for r in logs if r["event"].startswith("result_")] == ["result_unread"]
    # without a state folder (tests, --no-record-results) nothing is held
    p2, be2, _, _ = pilot(img, farm=True)
    p2.tick(100.0)
    assert p2.tick(100.6)["result"] == "tapped"


def test_farm_keeps_waiting_while_the_window_is_covered_or_gone():
    img = cv2.imread(str(ROOT / "data" / "screens" / "home_menu_full.png"))
    state = {"covered": True, "root": 7}
    p, be, logs, _ = pilot(img, farm=True, covered=lambda: state["covered"], game_root=lambda: state["root"])
    outs = [p.tick(100.0 + 0.6 * k) for k in range(200)]             # two minutes covered
    assert not p.stopped and be.clicks == [] and all(o["result"] == "skip" for o in outs)
    assert [r["event"] for r in logs] == ["blocked"]                 # one line, not one per tick
    state["covered"], state["root"] = False, None
    for k in range(200):
        p.tick(300.0 + 0.6 * k)
    assert not p.stopped and be.clicks == [] and [r["event"] for r in logs] == ["blocked", "blocked"]
    state["root"] = 7                                                # the window is back: the farm goes on with its counters intact
    outs = [p.tick(500.0 + 0.6 * k) for k in range(3)]
    assert len(be.clicks) == 1 and outs[-1]["result"] in ("tapped", "skip")


def test_without_farm_a_covered_window_still_stops_the_run():
    img = cv2.imread(str(ROOT / "data" / "screens" / "home_menu_full.png"))
    p, be, logs, _ = pilot(img, covered=lambda: True)
    for k in range(60):
        p.tick(100.0 + 0.6 * k)
    assert p.stopped and "covered" in p.stop_reason and be.clicks == []


def test_a_failing_screen_capture_does_not_raise():
    def grab():
        raise RuntimeError("Windows graphics function failed: BitBlt")

    p, be, logs, _ = pilot(None, farm=True, grab=grab)
    outs = [p.tick(100.0 + 0.6 * k) for k in range(50)]
    assert all(o["result"] == "skip" and "capture" in o["why"] for o in outs) and not p.stopped
    assert len([r for r in logs if r["event"] == "grab_error"]) == 1 and be.clicks == []


def test_gem_refusal_and_single_click_site_are_intact():
    """Safety: every click still goes through _tap, which refuses a target box holding a gem icon."""
    src = (ROOT / "autopilot.py").read_text(encoding="utf-8")
    assert src.count("self.backend.click(") == 1
    tap = src[src.index("def _tap("):src.index("def grab_rect(")]
    assert tap.index("screens.has_gem(") < tap.index("self.backend.click(")
    img = cv2.imread(str(ROOT / "data" / "screens" / "home_menu_full.png"))
    ref = screens._ref(img).copy()
    res = screens.classify(ref, CFG)
    tx, ty = (int(v) for v in res.tap)
    ref[ty - 8:ty + 8, tx - 8:tx + 8] = (60, 220, 60)                # a green gem-coloured patch on the Battle button
    p, be, logs, _ = pilot(ref)
    for k in range(6):
        p.tick(100.0 + 0.6 * k)
    assert be.clicks == [] and any(r.get("event") == "refused" for r in logs)


def test_held_home_starts_no_match(tmp_path, monkeypatch):
    (tmp_path / "state").mkdir()
    monkeypatch.setattr(ap, "ROOT", tmp_path)
    (tmp_path / "state" / "hold_home").touch()
    img = cv2.imread(str(ROOT / "data" / "screens" / "home_menu_full.png"))
    p, be, _, _ = pilot(img, farm=True)
    for k in range(6):
        p.tick(100.0 + 0.6 * k)
    assert be.clicks == [] and (tmp_path / "state" / "home_ready").exists()
    (tmp_path / "state" / "hold_home").unlink()
    p.tick(110.0)
    assert len(be.clicks) == 1


# ---------------------------------------------------------------- dashboard.py

def test_a_tool_waits_for_the_match_when_the_farm_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard, "STATE", tmp_path)
    sup, ran = dashboard.Supervisor(), []
    monkeypatch.setattr(sup, "_run_job", lambda n, go: ran.append((n, go)) or "ran")
    sup.farm = True
    assert "queued" in sup.job("scan_deck", True) and (tmp_path / "hold_home").exists()
    sup._pump_queue()
    assert ran == []                                                 # not on the home page yet
    (tmp_path / "home_ready").touch()
    (tmp_path / "latest.json").write_text(json.dumps({"in_match": True, "wall": time.time()}), encoding="utf-8")
    sup._pump_queue()
    assert ran == []
    (tmp_path / "latest.json").write_text(json.dumps({"in_match": False, "wall": time.time()}), encoding="utf-8")
    sup._pump_queue()
    assert ran == [("scan_deck", True)] and sup.queued is None and not (tmp_path / "hold_home").exists()
    sup.farm = False
    assert sup.job("scan_deck", True) == "ran"                       # no farm: at once


@pytest.fixture
def clean_caches(monkeypatch):
    monkeypatch.setattr(dashboard, "_SCORE", {"t": 0.0, "data": None, "key": None, "busy": False})
    monkeypatch.setattr(dashboard, "_LEARN", {"key": None, "t": 0.0, "data": None})


def test_learning_report_is_recomputed_only_when_the_index_changes(monkeypatch, clean_caches):
    calls = []
    key = {"v": 1.0}
    monkeypatch.setattr(dashboard, "_learning_report", lambda: calls.append(1) or {"n": len(calls)})
    monkeypatch.setattr(dashboard, "_index_mtime", lambda: key["v"])
    assert [dashboard.learning_report()["n"] for _ in range(5)] == [1] * 5
    key["v"] = 2.0                                                   # a match was archived
    assert dashboard.learning_report()["n"] == 2 and len(calls) == 2


def test_scorecard_is_never_computed_in_the_request_thread(monkeypatch, clean_caches):
    import threading
    started, release = threading.Event(), threading.Event()
    calls = []

    def slow():
        calls.append(threading.current_thread().name)
        started.set()
        release.wait(5)
        return {"matches": [1], "trend": {}}

    monkeypatch.setattr(dashboard, "_index_mtime", lambda: 1.0)
    t0 = time.time()
    assert dashboard.scorecard_cached(compute=slow) is None          # returns at once with what it has
    assert time.time() - t0 < 1.0 and started.wait(5)
    assert dashboard.scorecard_cached(compute=slow) is None and len(calls) == 1      # busy: no second run
    release.set()
    for _ in range(100):
        if dashboard._SCORE["data"] is not None:
            break
        time.sleep(0.02)
    assert dashboard.scorecard_cached(compute=slow) == {"matches": [1], "trend": {}}
    assert calls and calls[0] != threading.current_thread().name


def test_scorecard_waits_for_a_new_match_and_the_minimum_gap(monkeypatch, clean_caches):
    calls = []
    key = {"v": 1.0}
    monkeypatch.setattr(dashboard, "_index_mtime", lambda: key["v"])
    monkeypatch.setattr(dashboard.SUP, "_in_match", lambda: False)

    def compute():
        calls.append(1)
        return {"n": len(calls)}

    assert dashboard.scorecard_cached(compute, background=False) == {"n": 1}
    assert dashboard.scorecard_cached(compute, background=False) == {"n": 1}         # same index: nothing to do
    key["v"] = 2.0
    assert dashboard.scorecard_cached(compute, background=False) == {"n": 1}         # new match, but the last run was seconds ago
    dashboard._SCORE["t"] = time.time() - dashboard.SCORE_MIN_GAP_S - 1
    monkeypatch.setattr(dashboard.SUP, "_in_match", lambda: True)
    assert dashboard.scorecard_cached(compute, background=False) == {"n": 1}         # never while a match is being played
    monkeypatch.setattr(dashboard.SUP, "_in_match", lambda: False)
    assert dashboard.scorecard_cached(compute, background=False) == {"n": 2}


def test_start_does_not_keep_the_log_file_open(monkeypatch, tmp_path):
    opened = []
    real_open = open

    class P:
        def poll(self):
            return None

    def spy(path, mode="r", *a, **k):
        f = real_open(path, mode, *a, **k)
        if str(path).endswith("_stdout.log"):
            opened.append(f)
        return f

    monkeypatch.setattr(dashboard, "STATE", tmp_path)
    monkeypatch.setattr(dashboard.subprocess, "Popen", lambda *a, **k: P())
    monkeypatch.setattr("builtins.open", spy)
    sup = dashboard.Supervisor()
    assert sup.start("overlay") == "overlay started"
    assert opened and all(f.closed for f in opened)
