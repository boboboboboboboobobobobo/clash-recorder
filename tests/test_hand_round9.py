"""Round 9: a hand name must agree with the elixir digit read from the card (20261126-210146 m1 slot 3: Goblin Giant read as Minions / Lightning / Giant)."""
from clash_recorder.analyze import cost_checked
from clash_recorder.handart import shared_hand_art, COST_PENALTY

ART = shared_hand_art()


def test_a_six_cost_drop_can_never_be_minions():
    assert cost_checked(ART, "Minions", 6) is None
    assert cost_checked(ART, "Goblin Giant", 6) == "Goblin Giant"
    assert cost_checked(ART, "Giant", 6) is None            # Giant costs 5


def test_unreadable_digit_or_unknown_cost_keeps_the_name():
    assert cost_checked(ART, "Minions", None) == "Minions"
    assert cost_checked(ART, None, 6) is None


def test_cost_penalty_outweighs_a_typical_score_gap():
    assert COST_PENALTY >= 0.2
