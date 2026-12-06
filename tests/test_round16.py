"""Round 16 (improver cycle 10): opening waste on units still on the enemy half, building spawns, a splash reserve for the first swarm push, and the
play.py fallback lane.

Recorded situations (state/matches/loss/<match>/units.jsonl, timeline.jsonl; state/exec_log.jsonl):
- 20261126-234249_m1 3.15 s: a Tombstone at (353, 300) (untyped for 1.1 s, coarse archetype 'building', not moving) and its first skeleton track at
  (376, 342), age 0.13 s, still on THEIR half. Live: Knight + Archers (6 elixir) at 3.4 / 4.5 s; the left Goblins + Minions push at 6-11 s then met
  1-3 elixir (-1384 hp). The frozen advisor of this cycle (advise_round16_baseline.py) still sends the Knight at 3.1 s.
- 20261126-235921_m3 6.2 s: two untyped tracks at y 315 / 360 (Minions, Archers): Knight at 10 elixir on the baseline; the left tower fell at 19 s.
- 20261126-235921_m2 90.2 s: our LEFT tower already destroyed, enemy Archers crossing on the right (y 390-395): the play.py fallback (Musketeer,
  'unplayed for 80 s') went LEFT, the 60 s deploy majority; the right tower lost 1369 hp in the next 10 s. Same at 131.6 s (Mini P.E.K.K.A left,
  a unit at x 282 = just left of the centre line)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
import advise_round16_baseline as base  # noqa: E402
from test_play import KB  # noqa: E402
from test_round9 import st  # noqa: E402

OPEN_HAND = ["Knight", "Archers", "Arrows", "Goblin Cage"]
TOMB = {"x": 353.2, "y": 300.5, "track_id": 1, "age_s": 0.25, "vx": 0.0, "vy": 0.3,
        "coarse": {"air_ground": "ground", "speed": "medium", "range": "melee", "hp_class": "medium", "archetype": "building"}}
SKEL = {"x": 376.4, "y": 341.8, "track_id": 2, "age_s": 0.13,
        "coarse": {"air_ground": "ground", "speed": "very fast", "range": "melee", "hp_class": "light", "archetype": "melee_fighter"}}


def cards(out):
    return [p.get("card") for p in (out.get("plan") or [])] if out.get("action") == "play" else []


def test_tombstone_spawn_on_their_half_reproduced_on_the_baseline_and_held_now():
    b = base.advise(st(10.0, OPEN_HAND, enemies=[TOMB, SKEL], t=3.15), KB, 1.0, {})
    assert cards(b) == ["Knight"], b.get("why")
    a = advise.advise(st(10.0, OPEN_HAND, enemies=[TOMB, SKEL], t=3.15), KB, 1.0, {})
    assert a["action"] == "hold" and a.get("rule") == "round16_hold" and "spawns of a building" in a["why"], a.get("why")


def test_opening_untyped_units_not_yet_across_the_river_are_not_answered():
    en = [{"x": 171, "y": 315, "track_id": 1, "age_s": 0.47}, {"x": 176, "y": 360, "track_id": 2, "age_s": 0.19}]
    hand = ["Arrows", "Archers", "Skeletons", "Knight"]
    b = base.advise(st(10.0, hand, enemies=en, t=6.2), KB, 1.0, {})
    assert b["action"] == "play" and not all(advise.is_spell_card(c) for c in cards(b)), b.get("why")
    a = advise.advise(st(10.0, hand, enemies=en, t=6.2), KB, 1.0, {})
    assert all(advise.is_spell_card(c) for c in cards(a)), a.get("why")       # no troop at units on their half (a spell may still go)


def test_opening_unit_past_the_river_is_still_answered():
    en = [{"x": 171, "y": 420, "track_id": 1, "age_s": 2.0, "type": "Knight"}]
    a = advise.advise(st(10.0, ["Knight", "Archers", "Skeletons", "Musketeer"], enemies=en, t=8.0), KB, 1.0, {})
    assert a["action"] == "play", a.get("why")


def test_building_spawn_rule_after_the_opening_and_released_once_they_cross():
    tomb = {"x": 152, "y": 300, "track_id": 5, "age_s": 6.0, "vx": 0.0, "vy": 0.0, "type": "Tombstone"}
    sk = {"x": 160, "y": 345, "track_id": 6, "age_s": 0.3, "vx": 0.0, "vy": 40.0}
    hand = ["Knight", "Archers", "Musketeer", "Mini P.E.K.K.A"]
    a = advise.advise(st(8.0, hand, enemies=[tomb, sk], t=52.0), KB, 1.0, {})
    assert a["action"] == "hold", a.get("why")
    # a walking Goblins pack that the coarse read once called 'building' is not a building (234249_m1 track 6 at 7.65-8.25 s)
    assert not advise._r16_buildingish({"x": 169, "y": 322, "track_id": 6, "age_s": 0.63, "vx": -3.9, "vy": -1.0, "coarse": {"archetype": "building"}})
    assert advise._r16_buildingish(TOMB, set())


def test_swarm_reserve_keeps_the_arrows_for_the_first_swarm_push():
    mem = {}
    hand = ["Knight", "Arrows", "Musketeer", "Mini P.E.K.K.A"]
    gob = [{"x": 150, "y": 150, "track_id": 1, "age_s": 1.0, "type": "Goblins"}]
    advise.advise(st(4.0, hand, enemies=gob, t=20.0), KB, 1.0, mem)           # the opponent shows Goblins on its half
    one = [{"x": 170, "y": 400, "track_id": 2, "age_s": 3.0, "type": "Musketeer"}]
    out = advise.advise(st(5.5, hand, enemies=one, t=30.0), KB, 1.0, mem)
    assert not any(c in ("Knight", "Musketeer", "Mini P.E.K.K.A") for c in cards(out)) or out.get("elixir_after_plan", 0) >= 3.0, out.get("why")
    # no swarm shown: the answer goes as before
    keep = advise.R1_NO_WAIT
    advise.R1_NO_WAIT = False         # 2026-12-07: R1 no longer holds against a Musketeer (tests/test_adv_matchup_1207.py); this compares round 16 only
    try:
        out2 = advise.advise(st(5.5, hand, enemies=one, t=30.0), KB, 1.0, {})
    finally:
        advise.R1_NO_WAIT = keep
    b2 = base.advise(st(5.5, hand, enemies=one, t=30.0), KB, 1.0, {})
    assert cards(out2) == cards(b2)


def test_fallback_lane_prefers_the_standing_tower_and_the_attacked_lane():
    from test_play_round5 import make
    ex, _ = make()
    ex.memory["r5"] = {"deploys": [{"t": 40.0 + i, "lane": "left", "cost": 3, "types": []} for i in range(5)]}
    # 235921_m2 90.2 s: our left tower gone, Archers crossing right, deploy majority left
    s = {"t": 90.2, "towers": {"your_left": 0.0, "your_right": 1.0},
         "enemy_units": [{"x": 416, "y": 326, "type": "Archers"}, {"x": 432, "y": 395, "type": "Archers"}]}
    assert ex._fallback_lane(s) == "right"
    # 131.6 s: a unit at x 282 (left of the centre line), left tower still gone
    s = {"t": 131.6, "towers": {"your_left": 0.0, "your_right": 0.28}, "enemy_units": [{"x": 282, "y": 414}]}
    assert ex._fallback_lane(s) == "right"
    # both towers standing: the lane with an enemy past the bridge beats the deploy majority
    s = {"t": 100.0, "towers": {"your_left": 1.0, "your_right": 1.0}, "enemy_units": [{"x": 430, "y": 400, "type": "Archers"}]}
    assert ex._fallback_lane(s) == "right"
    s = {"t": 100.0, "towers": {"your_left": 1.0, "your_right": 1.0}, "enemy_units": []}
    assert ex._fallback_lane(s) == "left"                                       # nothing on the board: the deploy majority as before
