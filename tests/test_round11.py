"""Round 11 (improver cycle 5): situations rebuilt from recorded rows (state/matches/<pile>/<match>/{timeline,units}.jsonl, state/exec_log.jsonl).

Each behaviour test also runs the frozen advisor of the start of this cycle (advise_round11_baseline.py) to prove the recorded mistake is reproduced there."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
import advise_round11_baseline as base  # noqa: E402
from test_play import KB  # noqa: E402
from test_round9 import st  # noqa: E402


def run(s, mem=None, mod=advise):
    return mod.advise(s, KB, 1.0, {} if mem is None else mem)


def lanes(out):
    return [p["lane"] for p in out.get("plan") or []]


# ------------------------------------------------------------------------------------------------ two untyped units are not always a swarm
def test_two_untyped_cards_born_apart_get_mini_pekka_not_a_hold():
    """224313_m2 117.86 s (units.jsonl): two UNTYPED enemy units in the right lane, track 25 at (388, 421) age 9.67 s (typed Mini P.E.K.K.A earlier,
    bar misread 0.03) and track 24 at (427, 504) age 18.19 s (typed Giant 14 times earlier); our right tower destroyed, elixir ~6.8-7.0, hand Giant /
    Mini P.E.K.K.A / Goblin Cage / Arrows. The baseline calls the pair 'swarm-like', refuses Mini P.E.K.K.A and holds 'threat in the right lane but
    nothing affordable'; live it then sent the Giant to the other lane at 122.7 s (round 8 starvation) while the right lane was attacked."""
    hand = ["Giant", "Mini P.E.K.K.A", "Goblin Cage", "Arrows"]
    towers = {"enemy_left": 0.5, "enemy_right": 0.718, "your_left": 0.888, "your_right": None, "your_king": 1.0}
    abs_ = {"enemy_left": 945, "enemy_right": 1357, "your_left": 1678, "your_right": 0, "your_king": 3056}
    src = {"your_right": "destroyed", "your_left": "digits+bar", "your_king": "digits+bar"}
    en = [{"x": 388, "y": 421, "hp": 0.03, "age_s": 9.67, "track_id": 25}, {"x": 427, "y": 504, "hp": 1.0, "age_s": 18.19, "track_id": 24}]
    s = st(6.8, hand, enemies=en, t=117.9, towers=towers, abs_=abs_, src=src)
    b = run(s, mod=base)
    assert b["action"] == "hold" and "nothing affordable" in b["why"]
    out = run(s)
    assert out["action"] == "play" and out["card"] == "Mini P.E.K.K.A" and lanes(out) == ["right"]


def test_two_untyped_units_born_together_stay_a_swarm():
    """Swarm pairs in the recordings (Skeletons / Goblins / Minions typed later) were born together (75 % within 0.3 s): Mini P.E.K.K.A stays refused."""
    en = [{"x": 150, "y": 420, "age_s": 3.0}, {"x": 172, "y": 425, "age_s": 3.1}]
    assert not advise.r11_two_cards([dict(u, type=None) for u in en])
    s = st(6.0, ["Mini P.E.K.K.A", "Goblin Cage", "Giant", "Archers"], enemies=en, t=60.0)
    out = run(s)
    assert out.get("card") != "Mini P.E.K.K.A"


def test_coarse_hp_class_decides_when_present():
    light = {"hp_class": "light", "p": {"hp_class": 0.9}}
    mid = {"hp_class": "medium", "p": {"hp_class": 0.8}}
    unsure = {"hp_class": "heavy", "p": {"hp_class": 0.2}}
    two = lambda a, b, ages=(1.0, 1.0): [{"type": None, "coarse": a, "age_s": ages[0]}, {"type": None, "coarse": b, "age_s": ages[1]}]  # noqa: E731
    assert advise.r11_two_cards(two(mid, mid))                       # two mid-size silhouettes, born together: still two cards
    assert not advise.r11_two_cards(two(light, light, (1.0, 9.0)))   # two light ones: a swarm even when born apart
    assert advise.r11_two_cards(two(unsure, None, (1.0, 9.0)))       # unsure coarse: the track ages decide
    assert not advise.r11_two_cards(two(unsure, None))
    assert not advise.r11_two_cards([{"type": None}, {"type": None}])     # no ages, no coarse (old recordings): old behaviour
    assert not advise.r11_two_cards([{"type": None, "age_s": 1}, {"type": None, "age_s": 9}, {"type": None, "age_s": 20}])
    assert advise.group_value(two(mid, mid), {}) == 2 * advise.R10_LONE_UNTYPED_VALUE


# ------------------------------------------------------------------------------------------------ win-condition starvation into a live attack
def _starving_memory(mod, hand):
    mem = {}
    run(st(5.0, hand, t=10.0), mem, mod)          # the Giant is first seen in hand at 10 s: the round 8 starvation clock starts
    return mem


def test_starving_giant_is_not_sent_into_the_lane_of_a_stale_flagged_attacker():
    """231530_m1 55.56 s (units.jsonl): track 14 (untyped) walks down the right lane (410, 392) -> (398, 412) and is flagged stale in that frame
    ((398, 427) live again at 55.81 s, at the tower by 57.6 s); our left tower destroyed, right tower 1890, elixir 7.0 (executor). Live at 55.66 s the
    round 8 starvation sent the Giant into the RIGHT lane ('the lane the opponent is not using'); at 59-60 s the right tower lost 478 hp in 3 s with
    2.1 elixir left (round 9 big hit, Knight). Hand approximated from the exec_log slots (Knight slot 0, Giant slot 2)."""
    hand = ["Knight", "Skeletons", "Giant", "Mini P.E.K.K.A"]
    towers = {"enemy_left": 0.981, "enemy_right": 1.0, "your_left": None, "your_right": 1.0, "your_king": 0.939}
    abs_ = {"enemy_left": 1991, "enemy_right": 2030, "your_left": 0, "your_right": 1890, "your_king": 2759}
    src = {"your_left": "destroyed", "your_right": "digits+bar", "your_king": "digits+bar"}
    en = [{"x": 398, "y": 412, "stale": True, "age_s": 18.75, "track_id": 14}]
    s = st(7.0, hand, enemies=en, t=55.66, towers=towers, abs_=abs_, src=src)
    b = run(s, _starving_memory(base, hand), base)
    assert b.get("card") == "Giant" and b.get("rule") == "round8_wincon"           # the recorded play
    out = run(s, _starving_memory(advise, hand))
    assert out.get("card") != "Giant"


def test_starving_giant_still_goes_when_the_board_is_clear_and_keeps_its_threshold():
    hand = ["Knight", "Skeletons", "Giant", "Mini P.E.K.K.A"]
    out = run(st(7.0, hand, t=55.0), _starving_memory(advise, hand))
    assert out.get("card") == "Giant" and out.get("rule") == "round8_wincon"
    # an attacker on our half in the other lane: the Giant waits for cost + R11_STARVE_DEFENDER (9) instead of 7 ...
    en = [{"x": 150, "y": 420, "age_s": 5.0}]
    out = run(st(7.0, hand, enemies=en, t=55.0), _starving_memory(advise, hand))
    assert out.get("card") != "Giant"
    out = run(st(9.2, hand, enemies=en, t=55.0), _starving_memory(advise, hand))
    assert out.get("rule") != "round8_hold"                                          # the bank hold keeps the old threshold: defence is not blocked


# ------------------------------------------------------------------------------------------------ placement vs an attacker already at the tower
def test_big_hit_melee_answer_lands_beside_an_attacker_already_at_the_tower():
    """231530_m2 125.78 s (units.jsonl): untyped attackers at (169, 497), (191, 503), (200, 519) on our left tower (1404 hp, losing hp); the round 9
    answers of tonight went to cardlogic's centre tile (291, 476), ~5 tiles from the attacker. The melee answer now lands beside the deepest one."""
    towers = {"enemy_left": 0.874, "enemy_right": 1.0, "your_left": 0.743, "your_right": 0.789}
    abs_ = {"enemy_left": 1652, "enemy_right": 1890, "your_left": 1404, "your_right": 1491}
    en = [{"x": 200, "y": 519, "age_s": 17.25}]
    s = st(4.5, ["Skeletons", "Giant", "Arrows", "Goblin Cage"], enemies=en, t=125.8, towers=towers, abs_=abs_, rate={"your_left": 450.0})
    b = run(s, mod=base)
    assert b.get("rule") == "round9_big_hit" and abs(b["plan"][0]["to_ref"][0] - 200) > 60       # the recorded far placement
    out = run(s)
    tx, ty = out["plan"][0]["to_ref"]
    assert out.get("rule") == "round9_big_hit" and out["card"] == "Skeletons" and abs(tx - 200) <= 30 and abs(ty - 519) <= 30


def test_two_untyped_attackers_past_the_pull_row_get_the_melee_answer_in_front():
    en = [{"x": 150, "y": 450, "age_s": 12.0}, {"x": 165, "y": 470, "age_s": 3.0}]
    s = st(7.0, ["Knight", "Giant", "Arrows", "Goblin Cage"], enemies=en, t=80.0)
    out = run(s)
    tx, ty = out["plan"][0]["to_ref"]
    assert out["card"] == "Knight" and abs(tx - 165) <= 25 and ty > 470
