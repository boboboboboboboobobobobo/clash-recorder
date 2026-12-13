"""Measurement helpers of tools/spell_value.py (pure functions, synthetic frames; no archive needed)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import spell_value as sv  # noqa: E402

COST = {"Skeletons": 1, "Knight": 3, "Musketeer": 4}
COUNT = {"Skeletons": 3, "Knight": 1, "Musketeer": 1}


def _u(x, y, t="Knight", tid=1, team="enemy", **kw):
    d = {"team": team, "x": x, "y": y, "type": t, "track_id": tid, "stale": False, "hp": 1.0}
    d.update(kw)
    return d


def test_parse_why_reads_lead_count_value_and_kind():
    w = "3 enemy units (Goblins) heading down the right lane: Arrows aimed at the predicted spot 1.28 s ahead, centred so 3 are inside the radius (elixir value 4.7 for 3)"
    p = sv.parse_why(w)
    assert p["lead_s"] == 1.28 and p["n"] == 3 and p["value"] == 4.7 and p["cost"] == 3.0 and p["kind"] == "defence_clump"
    assert sv.parse_why("round 18 push spell: 2 enemy unit(s) meeting our Battle Ram in the left lane")["kind"] == "push_spell"
    assert sv.parse_why(None)["lead_s"] is None


def test_card_value_splits_card_cost_over_its_units_and_untyped_is_one():
    c, n = COST.get, COUNT.get
    assert sv.card_value("Skeletons", c, n) == (1 / 3, True)
    assert sv.card_value("Knight", c, n) == (3.0, True)
    assert sv.card_value(None, c, n) == (1.0, False)
    assert sv.card_value("Unknown", c, n) == (1.0, False)      # a card the table does not know: counted like an untyped unit


def test_units_in_radius_uses_tile_distance_and_team():
    r = 3.5
    near = _u(200, 300)
    far = _u(200 + 5 * 22.08, 300, tid=2)
    mine = _u(200, 300, team="friendly", tid=3)
    stale = _u(200, 300, tid=4, stale=True)
    got = sv.units_in_radius([near, far, mine, stale], 200, 300, r)
    assert got == [near]
    assert sv.units_in_ring([near, far, mine], 200, 300, r) == [far] or sv.units_in_ring([near, far], 200, 300, r) == [far]


def test_unit_survives_by_track_id_or_position_and_type():
    u = _u(100, 100, "Knight", tid=7)
    assert sv.unit_survives(u, [[_u(400, 400, "Knight", tid=7)]])                 # same id anywhere
    assert sv.unit_survives(u, [[_u(120, 110, "Knight", tid=99)]])                # re-tracked next to its old spot
    assert not sv.unit_survives(u, [[_u(120, 110, "Musketeer", tid=99)]])         # a different type is not it
    assert not sv.unit_survives(u, [[_u(300, 300, "Knight", tid=99)]])            # too far
    assert not sv.unit_survives(u, [[]])                                          # gone
    assert not sv.unit_survives(u, [[_u(100, 100, "Knight", tid=7, stale=True)]])  # a stale track does not count
    assert sv.unit_survives(_u(100, 100, None, tid=None), [[_u(110, 100, "Knight", tid=5)]])   # an untyped unit matches any type


def test_classify_targets():
    assert sv.classify_targets([]) == "none"
    assert sv.classify_targets([None, None]) == "untyped"
    assert sv.classify_targets(["Skeletons", "Goblins"]) == "swarm"
    assert sv.classify_targets(["Musketeer"]) == "ranged"
    assert sv.classify_targets(["Knight"]) == "tank_mixed"
    assert sv.classify_targets(["Knight", "Skeletons"]) == "mixed"


def test_tower_in_reach_picks_the_covered_tower():
    tx, ty = sv.TOWER_XY["left"]
    assert sv.tower_in_reach(tx, ty, 2.5) == "left"
    assert sv.tower_in_reach(tx + 40, ty + 20, 2.5) == "left"
    assert sv.tower_in_reach(290, 214, 2.5) is None
    rx, ry = sv.TOWER_XY["right"]
    assert sv.tower_in_reach(rx, ry + 10, 3.5) == "right"


def test_drop_after_ignores_a_single_misread_frame():
    times = [float(i) for i in range(30)]
    flat = [1000.0] * 30
    assert sv.drop_after(flat, times, 10, 20, 9) == 0.0
    glitch = list(flat)
    glitch[14] = 200.0                          # one bad reading: the 3-frame median removes it
    assert sv.drop_after(glitch, times, 10, 20, 9) == 0.0
    hit = [1000.0] * 12 + [900.0] * 18
    assert sv.drop_after(hit, times, 10, 20, 9) == 100.0
    assert sv.drop_after([None] * 30, times, 10, 20, 9) is None


def test_bucket_and_agg():
    assert sv.bucket(0, [0, 1, 2], ["a", "b", "c"]) == "a"
    assert sv.bucket(1.5, [0, 1, 2], ["a", "b", "c"]) == "c"
    assert sv.bucket(9, [0, 1, 2], ["a", "b", "c"]) == "c"
    assert sv.bucket(None, [0], ["a"]) == "?"
    a = sv.agg([1, 2, 3, None])
    assert a["n"] == 3 and a["mean"] == 2.0 and a["median"] == 2
    assert sv.agg([]) == {"n": 0}


def test_measure_cast_counts_vanished_units_and_value():
    # three Skeletons and a Knight stand at (250, 300); the Skeletons and the Knight's neighbour vanish after the Arrows land
    t0 = 10.0
    un, ut = [], []
    for i in range(60):
        t = i * 0.3
        us = [_u(250, 300, "Skeletons", tid=1), _u(255, 305, "Skeletons", tid=2), _u(245, 300, "Skeletons", tid=3),
              _u(250, 310, "Knight", tid=4), _u(250 + 6 * 22.08, 300, "Knight", tid=5)]
        if t >= t0 + 1.3 + 0.2:
            us = [u for u in us if u["track_id"] in (4, 5)]
        un.append({"t": t, "units": us})
        ut.append(t)
    tt = [i * 0.3 for i in range(60)]
    tl = [{"t": t, "towers": {}} for t in tt]
    ser = {k: [1000.0] * 60 for k in ("your_left", "your_right", "enemy_left", "enemy_right")}
    cast = {"card": "Arrows", "t": t0, "x": 250.0, "y": 300.0, "why": "3 enemy units heading down the left lane: Arrows aimed 1.30 s ahead (elixir value 3.0 for 3)",
            "cost": 3.0}
    m = sv.measure_cast(cast, un, ut, tl, tt, ser, COST.get, COUNT.get, lambda t: {"Skeletons": 40.0, "Knight": 900.0}.get(t),
                        lambda n: 144.0, 0.0)
    assert m is not None
    assert m["n_in"] == 4 and m["n_dead"] == 3
    assert abs(m["removed"] - 1.0) < 1e-6 and abs(m["net"] - (1.0 - 3.0)) < 1e-6          # 3 Skeletons are one 1-elixir card
    assert m["n_ring"] == 1 and m["ring_dead"] == 0                                        # the control Knight stayed
    assert m["n_pred_dead"] == 3 and m["tower"] is None and m["side"] == "their_half"
    assert m["klass"] == "mixed"


def test_measure_cast_returns_none_when_no_frames_after_the_landing():
    un = [{"t": float(i), "units": []} for i in range(5)]
    ut = [float(i) for i in range(5)]
    cast = {"card": "Zap", "t": 3.0, "x": 100.0, "y": 100.0, "why": "", "cost": 2.0}
    assert sv.measure_cast(cast, un, ut, [], ut, {}, COST.get, COUNT.get, lambda t: None, lambda n: None, 0.0) is None


def test_measure_cast_splits_units_that_walked_out_from_units_gone_before_landing():
    # at the play time three Knights stand in the radius: one walks out, one vanishes, one stays; the landing frame sees only the stayer in the radius
    t0, un, ut = 10.0, [], []
    for i in range(70):
        t = i * 0.3
        if t < t0 + 1.0:
            us = [_u(250, 300, tid=1), _u(255, 300, tid=2), _u(245, 300, tid=3)]
        else:
            us = [_u(250, 300, tid=1), _u(250 + 8 * 22.08, 300, tid=2)]          # tid 3 gone, tid 2 far away
        un.append({"t": t, "units": us})
        ut.append(t)
    tt = ut[:]
    ser = {k: [1000.0] * 70 for k in ("your_left", "your_right", "enemy_left", "enemy_right")}
    cast = {"card": "Arrows", "t": t0, "x": 250.0, "y": 300.0, "why": "Arrows aimed 1.50 s ahead", "cost": 3.0}
    m = sv.measure_cast(cast, un, ut, [{"t": t} for t in tt], tt, ser, COST.get, COUNT.get, lambda t: 900.0, lambda n: 144.0, 0.0)
    assert m["n_in_cast"] == 3 and m["n_in"] == 1
    assert m["cast_left_radius"] == 1 and m["cast_gone_before_landing"] == 1
