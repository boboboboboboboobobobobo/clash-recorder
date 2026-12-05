"""Round 9 (improver cycle 3): the recorder's new quality signals and the farm run 20261126-220241 (11 matches).

Every situation is rebuilt from recorded rows (state/timeline.jsonl, units.jsonl, events.jsonl, exec_log.jsonl of run 220241; times quoted)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
import play  # noqa: E402
from test_play import KB, WIN  # noqa: E402

TW_FULL = {"enemy_left": 1.0, "enemy_right": 1.0, "your_left": 1.0, "your_right": 1.0}


def st(elixir, hand, enemies=(), t=100.0, towers=None, abs_=None, src=None, rate=None, match=1, perception=None, conf=None, costs=None):
    s = {"status": "ok", "in_match": True, "match": match, "t": t, "elixir": elixir, "window": WIN,
         "hand": [{"slot": i, "state": "card", "card": n, "cost": (costs or [None] * 4)[i], "name_conf": (conf or [1.0] * 4)[i]} for i, n in enumerate(hand)],
         "towers": dict(towers or TW_FULL), "opponent": {"elixir_high": 8},
         "enemy_units": [dict({"team": "enemy", "hp": 1.0, "type": None, "stale": False}, **u) for u in enemies]}
    if abs_:
        s["towers_abs"] = abs_
    if src:
        s["towers_src"] = src
    if rate:
        s["hp_loss_rate"] = rate
    if perception:
        s["perception"] = perception
    return s


def run(s, mem):
    return advise.advise(s, KB, 1.0, mem)


# ------------------------------------------------------------------------------------------------ Arrows into rubble
def test_no_finish_spell_at_a_destroyed_enemy_tower():
    """m10: the enemy left tower read 40 / 4 hp at 64.5 s (Arrows finished it: 'destroyed' from 66.8 s), then Arrows went at the same spot at 105.5, 132.1 and
    162.3 s ('about 0 hp'). 15 of the 22 'finish' Arrows of the run hit rubble."""
    hand = ["Arrows", "Knight", "Archers", "Giant"]
    towers = {"enemy_left": None, "enemy_right": 1.0, "your_left": 1.0, "your_right": 1.0}
    abs_ = {"enemy_left": 0, "enemy_right": 1750, "your_left": 1890, "your_right": 1890}
    out = run(st(5.1, hand, t=105.5, towers=towers, abs_=abs_, src={"enemy_left": "destroyed"}), {})
    assert not (out["action"] == "play" and out.get("rule") == "tower_finish_override")
    out = run(st(5.1, hand, t=105.5, towers=towers, abs_=abs_), {})                 # an older recorder: bar None + 0 hp is the same thing
    assert not (out["action"] == "play" and out.get("rule") == "tower_finish_override")


def test_a_living_low_enemy_tower_is_still_finished():
    """m10 64.5 s: the tower at 40 hp (bar 0.021) is finished by Arrows (75 to a crown tower)."""
    towers = {"enemy_left": 0.021, "enemy_right": 1.0, "your_left": 1.0, "your_right": 1.0}
    abs_ = {"enemy_left": 40, "enemy_right": 1750, "your_left": 1890, "your_right": 1890}
    out = run(st(5.1, ["Arrows", "Knight", "Archers", "Giant"], t=64.5, towers=towers, abs_=abs_, src={"enemy_left": "digits+bar"}), {})
    assert out["action"] == "play" and out["card"] == "Arrows" and out.get("rule") == "tower_finish_override"


# ------------------------------------------------------------------------------------------------ big hit on our tower
M4_GOBLINS = [{"x": 389, "y": 407, "type": None}, {"x": 421, "y": 408, "type": "Goblins"}, {"x": 448, "y": 410, "type": None}]


def test_big_hit_seen_attackers_get_a_defender_at_once():
    """m4 47.9-56.5 s: our right tower 1890 -> 508 while the advisor held 'threat in the right lane but nothing affordable' at 6-9 elixir with
    Goblin Cage / Mini P.E.K.K.A / Skeletons / Giant in hand (events: drawn 21.65, 32.15, 36.82, 22.5 s), then sent the Giant LEFT at 56.5 s.
    Recorder at 48.4 s: towers_abs your_right 1458, hp_loss_rate your_right 439."""
    hand = ["Goblin Cage", "Mini P.E.K.K.A", "Skeletons", "Giant"]
    abs_ = {"your_left": 1682, "your_right": 1458, "enemy_left": 1750, "enemy_right": 1750}
    plain = run(st(6.1, hand, enemies=M4_GOBLINS, t=48.4, abs_=abs_), {})
    # no loss signal: the old holding behaviour (the recorded mistake) until round 20, whose defence floor answers a group across the river at 5+ elixir
    assert plain["action"] == "hold" or plain.get("rule") == "r20_floor"
    mem = {}
    out = run(st(6.1, hand, enemies=M4_GOBLINS, t=48.4, abs_=abs_, rate={"your_right": 439.2}), mem)
    assert out["action"] == "play" and out["lane"] == "right" and out.get("rule") == "round9_big_hit"
    assert out["card"] not in ("Goblin Cage", "Giant")
    # the answer is not repeated every tick while it engages
    out2 = run(st(5.1, hand, enemies=M4_GOBLINS, t=48.8, abs_=abs_, rate={"your_right": 300.0}), mem)
    assert out2.get("rule") != "round9_big_hit"


def test_big_hit_with_the_attacker_unseen_still_defends_the_tower():
    """m11 10.2-16.0 s: right tower 1890 -> 1418 -> 946 -> 474 -> 2 with NO enemy unit detected near it (en=[] at 10.2 / 12.4 s); the advisor said 'no
    threat' and played the Giant in the left lane 'near the cap' at 12.7 s. Hand (events): Musketeer, Skeletons, Giant, Knight; elixir 10."""
    hand = ["Musketeer", "Skeletons", "Giant", "Knight"]
    abs_ = {"your_left": 1890, "your_right": 1418, "enemy_left": 1750, "enemy_right": 1750}
    mem = {}
    run(st(10.0, hand, t=9.2, abs_={**abs_, "your_right": 1890}), mem)              # recorded 8.9-9.9 s: 1890
    out = run(st(10.0, hand, t=10.2, abs_=abs_, rate={"your_right": 479.6}), mem)
    assert out["action"] == "play" and out["lane"] == "right" and out.get("rule") == "round9_big_hit"
    assert out["card"] == "Knight"
    assert out["to_ref"][1] > advise.RIVER_Y


def test_sustained_tower_loss_without_a_rate_signal_triggers_too():
    """m4 50.7 s: 1452 -> 922 inside 1.1 s while the 1 s recorder rate read only 46 hp/s (its window): the 3 s loss of believed hit points counts."""
    hand = ["Goblin Cage", "Mini P.E.K.K.A", "Skeletons", "Giant"]
    mem = {}
    floor = advise.R20_FLOOR
    advise.R20_FLOOR = False            # the first tick must stay the recorded hold (round 20 would answer here and the big hit would wait for it)
    try:
        run(st(7.0, hand, enemies=M4_GOBLINS, t=49.6, abs_={"your_left": 1682, "your_right": 1452}), mem)
    finally:
        advise.R20_FLOOR = floor
    out = run(st(7.1, hand, enemies=M4_GOBLINS, t=50.7, abs_={"your_left": 1682, "your_right": 922}, rate={"your_right": 46.0}), mem)
    assert out["action"] == "play" and out.get("rule") == "round9_big_hit" and out["lane"] == "right"


def test_a_tower_finish_is_not_replaced_by_the_big_hit_answer():
    towers = {"enemy_left": 0.021, "enemy_right": 1.0, "your_left": 1.0, "your_right": 0.7}
    abs_ = {"enemy_left": 40, "enemy_right": 1750, "your_left": 1890, "your_right": 1300}
    out = run(st(5.0, ["Arrows", "Knight", "Archers", "Giant"], t=90.0, towers=towers, abs_=abs_, rate={"your_right": 500.0}), {})
    assert out.get("rule") == "tower_finish_override"


# ------------------------------------------------------------------------------------------------ input filter
def test_dying_silhouettes_are_dropped_but_a_one_frame_blip_is_not():
    """units.jsonl run 220241: a track reading 0.1 -> 0.0 standing still is a death animation (m3 track 9 Skeleton Army 1.0 0.2 0.1 0.1 0.1 0.1 0.0, then
    gone); 1.0 -> 0.0 -> 1.0 is a misread (m1 track 27 Musketeer)."""
    mem = {}
    dying = {"x": 400, "y": 480, "track_id": 9, "vx": 0.5, "vy": 0.0}
    blip = {"x": 160, "y": 470, "track_id": 27, "vx": 0.0, "vy": 1.0}
    hand = ["Knight", "Archers", "Arrows", "Giant"]
    s1 = advise.round9_inputs(st(5.0, hand, enemies=[{**dying, "hp": 0.1}, {**blip, "hp": 1.0}], t=42.4), KB, mem)
    assert len(s1["enemy_units"]) == 2
    s2 = advise.round9_inputs(st(5.0, hand, enemies=[{**dying, "hp": 0.0}, {**blip, "hp": 0.0}], t=42.6), KB, mem)
    ids = [u["track_id"] for u in s2["enemy_units"]]
    assert ids == [27]
    moving = {"x": 400, "y": 480, "track_id": 10, "vx": 0.0, "vy": 30.0}
    advise.round9_inputs(st(5.0, hand, enemies=[{**moving, "hp": 0.1}], t=50.0), KB, mem)
    s3 = advise.round9_inputs(st(5.0, hand, enemies=[{**moving, "hp": 0.0}], t=50.2), KB, mem)
    assert len(s3["enemy_units"]) == 1                                              # still walking: not a death silhouette


def test_a_low_bar_attacker_at_a_hurting_tower_is_kept():
    """Live m12 (after the first round 9 reload) 78.3-80.7 s: an untyped unit at (165, 479) read hp 0.0 / 0.03 / 0.0 standing at our left tower while it fell
    1191 -> 811 -> 569: an attacker, not a death silhouette."""
    mem = {}
    u = {"x": 165, "y": 479, "track_id": 77, "vx": 0.0, "vy": 0.0}
    hand = ["Knight", "Archers", "Musketeer", "Giant"]
    advise.round9_inputs(st(4.1, hand, enemies=[{**u, "hp": 0.0}], t=78.3), KB, mem)
    s = advise.round9_inputs(st(4.1, hand, enemies=[{**u, "hp": 0.03}], t=79.5, rate={"your_left": 182.6}), KB, mem)
    assert len(s["enemy_units"]) == 1                     # its tower is losing hit points
    s = advise.round9_inputs(st(4.1, hand, enemies=[{**u, "hp": 0.0}], t=80.7), KB, mem)
    assert len(s["enemy_units"]) == 1                     # low for 2.4 s: longer than any death animation


def test_one_spell_sized_step_with_nobody_on_our_half_is_not_a_big_hit():
    hand = ["Musketeer", "Skeletons", "Giant", "Knight"]
    mem = {}
    run(st(6.0, hand, t=60.0, abs_={"your_left": 1890, "your_right": 1890}), mem)
    out = run(st(6.0, hand, t=60.6, abs_={"your_left": 1890, "your_right": 1548}, rate={"your_right": 342.0}), mem)     # a Rocket-sized step
    out = run(st(6.1, hand, t=60.9, abs_={"your_left": 1890, "your_right": 1548}, rate={"your_right": 420.0}), mem)
    assert out.get("rule") != "round9_big_hit"


def test_poor_typing_blanks_enemy_types():
    hand = ["Knight", "Archers", "Arrows", "Giant"]
    s = advise.round9_inputs(st(5.0, hand, enemies=[{"x": 400, "y": 450, "type": "Giant", "track_id": 1}, {"x": 160, "y": 200, "type": "Tombstone", "track_id": 2}],
                                perception={"poor": ["typing_rate<0.3"]}), KB, {})
    assert s["enemy_units"][0]["type"] is None and s["enemy_units"][0]["type_unreliable"] == "Giant"
    assert s["enemy_units"][1]["type"] == "Tombstone"                               # buildings keep their type (ghost / building logic needs it)
    s = advise.round9_inputs(st(5.0, hand, enemies=[{"x": 400, "y": 450, "type": "Giant", "track_id": 1}], perception={"poor": []}), KB, {})
    assert s["enemy_units"][0]["type"] == "Giant"


def test_low_confidence_or_cost_contradicted_hand_names_are_not_dragged_by_name():
    """210146_m1: slot 3 (Goblin Giant, 6) was named Minions at 9.1-53.5 s; four drags of 'Minions' moved nothing."""
    hand = ["Ice Spirit", "Mini P.E.K.K.A", "Mega Minion", "Minions"]
    s = advise.round9_inputs(st(3.1, hand, costs=[1, 4, 3, 6]), KB, {})
    assert s["hand"][3]["card"] is None and s["hand"][3]["cost"] == 6 and "read cost" in s["hand"][3]["r9_why"]
    assert [h["card"] for h in s["hand"][:3]] == hand[:3]
    s = advise.round9_inputs(st(3.1, hand, conf=[1.0, 0.4, 1.0, 1.0]), KB, {})
    assert s["hand"][1]["card"] is None and s["hand"][1]["r9_dropped_name"] == "Mini P.E.K.K.A"
    s = advise.round9_inputs(st(3.1, hand, conf=[1.0, 0.6, None, 1.0]), KB, {})       # the full vote (3 of 5) and an old recorder keep the name
    assert [h["card"] for h in s["hand"]] == hand


# ------------------------------------------------------------------------------------------------ play.py: drag confirmed by the recorder's spends log
def test_drag_confirmed_by_recorder_spends():
    pd = {"slot": 0, "card": "Arrows", "cost": 3, "cum": 3, "wall": 1000.0}
    s = {"spends": [{"t": 10.0, "wall": 999.0, "drop": 3.0}, {"t": 11.0, "wall": 1000.3, "drop": 1.0}]}
    assert not play.Executor._spend_seen(s, pd)                                    # the 3.0 drop came before the click; 1.0 after is not enough
    s["spends"].append({"t": 11.1, "wall": 1000.4, "drop": 1.9})
    assert play.Executor._spend_seen(s, pd)                                        # 1.0 + 1.9 (the bar regenerated meanwhile)
    assert not play.Executor._spend_seen({}, pd)
    assert play.Executor._spend_seen({"last_spend": {"wall": 1000.2, "drop": 2.9}}, pd)
