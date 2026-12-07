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


def classic(*a, **k):
    return ov.build_items(*a, style="classic", **k)


def _kinds(items):
    return [i for i in items if i[0] == "rect"], [i for i in items if i[0] == "text"]


def test_items_boxes_names_colours_and_hud():
    now = 500.0
    st = ov.demo_state(now, phase=0.0)
    rects, texts = _kinds(classic(st, 524, 868, now))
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
    assert classic(st, 690, 1135, 500.0) == classic(json.loads(json.dumps(st)), 690, 1135, 500.3)


def test_items_stale_or_blind_show_no_boxes_only_the_marker():
    now = 500.0
    st = ov.demo_state(now - 4.0, phase=0.0)
    rects, texts = _kinds(classic(st, 524, 868, now))
    assert len(rects) == 1 and rects[0][5] == ov.RED                          # the red frame around the window
    assert all(t[3].startswith(("NO DATA", "recorder not")) for t in texts)
    st = dict(ov.demo_state(now, phase=0.0), status="occluded")
    rects, texts = _kinds(classic(st, 524, 868, now))
    assert len(rects) == 1 and texts[0][3].startswith("RECORDER BLIND: occluded")
    rects, texts = _kinds(classic(None, 524, 868, now, None))
    assert len(rects) == 1 and "NO DATA" in texts[0][3]


def test_items_menu_state_and_safe_mode():
    now = 500.0
    menu_state = {"status": "ok", "in_match": False, "match": 2, "elixir": None, "hand": [], "wall": now}
    items = classic(menu_state, 524, 868, now)
    assert len(items) == 1 and "no battle" in items[0][3]
    safe = classic(ov.demo_state(now, phase=0.0), 730, 1200, now, safe=True)
    assert len(safe) == 1 and safe[0][0] == "text" and safe[0][2] < 46        # only the status line, in the title bar
    safe = classic(None, 730, 1200, now, None, safe=True)
    assert len(safe) == 1 and safe[0][2] < 46


def test_items_survive_odd_units_and_hand():
    now = 500.0
    st = {"status": "ok", "in_match": True, "wall": now, "elixir": None, "enemy_units": [{"team": "enemy"}, {"x": "a", "y": 1}],
          "friendly_units": None, "hand": [{"slot": 9, "state": "card", "card": "X"}, {"state": "card"}], "towers": None,
          "perception": {"poor": ["hud_covered"]}}
    items = classic(st, 524, 868, now)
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
    items = classic(st, 730, 1200, now, now, plan=plan)
    lines = [i for i in items if i[0] == "line"]
    assert len(lines) == 1 and lines[0][5] == ov.GREEN
    assert lines[0][2] > lines[0][4]                       # starts at the hand (lower on screen) and ends higher up
    assert any(i[0] == "text" and i[3] == "Knight" and i[4] == ov.GREEN for i in items)
    old = dict(plan, wall=now - ov.PLAN_SHOW_S - 0.1)
    assert not [i for i in classic(st, 730, 1200, now, now, plan=old) if i[0] == "line"]
    dry = dict(plan, dry_run=True)
    assert [i for i in classic(st, 730, 1200, now, now, plan=dry) if i[0] == "line"][0][5] == ov.YELLOW
    assert not [i for i in classic(st, 730, 1200, now, now, plan={"wall": now, "plays": [{"slot": 9}]}) if i[0] == "line"]


# ------------------------------------------------------------------------------------------------ the glass look (default)
def _glass_state(now=500.0, full_keys=True):
    st = ov.demo_state(now, phase=0.0)
    st["layout"] = {"frame": [730, 1200], "viewport": [84.0, 46.0, 730.0, 1195.0], "native": True}
    if not full_keys:                                   # a recorder that writes none of the optional keys
        for k in ("game_t", "opponent", "layout"):
            st.pop(k, None)
        for u in st["enemy_units"] + st["friendly_units"]:
            u.pop("hp_conf", None)
    return st


PLAN = {"wall": 499.0, "dry_run": False, "why": "round 20 floor: 2 enemy unit(s) (Skeleton Dragons); more",
        "plays": [{"card": "Knight", "slot": 0, "to_ref": [290, 520]}]}
BATCH = {"wall": 499.0, "card": "Knight", "brain": {"rank": 7, "n_options": 34, "top": [{"card": "Battle Ram", "spot": "x"}]}}


@pytest.mark.parametrize("full_keys", [True, False])
@pytest.mark.parametrize("compact", [True, False])
@pytest.mark.parametrize("plan,batch", [(PLAN, BATCH), (None, None), (dict(PLAN, dry_run=True), None)])
def test_glass_draws_with_and_without_optional_keys(full_keys, compact, plan, batch):
    items = ov.build_items(_glass_state(full_keys=full_keys), 730, 1200, 500.0, 500.0, plan=plan, batch=batch, compact=compact)
    assert items and all(i[0] in ("rect", "text", "rrect", "oval", "gtext", "poly", "dline") for i in items)
    assert items[0][0] == "rrect"                                   # the panel comes first
    texts = [i[3] for i in items if i[0] == "gtext"]
    assert any(t.startswith(("0:", "1:", "2:", "OT", "--:--")) for t in texts)
    assert ("Knight" in texts) == (plan is not None)
    assert any(t.startswith("Battle Ram") for t in texts) == (batch is not None)


def test_glass_panel_facts_and_clear_of_hand_and_tower_numbers():
    st = _glass_state()
    items = ov.build_items(st, 730, 1200, 500.0, 500.0, plan=PLAN, batch=BATCH)
    texts = [i[3] for i in items if i[0] == "gtext"]
    assert "5.0" in texts and any(t.startswith("~") for t in texts)           # ours and the opponent estimate
    assert any("2 enemy unit(s)" in t for t in texts) and not any("round 20" in t for t in texts)
    assert "Battle Ram  ours #7/34" in texts
    assert "2534" not in texts and "Knight" in texts
    panel = items[0]
    assert panel[4] <= 190 and panel[2] >= 46                              # inside the game's profile corner...
    px_hand = ov.make_mapper(st["layout"], 730, 1200)(ov.SLOT_CENTERS_X[0], ov.SLOT_Y)
    assert panel[4] < px_hand[1] - 100                                          # ...far above the hand
    tower = ov.make_mapper(st["layout"], 730, 1200)(*ov.TOWER_LABEL_XY["enemy_left"])
    assert panel[4] < tower[1]
    full = ov.build_items(st, 730, 1200, 500.0, 500.0, plan=PLAN, batch=BATCH, compact=False)
    assert len(full) > len(items) and full[0][4] > panel[4]


def test_glass_unit_pills_hp_bar_colours_and_rings():
    items = ov.build_items(_glass_state(), 730, 1200, 500.0, 500.0)
    ovals = [i for i in items if i[0] == "oval"][1:]                              # [0] is the status dot of the panel
    assert len(ovals) == 4 and all(o[7] is None for o in ovals)                 # two unnamed units: a dark rim + a bright ring each
    assert [o[5] for o in ovals] == [ov.T_ENEMY[1], ov.T_ENEMY[0], ov.T_STALE[1], ov.T_STALE[0]]     # (the second is stale)
    pills = [i for i in items if i[0] == "rrect" and i[5] in (ov.T_ENEMY[0], ov.T_OURS[0]) and i[7] > 5]
    assert {p[5] for p in pills} == {ov.T_ENEMY[0], ov.T_OURS[0]}              # Giant (enemy) and Musketeer (ours)
    assert all(p[7] == (p[4] - p[2]) // 2 for p in pills)                       # fully rounded
    assert [i for i in items if i[0] == "poly"]                                  # the pointer under each pill
    texts = [i[3] for i in items if i[0] == "gtext"]
    assert "Giant" in texts and "Musketeer" in texts
    bars = [i for i in items if i[0] == "rrect" and i[4] - i[2] == 4 and i[5] != ov.G_TRACK]
    fills = [b[5] for b in bars]
    assert ov.G_LOW in fills                                                     # Musketeer hp_conf 0.25 -> grey bar
    assert ov.hp_colour(0.63) in fills                                           # Giant hp .63, conf .9 -> hp colour
    assert ov.hp_colour(1.0) == ov.HP_FULL and ov.hp_colour(0.5) == ov.HP_MID and ov.hp_colour(0.0) == ov.HP_LOW
    st = _glass_state()
    st["friendly_units"][0]["hp_conf"] = 0.95
    fills = [i[5] for i in ov.build_items(st, 730, 1200, 500.0, 500.0) if i[0] == "rrect" and i[4] - i[2] == 4]
    assert ov.HP_FULL in fills


def test_glass_same_name_units_merge_into_one_tag_with_the_lowest_hp():
    st = _glass_state()
    st["enemy_units"] = [{"team": "enemy", "x": 200 + 10 * i, "y": 300, "hp": h, "hp_conf": 0.9, "type": "Barbarians"}
                         for i, h in enumerate((1.0, 0.3, 0.8))]
    st["friendly_units"] = []
    items = ov.build_items(st, 730, 1200, 500.0, 500.0)
    assert [i[3] for i in items if i[0] == "gtext" and "Barbarians" in i[3]] == ["Barbarians \u00d73"]
    assert len([i for i in items if i[0] == "rrect" and i[5] == ov.T_ENEMY[0]]) == 1
    assert ov.hp_colour(0.3) in [i[5] for i in items if i[0] == "rrect" and i[4] - i[2] == 4]


def test_glass_close_tags_never_overlap_use_dots_and_have_no_leader_lines():
    st = _glass_state()
    names = ("Giant", "Musketeer", "Knight", "Archers", "Wizard", "Valkyrie")
    st["enemy_units"] = [{"team": "enemy", "x": 200 + 7 * i, "y": 300 + 2 * i, "hp": 1.0, "type": n} for i, n in enumerate(names)]
    st["friendly_units"] = []
    items = ov.build_items(st, 730, 1200, 500.0, 500.0)
    pills = [i for i in items if i[0] == "rrect" and i[5] == ov.T_ENEMY[0] and i[7] > 5]
    for a in range(len(pills)):
        for b in range(a + 1, len(pills)):
            pa, pb = pills[a], pills[b]                                          # (kind, x0, y0, x1, y1, ...)
            assert not (pa[1] < pb[3] and pb[1] < pa[3] and pa[2] < pb[4] and pb[2] < pa[4])
    dots = [i for i in items if i[0] == "gtext" and len(i[3]) == 1]
    assert len(pills) + len(dots) == len(names) and dots                          # what did not fit became a dot with an initial
    assert not [i for i in items if i[0] == "dline"]                              # no leader lines at all
    first_text = next(k for k, i in enumerate(items) if i[0] == "gtext" and i[3] == "Giant")
    assert [k for k, i in enumerate(items) if i[0] == "poly"][0] < first_text     # pointers are drawn under the pill text


def test_glass_planned_drop_is_a_double_ring_with_gold_pill_and_expires():
    items = ov.build_items(_glass_state(), 730, 1200, 500.0, 500.0, plan=PLAN)
    assert [i for i in items if i[0] == "oval" and i[5] == ov.G_GOLD] and [i for i in items if i[0] == "oval" and i[5] == ov.G_DROP_B]
    assert [i for i in items if i[0] == "dline" and i[5] == ov.G_GOLD and i[7]]  # dashed line from the hand slot
    assert any(i[0] == "rrect" and i[5] == ov.G_GOLD for i in items)             # the gold name pill
    old = ov.build_items(_glass_state(500.0 + ov.PLAN_TEXT_S + 1), 730, 1200, 500.0 + ov.PLAN_TEXT_S + 1, 500.0 + ov.PLAN_TEXT_S + 1, plan=PLAN)
    assert not [i for i in old if i[0] == "oval" and i[5] in (ov.G_GOLD, ov.G_DROP_B)]
    later = ov.build_items(_glass_state(502.9), 730, 1200, 502.9, 502.9, plan=PLAN)   # ring still up, line gone (PLAN_SHOW_S)
    assert [i for i in later if i[0] == "oval" and i[5] == ov.G_DROP_B] and not [i for i in later if i[0] == "dline" and i[7]]


def test_glass_stale_blind_menu_and_safe():
    now = 500.0
    items = ov.build_items(_glass_state(now - 5), 730, 1200, now, None)
    assert items[0][0] == "rect" and items[0][5] == ov.G_BAD
    assert any(i[0] == "gtext" and i[3].startswith("NO DATA") for i in items)
    items = ov.build_items(dict(_glass_state(), status="occluded"), 730, 1200, now, None)
    assert any(i[0] == "gtext" and i[3].startswith("RECORDER BLIND") for i in items)
    assert any(i[0] == "gtext" and "NO DATA" in i[3] for i in ov.build_items(None, 730, 1200, now, None))
    menu_state = {"status": "ok", "in_match": False, "match": 2, "elixir": None, "hand": [], "wall": now}
    assert any(i[0] == "gtext" and "no battle" in i[3] for i in ov.build_items(menu_state, 730, 1200, now))
    safe = ov.build_items(_glass_state(), 730, 1200, now, safe=True)
    assert len(safe) == 1 and safe[0][0] == "text" and safe[0][2] < 46


def test_glass_items_stable_for_identical_state_and_survive_odd_input():
    st = _glass_state()
    assert ov.build_items(st, 690, 1135, 500.0) == ov.build_items(json.loads(json.dumps(st)), 690, 1135, 500.1)
    odd = {"status": "ok", "in_match": True, "wall": 500.0, "elixir": None, "game_t": "x", "opponent": {"elixir_est": None},
           "enemy_units": [{"team": "enemy"}, {"x": "a", "y": 1}, {"x": 100, "y": 200, "type": "Giant", "hp": None, "hp_conf": "?"}],
           "friendly_units": None, "hand": None, "towers": None, "perception": {"poor": ["hud_covered"]}}
    assert ov.build_items(odd, 524, 868, 500.0, plan={"wall": 500.0, "plays": [{"slot": 1}, "x"]}, batch={"wall": "z"}, compact=False)


def test_options_style_classic_and_config_defaults():
    st = _glass_state()
    assert ov.build_items(st, 730, 1200, 500.0, style="classic") == ov.build_items_classic(st, 730, 1200, 500.0)
    assert ov.build_items(st, 730, 1200, 500.0, cfg={"overlay_style": "classic"}) == ov.build_items_classic(st, 730, 1200, 500.0, cfg={})
    assert ov.build_items(st, 730, 1200, 500.0, cfg={"overlay_full": True}) == ov.build_items(st, 730, 1200, 500.0, compact=False)


def test_last_batch_reads_the_tail_and_brain_shadow_age(tmp_path):
    p = tmp_path / "exec_log.jsonl"
    lines = [json.dumps({"wall": 1.0, "event": "hold"}), json.dumps({"wall": 2.0, "event": "batch", "plays": [{"card": "A", "brain": {"rank": 1, "n_options": 2}}]}),
             json.dumps({"wall": 3.0, "event": "hold"})]
    p.write_text("\n".join(lines) + "\n")
    b = ov.last_batch(p, tail_bytes=60)             # starts mid-line: the cut line is skipped, not fatal
    assert ov.last_batch(p)["wall"] == 2.0 and (b is None or b["wall"] == 2.0)
    assert ov.last_batch(tmp_path / "none.jsonl") is None
    assert ov.brain_shadow(ov.last_batch(p), 3.0) == "hold  ours #1/2" or ov.brain_shadow(ov.last_batch(p), 3.0).endswith("ours #1/2")
    assert ov.brain_shadow(ov.last_batch(p), 99.0) is None


def test_clock_text():
    assert ov.clock_text({"game_t": 44.0}) == ("2:16", "1x")
    assert ov.clock_text({"t": 130}) == ("0:50", "2x")
    assert ov.clock_text({"game_t": 200.0}) == ("OT 1:40", "2x")
    assert ov.clock_text({"game_t": 1528.0}) == ("--:--", "") and ov.clock_text({}) == ("--:--", "")


def test_draw_on_a_fake_canvas_updates_in_place_and_handles_new_kinds():
    import types

    class Canvas:
        def __init__(self): self.n, self.calls = 0, 0
        def _new(self, *a, **k): self.n += 1; self.calls += 1; return self.n
        create_polygon = create_oval = create_text = create_rectangle = create_line = _new
        def coords(self, *a): self.calls += 1
        def itemconfigure(self, *a, **k): self.calls += 1
        def delete(self, *a): self.calls += 1

    me = types.SimpleNamespace(canvas=Canvas(), pool=[], redraws=0, font=lambda px, semi=False: ("f", px, semi))
    first = ov.build_items(_glass_state(), 730, 1200, 500.0, 500.0, plan=PLAN, batch=BATCH)
    ov.Overlay.draw(me, first)
    made = me.canvas.calls
    ov.Overlay.draw(me, first)
    assert me.canvas.calls == made                                  # identical frame: not one Tk call
    st = _glass_state()
    st["enemy_units"][1]["x"] += 5
    ov.Overlay.draw(me, ov.build_items(st, 730, 1200, 500.0, 500.0, plan=PLAN, batch=BATCH))
    assert 0 < me.canvas.calls - made < 12                          # a moved unit: a handful of calls
    ov.Overlay.draw(me, ov.build_items(None, 730, 1200, 500.0, None))   # glass -> NO DATA frame: kinds change, nothing breaks
    assert len(me.pool) == len(ov.build_items(None, 730, 1200, 500.0, None))
