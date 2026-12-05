"""Pure parts of overlay.py: coordinate mapping, state parsing, staleness, the draw list. No window is created."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import menu  # noqa: E402
import overlay as ov  # noqa: E402
from clash_recorder.layout import Layout  # noqa: E402

LETTERBOX = {"name": "690x1135@0.563", "confidence": 1.0, "native": False, "frame": [690, 1135],
             "viewport": [40.0, 46.0, 650.0, 1130.0], "arena": [1.02, -3.0], "strip_dy": 12.0, "arena_seen": True}


def test_mapping_without_layout_is_menu_ref_to_screen():
    rect = (555, 0, 1285, 1200)
    m = ov.make_mapper(None, 730, 1200)
    for x, y in ((0, 0), (524, 868), (262, 434), (172, 552), (507, 828)):
        fx, fy = m(x, y)
        assert (round(rect[0] + fx), round(rect[1] + fy)) == menu.ref_to_screen(rect, x, y)


@pytest.mark.parametrize("d", [LETTERBOX, dict(LETTERBOX, arena=[1.0, 0.0], strip_dy=0.0),
                               {"frame": [730, 1200], "viewport": [84.0, 46.0, 730.0, 1195.0], "native": True}])
def test_mapping_with_layout_matches_the_recorders_layout(d):
    lay = Layout.from_dict(d)
    w, h = d["frame"]
    m = ov.make_mapper(d, w, h)
    for x, y in ((60, 40), (291, 395), (172, 552), (409, 150), (300, 700), (206, 778), (346, 848)):   # arena and hand strip
        assert m(x, y) == pytest.approx(lay.ref_to_frame(x, y), abs=1e-6)


def test_mapping_scales_when_the_window_was_resized_after_the_layout_was_measured():
    m0, m1 = ov.make_mapper(LETTERBOX, 690, 1135), ov.make_mapper(LETTERBOX, 345, 2270)
    x, y = m0(300, 400)
    assert m1(300, 400) == pytest.approx((x / 2, y * 2))


@pytest.mark.parametrize("bad", [{}, {"frame": [0, 0], "viewport": [0, 0, 1, 1]}, {"frame": [10, 10]},
                                 {"frame": [10, 10], "viewport": [5, 5, 5, 9]}, "x"])
def test_broken_layout_falls_back_to_linear(bad):
    assert ov.make_mapper(bad, 524, 868)(100, 200) == (100, 200)


def test_parse_state_handles_partial_and_wrong_files():
    full = json.dumps({"status": "ok", "wall": 5.0})
    assert ov.parse_state(full) == {"status": "ok", "wall": 5.0}
    assert ov.parse_state(full.encode()) == {"status": "ok", "wall": 5.0}
    for bad in ("", "   ", full[:-3], "[1, 2]", "null", b"\xff\xfe{", None):
        assert ov.parse_state(bad) is None


def test_read_state_file_missing_and_truncated(tmp_path):
    assert ov.read_state_file(tmp_path / "nope.json") is None
    p = tmp_path / "latest.json"
    p.write_text('{"status": "ok", "hand": [')
    assert ov.read_state_file(p) is None
    p.write_text('{"status": "ok"}')
    assert ov.read_state_file(p) == {"status": "ok"}


def test_health_fresh_stale_blind():
    now = 1000.0
    assert ov.health({"status": "ok", "wall": now - 0.4}, now) == ("ok", "")
    assert ov.health({"status": "ok", "wall": now - 1.4}, now)[0] == "ok"
    assert ov.health({"status": "ok", "wall": now - 1.6}, now) == ("stale", "1.5 s")
    assert ov.health(None, now, None) == ("stale", "no state file")
    assert ov.health(None, now, now - 30)[0] == "stale"
    assert ov.health({"status": "ok"}, now, now - 0.2)[0] == "ok"            # no wall: the file time counts
    assert ov.health({"status": "ok"}, now, now - 9)[0] == "stale"
    kind, detail = ov.health({"status": "occluded", "wall": now, "cover": {"by": ["Claude"]}}, now)
    assert kind == "blind" and "occluded" in detail and "Claude" in detail
    assert ov.health({"status": "window_not_found", "wall": now}, now) == ("blind", "window_not_found")
    assert ov.health({"status": "error", "wall": now - 5}, now)[0] == "stale"   # stale wins: nothing is being written


def test_fmt_age_changes_slowly():
    assert [ov.fmt_age(a) for a in (1.6, 1.9, 2.0, 12.7, 200, 3 * 3600)] == ["1.5 s", "1.5 s", "2.0 s", "12 s", "3 min", "3 h"]


def _kinds(items):
    return [i for i in items if i[0] == "rect"], [i for i in items if i[0] == "text"]


def test_items_boxes_names_colours_and_hud():
    now = 500.0
    st = ov.demo_state(now, phase=0.0)
    rects, texts = _kinds(ov.build_items(st, 524, 868, now))
    assert len(rects) == 4
    assert [r[5] for r in rects] == [ov.RED, ov.RED, ov.BLUE, ov.BLUE]
    assert [r[7] for r in rects] == [False, False, False, True]              # the stale unit is dashed
    u = st["enemy_units"][0]                                                  # box = the unit crop around the badge centre
    assert rects[0][1:5] == (round(u["x"] - 24), round(u["y"] - 4), round(u["x"] + 24), round(u["y"] + 40))
    strings = [t[3] for t in texts]
    for want in ("?", "Giant 63%", "Musketeer", "? 40%", "2534", "932", "dead", "4008", "100%", "Knight", "Arrows", "-", "5.0"):
        assert want in strings, want
    assert strings[0].startswith("REC ok") and "units 2E 2F (2 ?)" in strings[0]
    by = {t[3]: t for t in texts}
    assert by["Giant 63%"][4] == ov.RED and by["Musketeer"][4] == ov.BLUE and by["?"][4] == ov.YELLOW
    slot0 = ov.DEFAULT_SLOTS[0]
    assert slot0[0] < by["Knight"][1] < slot0[2] and by["Knight"][2] == slot0[1] + 2


def test_items_are_identical_for_identical_input_so_nothing_is_redrawn():
    st = ov.demo_state(500.0, phase=1.0)
    assert ov.build_items(st, 690, 1135, 500.0) == ov.build_items(json.loads(json.dumps(st)), 690, 1135, 500.3)


def test_items_stale_or_blind_show_no_boxes_only_the_marker():
    now = 500.0
    st = ov.demo_state(now - 4.0, phase=0.0)
    rects, texts = _kinds(ov.build_items(st, 524, 868, now))
    assert len(rects) == 1 and rects[0][5] == ov.RED                          # the red frame around the window
    assert all(t[3].startswith(("NO DATA", "recorder not")) for t in texts)
    st = dict(ov.demo_state(now, phase=0.0), status="occluded")
    rects, texts = _kinds(ov.build_items(st, 524, 868, now))
    assert len(rects) == 1 and texts[0][3].startswith("RECORDER BLIND: occluded")
    rects, texts = _kinds(ov.build_items(None, 524, 868, now, None))
    assert len(rects) == 1 and "NO DATA" in texts[0][3]


def test_items_menu_state_and_safe_mode():
    now = 500.0
    menu_state = {"status": "ok", "in_match": False, "match": 2, "elixir": None, "hand": [], "wall": now}
    items = ov.build_items(menu_state, 524, 868, now)
    assert len(items) == 1 and "no battle" in items[0][3]
    safe = ov.build_items(ov.demo_state(now, phase=0.0), 730, 1200, now, safe=True)
    assert len(safe) == 1 and safe[0][0] == "text" and safe[0][2] < 46        # only the status line, in the title bar
    safe = ov.build_items(None, 730, 1200, now, None, safe=True)
    assert len(safe) == 1 and safe[0][2] < 46


def test_items_survive_odd_units_and_hand():
    now = 500.0
    st = {"status": "ok", "in_match": True, "wall": now, "elixir": None, "enemy_units": [{"team": "enemy"}, {"x": "a", "y": 1}],
          "friendly_units": None, "hand": [{"slot": 9, "state": "card", "card": "X"}, {"state": "card"}], "towers": None,
          "perception": {"poor": ["hud_covered"]}}
    items = ov.build_items(st, 524, 868, now)
    assert not [i for i in items if i[0] == "rect"]
    assert "POOR: hud_covered" in items[0][3] and items[0][4] == ov.YELLOW


def test_title_rule_matches_the_recorders():
    ex = ["Google Play Games"]
    assert ov.title_matches("Clash Royale - someone", "Clash Royale", ex, False)
    assert not ov.title_matches("Watch Clash Royale videos", "Clash Royale", ex, False)
    assert not ov.title_matches("Clash Royale - Google Play Games", "Clash Royale", ex, False)
    assert ov.title_matches("Untitled - Notepad", "notepad", [], True)
    assert not ov.title_matches("anything", "", [], True)


def test_plan_line_drawn_while_fresh_and_gone_after():
    import overlay as ov
    now = 1000.0
    st = ov.demo_state(now)
    plan = {"wall": now - 1.0, "dry_run": False, "plays": [{"card": "Knight", "slot": 0, "to_ref": [290, 520]}]}
    items = ov.build_items(st, 730, 1200, now, now, plan=plan)
    lines = [i for i in items if i[0] == "line"]
    assert len(lines) == 1 and lines[0][5] == ov.GREEN
    assert lines[0][2] > lines[0][4]                       # starts at the hand (lower on screen) and ends higher up
    assert any(i[0] == "text" and i[3] == "Knight" and i[4] == ov.GREEN for i in items)
    old = dict(plan, wall=now - ov.PLAN_SHOW_S - 0.1)
    assert not [i for i in ov.build_items(st, 730, 1200, now, now, plan=old) if i[0] == "line"]
    dry = dict(plan, dry_run=True)
    assert [i for i in ov.build_items(st, 730, 1200, now, now, plan=dry) if i[0] == "line"][0][5] == ov.YELLOW
    assert not [i for i in ov.build_items(st, 730, 1200, now, now, plan={"wall": now, "plays": [{"slot": 9}]}) if i[0] == "line"]
