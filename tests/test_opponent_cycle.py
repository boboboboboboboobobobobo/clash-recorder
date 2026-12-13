"""2026-12-08 opponent card cycle: deck reconstruction, cycle position, out-of-hand cards (synthetic play sequences)."""
from clash_recorder import cards
from clash_recorder.opponent import CardCycle, OpponentModel, cycle_card

KB = cards.load()


def run(seq):
    cc = CardCycle()
    for i, c in enumerate(seq):
        cc.play(float(i), c)
    return cc


def test_last_four_plays_are_out_of_hand():
    cc = run(["Giant", "Archers", "Zap", "Knight", "Musketeer"])
    assert cc.in_hand_possible("Giant")                     # 4 plays after it: drawn again
    assert cc.plays_until_back("Archers") == 1
    assert cc.plays_until_back("Zap") == 2
    assert cc.plays_until_back("Musketeer") == 4
    assert cc.out_of_cycle(["Zap", "Giant", "Fireball"]) == ["Zap"]
    assert cc.in_hand_possible("Fireball")                  # never seen: may be in hand


def test_unnamed_plays_advance_the_cycle():
    cc = run(["Zap", None, None, None])
    assert cc.plays_until_back("Zap") == 1
    cc.play(4.0, None)
    assert cc.in_hand_possible("Zap")


def test_log_alias_and_spell_helpers():
    cc = run(["Log", "Giant"])
    assert cc.spell_out("The Log") and cc.spell_out("Log")
    assert cc.counter_out(["Zap", "The Log", "Arrows"])     # the only small spell shown is out
    assert not run(["Giant"]).counter_out(["Zap"])          # nothing shown: nothing proven


def test_deck_unknown_slots_and_overflow():
    cc = run(["A", "B", "C"])
    d = cc.deck()
    assert d["cards"] == ["A", "B", "C"] and d["unknown_slots"] == 5 and not d["complete"]
    cc = run(list("ABCDEFGH") + ["A", "B", "X"])
    d = cc.deck()
    assert len(d["cards"]) == 8 and d["unknown_slots"] == 0 and d["extra"] and "A" in d["cards"]


def test_exact_hand_when_deck_known():
    cc = run(list("ABCDEFGH"))
    assert sorted(cc.hand()) == ["A", "B", "C", "D"]
    cc.play(9.0, None)
    assert cc.hand() is None


def test_repeat_inside_queue_is_recorded():
    cc = run(["Giant", "Knight", "Giant"])
    assert cc.repeats == [("Giant", 1)]
    assert cc.plays_until_back("Giant") == 4


def test_cycle_card_rules():
    table = {"Goblin Brawler": (0, 1), "Knight": (3, 1)}
    assert cycle_card({"card": "Knight", "mirror": True}) == "Mirror"
    assert cycle_card({"card": "Goblin Brawler"}, table) is False
    assert cycle_card({"card": None, "types": [], "typed": False, "assumed_cost": 3.5}) is None
    assert cycle_card({"types": ["Knight"], "typed": True}) == "Knight"


def test_model_snapshot_keys():
    m = OpponentModel(KB)
    m.update(0.0, [])
    s = m.snapshot()
    for k in ("elixir_est", "elixir_low", "elixir_high", "deploys_seen", "over_budget", "opp_deck", "opp_cycle", "opp_out_of_cycle"):
        assert k in s
    assert s["opp_deck"]["unknown_slots"] == 8
    m.note_play(1.0, "Fireball")
    s = m.snapshot()
    assert s["opp_out_of_cycle"]["key_spells"] == ["Fireball"]
    assert s["elixir_est"] == round(m.mid, 1)               # note_play does not touch the estimate
    assert s["deploys_seen"] == 0
