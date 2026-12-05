"""Perception round 2026-11-27: tower 'destroyed' evidence, plate / hand-strip caches, opponent duplicate deploys and card groups, the game
clock, the draft priors, ground positions, and the new latest.json fields (notes/improvement_log.md, 'Perception round 2026-11-27')."""
import glob
import json
from pathlib import Path

import cv2
import pytest

from clash_recorder import draftctx
from clash_recorder import towers as T
from clash_recorder.analyze import HandStrip, SlotCache, analyze_window_image, load_config
from clash_recorder.opponent import GameClock, OpponentModel, estimate_clock_offset, resolve_family
from clash_recorder.units import BADGE_DY_MEASURED, ground_point

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
CFG = load_config(ROOT / "config.json")
STATE = ROOT / "state"


def R(v, frac, conf=0.55):
    return T.BarRead(True, frac, str(v), v, conf)


def _feed(tk, name, reads, t0, dt=0.1):
    t = t0
    for r in reads:
        tk.update({name: r}, t)
        t += dt
    return t


# ------------------------------------------------------------------------------------------------ towers: destroyed needs evidence

def test_a_full_tower_whose_plate_is_hidden_is_hidden_not_destroyed():
    tk = T.TowerTracker(1.5)
    t = _feed(tk, "your_left", [R(1890, 1.0, 0.9)] * 20, 0.0)
    t = _feed(tk, "your_left", [T.BarRead(False)] * 20, t)          # 2 s without a plate (our troops on it)
    pub = tk.publish()
    assert pub["towers_src"]["your_left"] != "destroyed" and pub["towers_abs"]["your_left"] == 1890
    assert "your_left" in pub["towers_hidden"] and pub["towers_hidden"]["your_left"] >= 1.5
    t = _feed(tk, "your_left", [R(1890, 1.0)] * 3, t)                # the plate is back: no revive needed, nothing changed
    assert tk.publish()["towers_src"]["your_left"] != "destroyed" and "your_left" not in tk.publish()["towers_hidden"]


def test_a_full_tower_gone_for_long_is_destroyed_once():
    tk = T.TowerTracker(1.5)
    t = _feed(tk, "your_left", [R(1890, 1.0, 0.9)] * 20, 0.0)
    t = _feed(tk, "your_left", [T.BarRead(False)] * 65, t)          # 6.5 s gone: HIDDEN_MAX_S
    assert tk.publish()["towers_src"]["your_left"] == "destroyed"
    _feed(tk, "your_left", [R(1890, 1.0, 0.6), T.BarRead(False)] * 6, t)   # stray reads that never add up: stays destroyed
    assert tk.publish()["towers_src"]["your_left"] == "destroyed"


def test_a_low_tower_whose_bar_goes_is_destroyed_after_hold_s():
    tk = T.TowerTracker(1.5)
    t = _feed(tk, "your_right", [R(1890, 1.0, 0.9)] * 10, 0.0)
    for v in range(1890, 300, -160):                                  # steady damage: ~1600 HP/s over 1 s steps
        t = _feed(tk, "your_right", [R(v, v / 1890, 0.9)], t, dt=0.1)
    t = _feed(tk, "your_right", [R(300, 300 / 1890, 0.9)] * 3, t)
    t = _feed(tk, "your_right", [T.BarRead(False)] * 17, t)
    assert tk.publish()["towers_src"]["your_right"] == "destroyed"


def test_a_tower_losing_hp_fast_is_destroyed_when_its_rate_would_have_emptied_it():
    tk = T.TowerTracker(1.5)
    t = 0.0
    for i in range(30):                                                # 1890 -> ~1050 in 3 s (280 HP/s), all believable
        v = int(1890 - 28 * i)
        tk.update({"enemy_left": R(v, v / 1890, 0.9)}, t)
        t += 0.1
    hp = tk.publish()["towers_abs"]["enemy_left"]
    need = tk._destroy_after("enemy_left", tk.state["enemy_left"])
    assert 1.5 <= need < T.HIDDEN_MAX_S and need == pytest.approx(hp / 280.0, rel=0.25)


def test_revive_tolerates_a_held_value_a_little_below_the_honest_one():
    """234249_m1: the right tower was believed 1813 (a misread held under the 4 % noise band) while 1890 read every frame; the old revive
    test (read <= pre * 1.03 + 1) never passed. A destroyed-from-low tower needs REVIVE_N_STRONG reads."""
    tk = T.TowerTracker(1.5)
    t = _feed(tk, "your_right", [R(1890, 1.0, 0.9)] * 20, 0.0)
    st = tk.state["your_right"]
    st.destroyed, st.pre_destroy, st.strong_destroy, st.hp, st.frac, st.source = True, (1813.0, 0.96), False, 0.0, 0.0, "destroyed"
    _feed(tk, "your_right", [R(1890, 1.0, 0.52)] * T.REVIVE_N, t)
    assert tk.publish()["towers_src"]["your_right"] == "revived"
    st.destroyed, st.pre_destroy, st.strong_destroy, st.source = True, (300.0, 0.16), True, "destroyed"
    t2 = _feed(tk, "your_right", [R(290, 0.15, 0.6)] * (T.REVIVE_N_STRONG - 2), t + 1.0)
    assert tk.publish()["towers_src"]["your_right"] == "destroyed" and st.destroyed
    _feed(tk, "your_right", [R(290, 0.15, 0.6)] * 2, t2)
    assert tk.publish()["towers_src"]["your_right"] == "revived" and not st.destroyed


def test_revive_works_without_a_learned_maximum():
    tk = T.TowerTracker(1.5)
    st = tk.state["enemy_right"]
    st.seen, st.destroyed, st.pre_destroy = True, True, (None, 0.27)
    st.strong_destroy = True
    _feed(tk, "enemy_right", [R(696, 0.25, 0.55)] * 12, 0.0)
    assert tk.publish()["towers_abs"]["enemy_right"] == 696


@pytest.mark.skipif(not glob.glob(str(STATE / "matches" / "*" / "20261126-234249_m1")), reason="no archived match")
def test_recorded_phantom_towers_are_not_destroyed_on_replay():
    """The archived raw reads of four matches with phantom 'destroyed' towers (towers_raw, ~4 Hz): none is called destroyed while its
    digits still read later in the match; the real destructions in them still are."""
    names = {"20261126-234249_m1": "your_right", "20261126-220241_m13": "your_left", "20261126-224910_m1": "your_right",
             "20261127-112603_m1": "enemy_right"}
    for name, tower in names.items():
        d = glob.glob(str(STATE / "matches" / "*" / name))[0]
        rows = [json.loads(x) for x in open(Path(d) / "timeline.jsonl", encoding="utf-8") if x.strip()]
        tk = T.TowerTracker(1.5)
        last_conf = max(r["t"] for r in rows if (r.get("towers_raw") or {}).get(tower) and r["towers_raw"][tower][0]
                        and r["towers_raw"][tower][2] >= 0.45 and r["towers_raw"][tower][1] >= 0.1)
        for r in rows:
            raw = r.get("towers_raw") or {}
            reads = {n: (T.BarRead(True, raw[n][1], None if raw[n][0] is None else str(raw[n][0]), raw[n][0], raw[n][2]) if n in raw
                         else T.BarRead(False)) for n in T.ALL}
            tk.update(reads, r["t"])
            if r["t"] < last_conf - 0.01:
                assert tk.publish()["towers_src"][tower] != "destroyed", (name, r["t"])


# ------------------------------------------------------------------------------------------------ speed: plate cache, hand strip

def _battle(name):
    im = cv2.imread(str(FIX / name))
    assert im is not None
    return im


def test_plate_cache_gives_the_uncached_readings_and_rereads_a_changed_number():
    frames = [_battle(n) for n in ("towers_all_full.png", "towers_enemy_left_damaged.png", "towers_enemy_right_destroyed.png")]
    plain, cached = T.TowerReader(CFG, 1, 1), T.TowerReader(CFG, 1, 1, cache_plates=True)
    for im in [f for f in frames for _ in range(3)]:
        a, b = plain.read(im), cached.read(im)
        assert {k: (r.present, r.value, r.frac) for k, r in a.items()} == {k: (r.present, r.value, r.frac) for k, r in b.items()}
    assert cached.plate_hits > 0
    im = frames[0].copy()
    cached.read(im)
    r0 = cached.read(im)
    box = r0["enemy_left"].glyphs[0] if r0["enemy_left"].glyphs else None
    if box:                                                            # wipe the printed number: the plate must be read again
        x0, y0, x1, y1 = box
        im[y0:y1, x0:x1] = im[y0:y1, x0:x1] // 3
        hits = cached.plate_hits
        r1 = cached.read(im)
        assert cached.plate_hits <= hits + 5 and r1["enemy_left"].value != r0["enemy_left"].value or r1["enemy_left"].value is None


def test_hand_strip_reuses_an_unchanged_hand_and_rereads_a_changed_one():
    from clash_recorder.fastident import FastIdentifier
    from clash_recorder.identify import Identifier
    ident = FastIdentifier(Identifier(ROOT / "exemplars", CFG["slot_inner_margin"]))
    a, b = _battle("elixir4_full_hand.png"), _battle("elixir5_full_hand.png")
    strip = HandStrip()
    cache = SlotCache(4)
    r1 = analyze_window_image(a, CFG, ident, slot_cache=cache, hand_strip=strip)
    r2 = analyze_window_image(a, CFG, ident, slot_cache=cache, hand_strip=strip)
    ref = analyze_window_image(a, CFG, ident)
    assert [s.name for s in r1.slots] == [s.name for s in ref.slots] == [s.name for s in r2.slots]
    if all(s.empty or s.name for s in r1.slots):
        assert strip.hits == 1
    r3 = analyze_window_image(b, CFG, ident, slot_cache=cache, hand_strip=strip)
    assert [s.name for s in r3.slots] == [s.name for s in analyze_window_image(b, CFG, ident).slots]


# ------------------------------------------------------------------------------------------------ opponent elixir / cards

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))


def _u(x, y, ty=None):
    return {"x": x, "y": y, "type": ty, "stale": False}


def _drive(m, frames):
    out = []
    for t, us in frames:
        out += m.update(t, us)
    return out


def test_the_same_card_confirmed_twice_is_charged_once():
    m = OpponentModel(KB)
    frames = [(0.0, [])] + [(0.25 * k, [_u(150, 150 + 8 * k, "Goblins")]) for k in range(1, 6)]
    frames += [(1.5 + 0.25 * k, []) for k in range(14)]                # the pack is lost (longer than the track memory) ...
    frames += [(5.0 + 0.25 * k, [_u(300, 360 + 4 * k, "Goblins")]) for k in range(6)]   # ... and found again further on, as a new track
    frames += [(7.0 + 0.25 * k, []) for k in range(8)]
    deps = _drive(m, frames)
    assert len(deps) == 1 and m.merged >= 1 and m.charged == pytest.approx(2.0)


def test_two_different_cards_close_in_time_are_both_charged():
    m = OpponentModel(KB)
    frames = [(0.0, [])] + [(0.25 * k, [_u(150, 150 + 8 * k, "Giant")]) for k in range(1, 6)]
    frames += [(2.0 + 0.25 * k, [_u(420, 150 + 8 * k, "Musketeer")]) for k in range(6)] + [(5.0, [])]
    assert sorted(t for d in _drive(m, frames) for t in d["types"]) == ["Giant", "Musketeer"]


def test_family_resolved_by_the_draft_pool():
    assert resolve_family("Skeletons", 1, {"Skeleton Army", "Giant"}) == "Skeleton Army"
    assert resolve_family("Skeletons", 1, {"Skeletons", "Skeleton Army"}) == "Skeletons"
    assert resolve_family("Skeletons", 5, {"Skeletons", "Skeleton Army"}) == "Skeleton Army"
    assert resolve_family("Giant", 1, {"Skeleton Army"}) == "Giant"
    m = OpponentModel(KB)
    m.pool = {"Skeleton Army"}
    frames = [(0.0, [])] + [(0.25 * k, [_u(200, 150 + 6 * k, "Skeletons")]) for k in range(1, 6)] + [(3.0, [])]
    deps = _drive(m, frames)
    assert deps and deps[0]["types"] == ["Skeleton Army"] and deps[0]["assumed_cost"] == 3


def test_recent_cards_lists_members_and_unit_counts():
    m = OpponentModel(KB)
    frames = [(0.0, [])] + [(0.25 * k, [_u(200, 150 + 6 * k, "Archers"), _u(222, 150 + 6 * k, "Archers")]) for k in range(1, 8)]
    _drive(m, frames)
    cards = m.recent_cards(2.0)
    assert len(cards) == 1 and cards[0]["card"] == "Archers" and cards[0]["units_card"] == 2 and cards[0]["alive"] == 2
    from clash_recorder.recorder import card_groups
    units = [{"team": "enemy", "x": 200, "y": 192, "track_id": 7}, {"team": "enemy", "x": 222, "y": 192, "track_id": 8}]
    g = card_groups(cards, units)
    assert sorted(g[0]["track_ids"]) == [7, 8] and "members_xy" not in g[0]


def test_game_clock_from_the_first_elixir_step():
    gc = GameClock()
    gc.update(0.0, 8.05)
    assert gc.src == "first_reading" and gc.offset == pytest.approx(9.8, abs=0.01)
    gc.update(0.5, 8.05)
    gc.update(1.6, 9.07)                                              # 8 -> 9 at t 1.6: game second 11.2
    assert gc.src == "first_step" and gc.offset == pytest.approx(11.2 - 1.6) and not gc.late_start
    late = GameClock()
    late.update(0.0, 10.0)
    assert late.late_start and late.offset >= 14.0
    assert estimate_clock_offset([(0.0, 8.05), (1.6, 9.07)]) == pytest.approx(9.6)
    assert gc.snapshot(10.0)["game_t"] == pytest.approx(19.6)


# ------------------------------------------------------------------------------------------------ draft priors

def _draft_log(tmp_path, wall):
    recs = [{"wall": wall - 60, "event": "start"}]
    rows = [["Rocket", "Earthquake", "Freeze"], ["Skeleton Dragons", "Inferno Dragon", "Wizard"], ["Ram Rider", "Wall Breakers", "Mega Knight"],
            ["Barbarians", "Cannon", "Goblin Hut"], ["Tornado", "Zap", "Goblin Curse"], ["Goblins", "Skeleton Barrel", "Skeleton Army"],
            ["Miner", "Goblin Machine", "Battle Healer"], ["Flying Machine", "Mega Minion", "Ice Wizard"]]
    for i, r in enumerate(rows):
        recs.append({"wall": wall - 50 + i, "event": "pick", "opponent_offered": r})
    recs.append({"wall": wall - 10, "event": "draft_complete", "deck": ["Fireball", "Electro Wizard", "Balloon", "Bomb Tower", "Arrows",
                                                                       "Skeletons", "Valkyrie", "Spear Goblins"],
                 "offers": [["Freeze", "Fireball", "Poison"], ["Hunter", "Musketeer", "Electro Wizard"]]})
    p = tmp_path / "draft_log.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in recs) + "\n", encoding="utf-8")
    return p


def test_draft_context_pool_rows_and_priors(tmp_path):
    p = _draft_log(tmp_path, 1000.0)
    ctx = draftctx.load_draft_context(p, 1000.0)
    assert ctx["opp_rows"] == 8 and len(ctx["opp_pool"]) == 24 and "Skeleton Army" in ctx["opp_pool"]
    assert draftctx.load_draft_context(p, 1000.0 + draftctx.MAX_AGE_S + 20) == {}
    hp = draftctx.hand_prior(ctx)
    assert {"Fireball", "Valkyrie", "Musketeer"} <= hp and "Goblin Barrel" not in hp
    pool = draftctx.OppPool(ctx)
    b0 = pool.boost()
    assert b0["Skeleton Army"] == draftctx.POOL_BOOST_FULL and "Giant" not in b0
    assert not pool.observe("Goblins", 0.9, 1)
    assert pool.observe("Goblins", 0.9, 2)                            # two tracks: the row is settled
    b1 = pool.boost()
    assert b1["Goblins"] > b0["Goblins"] and b1["Skeleton Army"] < 0 and b1["Miner"] == b0["Miner"]


def test_prior_boost_moves_the_troop_model_toward_the_pool():
    from clash_recorder.unit_types import UnitTyper
    m = UnitTyper(ROOT / "exemplars_units").model
    if m is None:
        pytest.skip("no troop model")
    tr = {"points": [], "crops": [], "disks": []}              # no appearance: the prior decides
    a = m.posterior(tr, top_k=len(m.cards))
    target = a["candidates"][len(a["candidates"]) // 2][0]
    b = m.posterior(tr, top_k=len(m.cards), prior_boost={target: 5.0})
    pa = dict(a["candidates"]).get(target, 0.0)
    pb = dict(b["candidates"]).get(target, 0.0)
    assert pb > pa


def test_exemplar_path_cannot_name_a_card_outside_the_drafted_deck():
    from clash_recorder.fastident import FastIdentifier
    from clash_recorder.identify import Identifier
    ident = FastIdentifier(Identifier(ROOT / "exemplars", CFG["slot_inner_margin"]))
    crop = cv2.imread(str(sorted((ROOT / "exemplars" / "Knight").glob("*.png"))[0]))
    assert ident.identify(crop)[0] == "Knight"
    ident.allowed = {"Archers", "Giant"}
    assert ident.identify(crop)[0] != "Knight"
    ident.allowed = None
    assert ident.identify(crop)[0] == "Knight"


# ------------------------------------------------------------------------------------------------ ground position + loop fields

def test_ground_point_uses_measured_badge_heights():
    assert ground_point({"x": 100.0, "y": 300.0, "type": "Giant"}) == (100.0, 300.0 + BADGE_DY_MEASURED["Giant"], "type")
    assert ground_point({"x": 100.0, "y": 300.0, "type": "Spear Goblins"})[1] == 308.0
    assert ground_point({"x": 1, "y": 1, "type": None, "coarse": {"hp_class": "heavy"}})[2] == "class"
    assert ground_point({"x": 1, "y": 1, "type": None})[2] == "default"


def test_tower_threat_flags_unseen_damage():
    from clash_recorder.recorder import tower_threat
    pub = {"hp_loss_rate": {"your_left": 300.0, "your_right": 0.0, "your_king": 0.0}, "towers_hidden": {}}
    hint = {"your_left": {"n": 0}, "your_right": {"n": 2}, "your_king": {"n": 0}}
    th = tower_threat(pub, hint)
    assert th["your_left"]["unseen"] and th["your_left"]["losing"] and not th["your_right"]["losing"]


def test_loop_publishes_the_new_fields(monkeypatch, tmp_path):
    from test_recorder_loop import jl, run_loop
    out = run_loop(monkeypatch, tmp_path, [_battle("towers_all_full.png")] * 20 + [_battle("units_7_enemies.png")] * 15)
    latest = json.loads((out / "latest.json").read_text(encoding="utf-8"))
    for k in ("towers_hidden", "tower_threat", "game_t", "clock", "hud_covered", "enemy_cards"):
        assert k in latest, k
    us = latest["enemy_units"] + latest["friendly_units"]
    assert us and all("gx" in u and "gy" in u and u["gy"] >= u["y"] for u in us)
    assert all(k in u for u in us for k in ("x", "y", "team", "type", "stale"))      # nothing renamed or removed
    tl = jl(out / "timeline.jsonl")
    assert tl and "towers_max" in tl[-1] and "game_t" in tl[-1]
    rows = jl(out / "units.jsonl")
    assert any("gx" in u for r in rows for u in r["units"])
