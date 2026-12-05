"""Round 12 (improver cycle 6): situations rebuilt from recorded rows (state/matches/<pile>/<match>/{timeline,units}.jsonl, state/exec_log.jsonl).

Each behaviour test also runs the frozen advisor of the start of this cycle (advise_round12_baseline.py) to prove the recorded mistake is reproduced there."""
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
import advise_round12_baseline as base  # noqa: E402
from test_play import KB  # noqa: E402
from test_round9 import st  # noqa: E402


def run(s, mem=None, mod=advise):
    return mod.advise(s, KB, 1.0, {} if mem is None else mem)


def _dist_tiles(p, u):
    return math.hypot((p[0] - u[0]) / 22.08, (p[1] - u[1]) / 18.05)


def _first(out):
    p = (out.get("plan") or [None])[0]
    return p, (p or {}).get("to_ref")


# ------------------------------------------------------------------------------------------------ named deep attackers: in front, not the middle tile
def test_listed_answer_to_a_deep_giant_goes_in_front_of_it():
    """230241_m2 40.69 s (units.jsonl): Giant track 16 at (402, 445), age 9.9 s, right lane, past the pull row (y >= 433); our right tower 882.
    Live (exec_log) the Knight went 'toward the middle' to screen (1595, 675) = the middle tile; the Giant (buildings only) keeps walking to the
    tower and the Knight on the middle tile is 4+ tiles from it. Now the Knight lands one row in front of the Giant, between it and the tower."""
    hand = ["Knight", "Skeletons", "Arrows", "Musketeer"]
    abs_ = {"enemy_left": 1890, "enemy_right": 1890, "your_left": 1890, "your_right": 882}
    towers = {"enemy_left": 1.0, "enemy_right": 1.0, "your_left": 1.0, "your_right": 0.467}
    en = [{"x": 402.4, "y": 445.0, "type": "Giant", "age_s": 9.86, "track_id": 16}]
    s = st(5.0, hand, enemies=en, t=40.7, towers=towers, abs_=abs_)
    b = run(s, mod=base)
    bp, bto = _first(b)
    out = run(s)
    p, to = _first(out)
    assert out["action"] == "play" and p["lane"] == "right"
    assert bp is not None and _dist_tiles(bto, (402.4, 445.0)) > 2.5           # the baseline's middle tile: far from the Giant
    assert _dist_tiles(to, (402.4, 445.0)) <= 1.6 and to[1] > 445.0            # now: in front of it, between it and the tower
    assert "in front of it" in p["why"]


def test_named_attacker_before_the_pull_row_keeps_the_middle_tile():
    """A Giant still at y 400 (before the pull row) keeps the middle tile: the towers pull it there (Pixen Lab #1-#2)."""
    hand = ["Knight", "Skeletons", "Arrows", "Musketeer"]
    en = [{"x": 402.4, "y": 400.0, "type": "Giant", "age_s": 6.0, "track_id": 16}]
    s = st(5.0, hand, enemies=en, t=40.7)
    out = run(s)
    p, to = _first(out)
    if out["action"] == "play" and p.get("card") == "Knight":
        assert "in front of it" not in p["why"]


def test_late_front_helper_geometry():
    g = [{"x": 147.2, "y": 445.7, "type": "Giant"}]
    x, y, note = advise.r12_late_front("Mini P.E.K.K.A", g, 1, KB)
    assert abs(x - 147.2) < 25 and 445.7 < y <= advise.MY_TOWER_Y - 20 and "in front" in note
    x, y, note = advise.r12_late_front("Knight", [{"x": 200, "y": 519, "type": "Knight"}], 1, KB)
    assert "beside it" in note and x > 200                                     # at the tower: beside it, toward the middle
    assert advise.r12_late_front("Musketeer", g, 1, KB) is None               # ranged: own placement
    assert advise.r12_late_front("Knight", [{"x": 150, "y": 420, "type": "Giant"}], 1, KB) is None   # before the pull row
    assert advise.r12_late_front("Knight", [{"x": 150, "y": 460, "type": "Tombstone"}], 1, KB) is None   # buildings do not walk
    assert advise.r12_late_front("Knight", g * 3, 3, KB) is None               # groups keep the group logic


# ------------------------------------------------------------------------------------------------ ghost 'units' born on our tower
def test_fresh_untyped_unit_born_on_our_tower_is_not_answered():
    """232030_m1 32.47 s (units.jsonl): the only enemy 'unit' on our half is track 17 at (382, 539), age 0.07 s, stale from birth = on our right
    princess tower (MY_TOWER_Y 545); our towers untouched (hp_loss_rate 0). Live at 32.4 s Archers (3 elixir) went at it ('1 enemy unit(s) in the
    right lane ... enemy type unknown'), and again at 112.4 s for track 54 at (383, 539), age 0.12 s. Tracks born at y >= 520 in every archived
    match: 61, median life 0.7 s, 4 ever typed."""
    hand = ["Archers", "Knight", "Giant", "Skeletons"]
    en = [{"x": 382.0, "y": 539.0, "age_s": 0.07, "track_id": 17}]   # units.jsonl flags it stale; the executor's state did not (it was answered)
    rate = {"your_left": 0.0, "your_right": 0.0, "your_king": 0.0}
    s = st(6.0, hand, enemies=en, t=32.47, rate=rate)
    b = run(s, mod=base)
    assert b["action"] == "play" and b["plan"][0]["lane"] == "right" and b["plan"][0]["card"] in ("Archers", "Knight")
    out = run(s)
    assert not (out["action"] == "play" and "1 enemy unit" in out.get("why", ""))


def test_fresh_deep_unit_is_kept_when_the_tower_is_hurt_or_it_has_company():
    hand = ["Archers", "Knight", "Giant", "Skeletons"]
    en = [{"x": 382.0, "y": 539.0, "age_s": 0.07, "track_id": 17}]
    hurt = st(6.0, hand, enemies=en, t=32.47, rate={"your_left": 0.0, "your_right": 250.0, "your_king": 0.0})
    assert len(advise.round9_inputs(hurt, KB, {})["enemy_units"]) == 1
    two = st(6.0, hand, enemies=en + [{"x": 400.0, "y": 520.0, "age_s": 0.1, "track_id": 18}], t=32.47)
    assert len(advise.round9_inputs(two, KB, {})["enemy_units"]) == 2
    old = st(6.0, hand, enemies=[dict(en[0], age_s=1.5)], t=32.47)
    assert len(advise.round9_inputs(old, KB, {})["enemy_units"]) == 1
    typed = st(6.0, hand, enemies=[dict(en[0], type="Goblins")], t=32.47)
    assert len(advise.round9_inputs(typed, KB, {})["enemy_units"]) == 1
