import random

from clash_recorder import cards as cards_mod
from clash_recorder import cycle
from clash_recorder.cycle import OurCycle, elixir_reserve, four_card_cycle_cost, deck_cycle_stats
from clash_recorder.opponent_deck import OpponentDeck

DECK = ["Giant", "Mini P.E.K.K.A", "Musketeer", "Knight", "Archers", "Arrows", "Minions", "Spear Goblins"]
KB = cards_mod.load()
COSTS = {c: cards_mod.cost(KB, c) for c in DECK}
RULES = cycle.load_rules()


def fresh(hand=("Giant", "Knight", "Arrows", "Archers"), nxt="Minions"):
    oc = OurCycle(DECK, COSTS)
    oc.sync(list(hand), nxt)
    return oc


def test_costs_from_cards_json():
    assert COSTS["Giant"] == 5 and COSTS["Spear Goblins"] == 2 and COSTS["Arrows"] == 3


def test_deck_cycle_stats_matches_json_example():
    st = deck_cycle_stats(DECK, COSTS)
    ex = RULES["cycle_cost"]["our_deck_example"]
    assert st["cycle4"] == ex["cycle4"] == 11 and st["avg_elixir"] == ex["avg"]
    assert not st["cycle_deck"]
    assert four_card_cycle_cost([3] * 8) == 12          # RoyaleAPI example


def test_initial_order_and_unknown_pool():
    oc = fresh()
    o = oc.queue_order()
    assert o[:4] == ["Giant", "Knight", "Arrows", "Archers"] and o[4] == "Minions"
    assert o[5:] == [None] * 3
    assert sorted(oc.pool) == sorted(["Mini P.E.K.K.A", "Musketeer", "Spear Goblins"])


def test_plays_until_hand_next_queue():
    oc = fresh()
    assert oc.plays_until("Giant") == (0, 0)
    assert oc.plays_until("Minions") == (1, 1)
    assert oc.plays_until("Musketeer") == (2, 4)       # slot unknown: q1..q3
    assert oc.plays_until("Nope") is None


def test_play_rotates_and_appends_to_back():
    oc = fresh()
    assert oc.play("Knight")
    o = oc.queue_order()
    assert set(o[:4]) == {"Giant", "Arrows", "Archers", "Minions"}
    assert o[-1] == "Knight"
    assert oc.plays_until("Knight") == (4, 4)
    assert not oc.play("Knight")                         # not in hand any more


def test_card_returns_after_four_plays_and_not_before():
    oc = fresh()
    oc.play("Knight")
    for expect in (3, 2, 1):
        oc.play(oc.hand()[0])
        lo, hi = oc.plays_until("Knight")
        assert lo == hi == expect


def test_simulation_matches_game_rule():
    """Random decks, random plays: the model equals a straightforward deque simulation and sync repairs it."""
    rng = random.Random(5)
    for _ in range(50):
        order = DECK[:]
        rng.shuffle(order)
        oc = OurCycle(DECK, COSTS)
        oc.sync(order[:4], order[4])
        for _ in range(20):
            card = rng.choice(order[:4])
            order = [c for c in order[:4] if c != card] + order[4:] + [card]
            assert oc.play(card)
            assert set(oc.order[:4]) == set(order[:4])
            assert oc.order[4] in (None, order[4])
            for i, c in enumerate(oc.order[4:], 4):
                assert c in (None, order[i])
            oc.sync(order[:4], order[4])
            for i, c in enumerate(oc.order[5:], 5):
                assert c in (None, order[i])


def test_queue_knowledge_grows_with_plays_and_resolves_last():
    oc = fresh()
    oc.play("Giant")      # new next is unknown until observed
    assert oc.order[-1] == "Giant"
    oc.sync(oc.hand(), "Musketeer")
    assert oc.order[4] == "Musketeer"
    # known tail entry survives a sync with the same screen
    oc.sync(oc.hand(), "Musketeer")
    assert oc.order[-1] == "Giant"
    # one unknown card, one empty slot: resolved automatically
    assert oc.fully_known() or len(oc.pool) == 2


def test_cycle_cost_to_card_in_hand_is_zero():
    c = fresh().cycle_cost_to("Giant")
    assert c["min"] == 0 and c["max"] == 0


def test_cycle_cost_to_next_card_is_cheapest_hand_card():
    c = fresh().cycle_cost_to("Minions")       # next card: one play, cheapest hand card (Knight/Arrows/Archers 3)
    assert c["min"] == 3 and c["max"] == 3 and c["exact"] is False


def test_cycle_cost_full_order_exact_path():
    oc = OurCycle(DECK, COSTS)
    oc.sync(["Giant", "Knight", "Arrows", "Archers"], "Minions")
    oc.order = ["Giant", "Knight", "Arrows", "Archers", "Minions", "Spear Goblins", "Mini P.E.K.K.A", "Musketeer"]
    c = oc.cycle_cost_to("Musketeer")           # position 7: 4 plays. Cheapest 4 plays
    assert c["exact"] and c["plays"] == 4
    # plays: Knight 3, Arrows 3, Archers 3, then Minions(3) in hand after play1; Spear Goblins (2) joins after play 2
    assert c["min"] == c["max"]
    assert c["min"] <= 12
    assert len(c["path"]) == 4 and "Musketeer" not in c["path"]
    assert oc.cycle_seconds("Musketeer")["min"] == round(c["min"] * 2.8, 1)


def test_cycle_cost_brute_force_equals_dp():
    rng = random.Random(1)
    for _ in range(20):
        order = DECK[:]
        rng.shuffle(order)
        oc = OurCycle(DECK, COSTS)
        oc.sync(order[:4], order[4])
        oc.order = list(order)
        tgt = rng.choice(DECK)
        got = oc.cycle_cost_to(tgt)["min"]
        # brute force over every sequence of hand picks up to 4 plays
        best = [99.0]

        def rec(o, spent, depth):
            if tgt in o[:4]:
                best[0] = min(best[0], spent)
                return
            if depth == 4:
                return
            for c in o[:4]:
                rec([x for x in o[:4] if x != c] + o[4:] + [c], spent + COSTS[c], depth + 1)
        rec(list(order), 0.0, 0)
        assert abs(got - best[0]) < 1e-9


def test_hand_after_cheapest_plays():
    oc = fresh()
    h = oc.hand_after(1)
    assert "Giant" in h and "Minions" in h              # Knight/Arrows/Archers cost 3, first one in hand goes


def _opp(last, seen, p=None):
    d = OpponentDeck()
    for c in last:
        d.observe_play(c)
    s = d.snapshot()
    if p:
        s["p_in_hand"].update(p)
    s["seen"] = list(seen)
    return s


def test_bait_go_when_nothing_threatens_giant():
    plan = fresh().bait_plan("Giant", _opp([], []), RULES)
    assert plan["verdict"] == "go" and plan["bait"] is None


def test_bait_spell_just_used_is_out_for_four_plays():
    oc = fresh(hand=("Spear Goblins", "Knight", "Arrows", "Archers"), nxt="Giant")
    opp = _opp(["Arrows", "Knight"], ["Arrows", "Knight"])
    plan = oc.bait_plan("Spear Goblins", {"certainly_out": ["Arrows"], "seen": ["Arrows"], "last_plays": ["Arrows", "Knight"],
                                          "p_in_hand": {}}, RULES)
    st = {i["spell"]: i for i in plan["threats"]}
    assert st["Arrows"]["state"] == "out" and st["Arrows"]["safe_opponent_plays"] == 3
    assert opp["certainly_out"]


def test_bait_suggests_cheapest_hand_card_hit_by_spell():
    oc = fresh(hand=("Spear Goblins", "Knight", "Arrows", "Minions"), nxt="Giant")
    opp = {"certainly_out": [], "seen": ["Fireball", "Zap"], "last_plays": [], "p_in_hand": {"Fireball": 0.8, "Zap": 0.2}}
    plan = oc.bait_plan("Musketeer", opp, RULES)            # Musketeer is hit by Fireball (4)
    assert plan["verdict"] == "bait"
    assert plan["bait"] == "Spear Goblins"                    # cost 2, hit by Fireball, cheaper than the spell
    assert all(c["card"] != "Musketeer" for c in plan["bait_candidates"])


def test_bait_wait_when_no_bait_in_hand():
    oc = fresh(hand=("Giant", "Mini P.E.K.K.A", "Knight", "Musketeer"), nxt="Arrows")
    opp = {"certainly_out": [], "seen": ["Fireball"], "last_plays": [], "p_in_hand": {"Fireball": 0.9}}
    plan = oc.bait_plan("Musketeer", opp, RULES)
    assert plan["verdict"] == "wait"


def test_bait_respects_own_elixir():
    oc = fresh(hand=("Spear Goblins", "Knight", "Arrows", "Minions"), nxt="Giant")
    opp = {"certainly_out": [], "seen": ["Fireball"], "last_plays": [], "p_in_hand": {"Fireball": 0.9}}
    plan = oc.bait_plan("Musketeer", opp, RULES, elixir=1)
    assert plan["verdict"] == "wait"


def test_reserve_phases_and_leak():
    hand = ["Giant", "Knight", "Arrows", "Archers"]
    r = elixir_reserve(6, hand, COSTS, 60, "Giant", rules=RULES)
    assert r["phase"] == "single" and r["reserve"] == 3 and not r["leak"] and r["may_spend"] == 3
    r2 = elixir_reserve(9.7, hand, COSTS, 60, "Giant", rules=RULES)
    assert r2["leak"]
    r3 = elixir_reserve(6, hand, COSTS, 150, "Giant", rules=RULES)
    assert r3["phase"] == "double" and r3["reserve"] == RULES["reserve"]["double_reserve"]
    r4 = elixir_reserve(6, hand, COSTS, 260, "Giant", rules=RULES)
    assert r4["phase"] == "triple" and r4["reserve"] == 0.0


def test_reserve_punish_and_opening():
    hand = ["Giant", "Knight", "Arrows", "Archers"]
    r = elixir_reserve(8, hand, COSTS, 60, "Giant", opp_band=(0, 1, 2.5), rules=RULES)
    assert r["punish"] and r["reserve"] == 0.0
    r2 = elixir_reserve(10, hand, COSTS, 10, "Giant", rules=RULES)
    assert r2["leak"] and not r2["opening_hold"]
    r3 = elixir_reserve(7, hand, COSTS, 10, "Giant", rules=RULES)
    assert r3["opening_hold"]
    r4 = elixir_reserve(8, hand, COSTS, 60, "Giant", opp_band=(8.5, 9, 10), rules=RULES)
    assert r4["reserve"] == 4


def test_rules_json_numbers_agree_with_opponent_model():
    from clash_recorder.opponent_deck import DEFAULT_PHASES
    ph = tuple((float(p["from_s"]), p["s_per_elixir"]) for p in RULES["elixir"]["phases_s"])
    assert ph == DEFAULT_PHASES
    assert RULES["rotation"]["plays_until_card_in_hand"]["q3"] == 4
    assert RULES["spell_costs"]["Arrows"] == COSTS["Arrows"] and RULES["spell_costs"]["Fireball"] == cards_mod.cost(KB, "Fireball")
