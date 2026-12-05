import json
import random
from pathlib import Path

import pytest

from clash_recorder import cards
from clash_recorder.opponent_deck import (
    OpponentDeck, OpponentElixir, OpponentTracker, deploy_to_cards, key_counter_tracker)

KB = cards.load()
EVENTS = Path(__file__).resolve().parent.parent / "state" / "events.jsonl"
DECK8 = ["Giant", "Knight", "Archers", "Minions", "Musketeer", "Arrows", "Mini P.E.K.K.A", "Fireball"]


def sim_match(seed, n_plays):
    """True 8-card cycle, random player. order = [hand x4, next, q1, q2, q3]; yields (play, hand, order)."""
    rng = random.Random(seed)
    order = DECK8[:]
    rng.shuffle(order)
    for _ in range(n_plays):
        c = rng.choice(order[:4])
        order.remove(c)
        order.append(c)
        yield c, set(order[:4]), list(order)


def test_card_played_three_plays_ago_is_certainly_out_and_four_ago_is_not():
    d = OpponentDeck()
    for i, c in enumerate(DECK8[:4]):
        d.observe_play(c, float(i))
    assert d.certainly_out() == set(DECK8[:4])
    d.observe_play(DECK8[4], 4.0)               # DECK8[0] is now 4 plays ago
    assert DECK8[0] not in d.certainly_out()
    assert DECK8[1] in d.certainly_out()
    assert d.plays_until_return(DECK8[1]) == 1 and d.plays_until_return(DECK8[4]) == 4


def test_rule_matches_true_cycle_simulation():
    for seed in range(40):
        d = OpponentDeck()
        for c, hand, order in sim_match(seed, 30):
            d.observe_play(c, 0.0)
            assert len(hand) == 4
            assert d.certainly_out() <= set(DECK8) - hand         # never wrong about "out"
            assert d.certainly_in_hand() <= hand                  # never wrong about "in"
            assert hand & set(d.seen) <= d.possibly_in_hand()
            if d.plays >= 4:
                assert d.certainly_out() == set(order[4:])        # exactly the last four plays
                assert d.next_return(4) == order[4:]
                assert d.next_return(1) == [order[4]]              # "next" re-enters on the very next play
                if d.cycle_known():
                    assert d.certainly_in_hand() == hand
        assert d.anomalies == []


def test_next_return_order_and_k():
    d = OpponentDeck()
    for c in DECK8[:4]:
        d.observe_play(c)
    assert d.next_return(1) == [DECK8[0]]
    assert d.next_return(2) == DECK8[:2]
    assert d.next_return(4) == DECK8[:4]
    d.observe_play(None)
    assert d.next_return(2) == [DECK8[1], DECK8[2]]
    assert d.next_return_slots(4) == [DECK8[1], DECK8[2], DECK8[3], None]


def test_never_more_than_four_in_hand_and_probabilities_sum_to_four():
    for seed in range(20):
        d = OpponentDeck()
        for i, (c, hand, order) in enumerate(sim_match(seed, 25)):
            d.observe_play(None if i % 5 == 2 else c)
            assert len(d.certainly_in_hand()) <= 4
            total = sum(d.hand_probabilities().values()) + d.expected_unseen_in_hand()
            assert total == pytest.approx(4.0)
            assert d.certainly_out() <= set(DECK8) - hand          # untyped plays never make "out" wrong


def test_unknown_plays_degrade_confidence():
    d = OpponentDeck()
    for c in DECK8:
        d.observe_play(c)
    assert d.cycle_known() and d.confidence() == 1.0
    assert d.certainly_in_hand() == set(DECK8[:4])
    assert d.p_in_hand(DECK8[0]) == 1.0
    d.observe_play(None)
    assert d.unknown_plays == 1 and d.unknown_in_window() == 1
    assert d.confidence() == 0.0 and d.p_in_hand(DECK8[0]) == pytest.approx(4 / 5)
    d.observe_play(None)
    assert d.p_in_hand(DECK8[0]) == pytest.approx(4 / 6)
    assert d.certainly_out() == set(DECK8[6:])


def test_partial_deck_probability_uniform_over_remaining_slots():
    d = OpponentDeck()
    d.observe_play("Giant")
    assert d.p_in_hand("Giant") == 0.0
    assert d.p_unseen_in_hand() == pytest.approx(4 / 7)       # 4 hand slots among 7 candidates
    assert d.unseen_slots() == 7 and not d.cycle_known()


def test_statistical_calibration_before_four_plays():
    rng = random.Random(1)
    hits = n = 0
    for _ in range(8000):
        order = DECK8[:]
        rng.shuffle(order)
        for _ in range(2):
            c = rng.choice(order[:4])
            order.remove(c)
            order.append(c)
        others = [c for c in DECK8 if c not in order[-2:]]
        n += 1
        hits += others[0] in order[:4]
    assert hits / n == pytest.approx(4 / 6, abs=0.02)


def test_ninth_card_and_replay_are_anomalies_not_crashes():
    d = OpponentDeck()
    for c in DECK8:
        d.observe_play(c)
    d.observe_play("Hog Rider")
    assert len(d.seen) == 8 and d.anomalies[-1]["kind"] == "ninth_card"
    d2 = OpponentDeck()
    d2.observe_play("Giant")
    d2.observe_play("Giant")
    assert d2.anomalies[0]["kind"] == "replayed_within_4"


def test_slack_shrinks_certainty_window():
    d = OpponentDeck()
    for c in DECK8[:4]:
        d.observe_play(c)
    assert d.certainly_out(slack=1) == set(DECK8[1:4])


def test_deploy_to_cards_mapping():
    assert deploy_to_cards([], 2) == [None]
    assert deploy_to_cards(["Mini P.E.K.K.A", "Mini P.E.K.K.A"], 2) == ["Mini P.E.K.K.A"]
    assert deploy_to_cards(["Skeletons"], 10) == ["Skeleton Army"]
    assert deploy_to_cards(["Giant", "Minions"], 4) == ["Giant", "Minions"]
    assert deploy_to_cards(["Weird"], 1) == [None]


# ---- elixir -------------------------------------------------------------------------------------------
def test_regen_phases_and_start():
    e = OpponentElixir(KB)
    assert e.regen(0, 2.8) == pytest.approx(1.0)
    assert e.regen(110, 130) == pytest.approx(10 / 2.8 + 10 / 1.4)
    e.advance(2.8)
    assert e.mid == pytest.approx(6.0)


def test_known_cost_used_and_band_ordered():
    e = OpponentElixir(KB)
    e.observe_play("Giant", 0.0)
    assert e.band() == (0.0, 0.0, 0.0)
    e2 = OpponentElixir(KB)
    e2.observe_play(None, 0.0, cost=3)
    assert (e2.lo, e2.mid, e2.hi) == (0.0, 2.0, 3.0)
    e3 = OpponentElixir(KB)
    e3.observe_play(None, 0.0, cost=8)               # a huge hint must not break the ordering
    assert e3.lo <= e3.mid <= e3.hi


def test_leaking_and_afford():
    e = OpponentElixir(KB)
    e.advance(30)
    assert e.leaking() and e.certainly_leaking() and e.wasted_mid > 0
    assert e.can_afford("Golem") == "yes"
    e.observe_play("Giant", 30)
    e.observe_play("Golem", 30)
    assert not e.leaking()
    assert e.can_afford("Giant") == "no"
    e.advance(30 + 2.8 * 5)
    assert e.can_afford("Giant") == "yes"


def test_elixir_when_card_returns():
    e = OpponentElixir(KB)
    e.advance(0)
    r = e.elixir_when_card_returns("Giant", plays_until=0)
    assert r["card_cost"] == 5 and r["earliest_playable_s"]["mid"] == 0.0
    r2 = e.elixir_when_card_returns("Giant", plays_until=2, other_cost=4)
    assert r2["chain_cost"] == 13
    t = r2["earliest_playable_s"]
    assert t["mid"] > 0 and t["lo"] >= t["mid"] >= t["hi"]


def test_tracker_elixir_when_card_returns_uses_cycle_position():
    tr = OpponentTracker(KB)
    for i, c in enumerate(DECK8[:4]):
        tr.observe_play(c, float(i))
    r = tr.elixir_when_card_returns(DECK8[0])      # oldest of the last 4 plays -> back after 1 play
    assert r["plays_until"] == 1
    assert tr.elixir_when_card_returns(DECK8[3])["plays_until"] == 4
    assert tr.elixir_when_card_returns("Zap")["plays_until"] == 0   # never seen -> maybe in hand now


# ---- key counters -------------------------------------------------------------------------------------
def test_key_counter_safe_risky_unknown():
    assert {"Knight", "Mini P.E.K.K.A"} <= set(KB["cards"]["Giant"]["answered_by"])
    deck = ["Giant", "Hog Rider", "Zap", "Fireball", "Minions", "Musketeer", "Knight", "Mini P.E.K.K.A"]
    d = OpponentDeck()
    for c in deck:                    # last four plays: Minions, Musketeer, Knight, Mini P.E.K.K.A
        d.observe_play(c)
    r = key_counter_tracker(d, "Giant", KB)
    assert set(r["counters_certainly_out"]) == {"Knight", "Mini P.E.K.K.A"}
    assert r["verdict"] == "safe" and r["p_any_counter_in_hand"] == 0.0
    d.observe_play("Giant")           # replays Giant: it was 8 plays ago, legal; Knight is now 3 plays ago
    r = key_counter_tracker(d, "Giant", KB)
    assert r["verdict"] == "safe"
    d.observe_play("Zap")             # Knight is still the 4th most recent play: out (next card)
    d.observe_play("Fireball")        # Knight is now 5th most recent: back in hand with certainty
    r = key_counter_tracker(d, "Giant", KB)
    assert r["verdict"] == "risky" and "Knight" in r["counters_certainly_in_hand"]
    d2 = OpponentDeck()
    d2.observe_play("Hog Rider")
    r = key_counter_tracker(d2, "Giant", KB)
    assert r["verdict"] == "unknown" and r["unseen_slots"] == 7


# ---- real logged matches ------------------------------------------------------------------------------
def real_matches():
    by = {}
    for line in EVENTS.read_text(encoding="utf-8").splitlines():
        e = json.loads(line)
        if e.get("type") == "enemy_deploy":
            by.setdefault((e["run"], e["match"]), []).append(e)
    return by


def test_replay_real_logged_matches():
    by = real_matches()
    assert by, "no enemy_deploy events found in state/events.jsonl"
    typed_cards = 0
    for evs in by.values():
        tr = OpponentTracker(KB)
        for e in sorted(evs, key=lambda e: e["t"]):
            tr.observe_deploy(e["t"], e.get("types", []), e.get("units", 1), e.get("assumed_cost"))
            lo, mid, hi = tr.elixir.band()
            assert 0.0 <= lo <= mid <= hi <= 10.0
            assert len(tr.deck.certainly_in_hand()) <= 4
            assert len(tr.deck.seen) <= 8
            assert len(tr.deck.certainly_out()) <= 4
            total = sum(tr.deck.hand_probabilities().values()) + tr.deck.expected_unseen_in_hand()
            assert total == pytest.approx(4.0)
            assert tr.snapshot()["counters"]["verdict"] in ("safe", "risky", "unknown")
        typed_cards += len(tr.deck.seen)
        if tr.deck.plays >= 4:
            assert set(c for c in tr.deck.history[-4:] if c) == tr.deck.certainly_out()
    assert typed_cards >= 1


def test_reject_violations_drops_impossible_replays_and_keeps_elixir_consistent():
    tr = OpponentTracker(KB)
    tr.observe_play("Giant", 0.0)
    tr.observe_play("Giant", 1.0)             # impossible within 4 plays: dropped, no second 5 elixir spent
    assert tr.deck.plays == 1 and tr.deck.dropped == 1
    assert tr.elixir.spent == tr.elixir.spent[:1]
    d = OpponentDeck(reject_violations=False)
    d.observe_play("Giant")
    assert d.observe_play("Giant") is True and d.plays == 2


def test_real_logs_contradict_cycle_rule_often_when_not_filtered():
    """Documents a measured fact: raw typed deploys in our logs violate the cycle rule (re-detections and
    spawned troops), so the filtered tracker must be the default. Counts are printed in notes/opponent_model.md."""
    by = real_matches()
    worst = 0.0
    for evs in by.values():
        d = OpponentDeck()
        for e in sorted(evs, key=lambda e: e["t"]):
            for c in deploy_to_cards(e.get("types", []), e.get("units", 1)):
                d.observe_play(c, e["t"])
        if d.plays:
            worst = max(worst, len(d.anomalies) / d.plays)
    assert worst > 0.1
