"""Round 4 opponent elixir estimator: tracked units, per-type costs, spend capped by regeneration (notes/play_analysis.md finding 3)."""
import sys
from pathlib import Path

import pytest

from clash_recorder import cards
from clash_recorder.opponent import OpponentModel, assumed_cost, group_cost, type_cards

ROOT = Path(__file__).resolve().parent.parent
KB = cards.load()
sys.path.insert(0, str(ROOT / "tools"))


def u(x, y, ty=None):
    return {"x": x, "y": y, "type": ty, "stale": False}


def drive(m, frames, tail=3.0):
    out = []
    for t, us in frames:
        out += m.update(t, us)
    out += m.update(frames[-1][0] + tail, [])
    return out


def quiet(m, seconds):
    t = 0.0
    while t < seconds:
        m.update(t, [])
        t += 0.25
    return t


def test_type_flicker_on_one_unit_is_one_card():
    m = OpponentModel(KB)
    t = quiet(m, 20)
    frames = [(t + 0.3 * k, [u(200 + 4 * k, 250 + 6 * k, ty)]) for k, ty in enumerate(["Archers", "Bomber", "Archers", "Tombstone", "Archers", "Bomber"])]
    deps = drive(m, frames)
    assert len(deps) == 1 and deps[0]["types"] == ["Archers"]


def test_a_unit_first_seen_on_our_half_is_not_a_new_card():
    m = OpponentModel(KB)
    t = quiet(m, 20)
    before = m.snapshot()["elixir_est"]
    deps = drive(m, [(t + 0.3 * k, [u(300, 470 + 5 * k, "Giant")]) for k in range(8)])
    assert deps == [] and m.snapshot()["elixir_est"] >= before


def test_a_typed_giant_standing_on_their_tower_is_not_a_card():
    m = OpponentModel(KB)
    t = quiet(m, 20)
    assert drive(m, [(t + 0.3 * k, [u(160, 200, "Giant")]) for k in range(10)]) == []


def test_a_one_frame_detection_is_not_charged():
    m = OpponentModel(KB)
    t = quiet(m, 20)
    assert drive(m, [(t, [u(300, 280, "Giant")])]) == []


def test_a_unit_hidden_for_three_seconds_comes_back_as_the_same_unit():
    m = OpponentModel(KB)
    frames = [(0.0, []), (0.3, [u(200, 250, "Giant")]), (0.6, [u(200, 262, "Giant")]), (0.9, [u(200, 274, "Giant")])]
    frames += [(3.9, [u(200, 330, "Giant")]), (4.2, [u(200, 342, "Giant")])]
    assert len(drive(m, frames)) == 1


def test_a_building_type_that_walks_is_a_troop_and_cannot_be_a_tombstone_charge():
    m = OpponentModel(KB)
    frames = [(0.0, [])] + [(0.3 * k, [u(150 + 15 * k, 250 + 10 * k, "Tombstone")]) for k in range(1, 12)]
    deps = drive(m, frames)
    assert len(deps) == 1 and "Tombstone" not in deps[0]["types"]
    assert deps[0]["assumed_cost"] == assumed_cost(1)


def test_untyped_cost_follows_group_size():
    assert assumed_cost(1) > assumed_cost(2) > assumed_cost(3) == assumed_cost(5)
    t = type_cards(KB)
    assert t["Archers"] == (3, 2) and t["Goblins"] == (2, 3)
    assert group_cost(["Archers", "Archers"], t) == 3 and group_cost(["Archers"] * 3, t) == 3   # recorder cycle 2: one card per type per deployment
    assert group_cost(["Knight"], t) == 3


def test_spend_is_capped_by_what_the_opponent_can_have():
    """Twelve 5-elixir Giants in 12 seconds: nobody has 60 elixir. The estimate never goes below 0 and never charges more than it holds."""
    m = OpponentModel(KB)
    frames = [(0.0, [])]
    # perception round 2026-11-27: twelve DIFFERENT 5-elixir cards (the same card again within 5 s is now recognised as the same card, not charged)
    five = sorted(n for n, (c, _) in type_cards(KB).items() if c == 5)[:12]
    assert len(five) == 12
    for k in range(12):
        x = 110 + 70 * (k % 6)                               # six places in turn: each card is far from every unit of the last 3.5 s
        ty = five[k]
        frames += [(1.0 + k, [u(x, 300, ty)]), (1.3 + k, [u(x, 306, ty)]), (1.6 + k, [u(x, 312, ty)])]
    drive(m, frames)
    s = m.snapshot()
    assert len(m.deploys) >= 10
    assert min(s["elixir_low"], s["elixir_est"], s["elixir_high"]) >= 0.0
    assert s["over_budget"] >= 5                              # most of them could not be afforded
    assert m.charged <= 5.0 + 12 / 2.8 + 12 * 0.5             # start + regeneration + slack, never the 60 asked for
    assert m.detected_cost == pytest.approx(60.0)
    assert m.mid >= 0.0


def test_an_unaffordable_card_resyncs_the_estimate_to_about_zero_not_below():
    m = OpponentModel(KB)
    m.update(0.0, [])
    m.mid = m.lo = m.hi = 1.0                                 # as if earlier over-counting had drained the estimate
    drive(m, [(1.0, [u(200, 300, "Giant")]), (1.3, [u(200, 306, "Giant")])])
    assert m.over_budget == 1 and m.deploys[-1]["over_budget"] is True
    assert m.mid < 1.5 and m.mid >= 0.0


def test_quiet_opponent_refills_and_the_cap_is_never_exceeded():
    m = OpponentModel(KB)
    quiet(m, 100)
    s = m.snapshot()
    assert s["elixir_est"] == 10.0 and s["over_budget"] == 0


def test_snapshot_keeps_the_keys_the_recorder_and_advisor_read():
    s = OpponentModel(KB).snapshot()
    for k in ("elixir_est", "elixir_low", "elixir_high", "deploys_seen", "last_deploy_t", "last_deploy_x", "last_deploy_cost", "over_budget"):
        assert k in s


# ---- validation against the recorded bot matches (skipped when state/matches is absent)
@pytest.fixture(scope="module")
def replays():
    import opp_validate as V
    ms = V.bot_matches(ROOT / "state")
    if len(ms) < 8:
        pytest.skip("recorded matches not available")
    old = V.load_model(str(ROOT / "tools" / "opponent_round3_baseline.py"))
    new = V.load_model("clash_recorder.opponent")
    kb = cards.load()
    out = []
    for name, un, tl in ms:
        off = max(0.0, float(tl[0]["elixir"]) - 5.0) * 2.8
        out.append((name, V.replay(old, kb, un, off), V.replay(new, kb, un, off)))
    return out


def test_recorded_matches_old_estimator_overcounted(replays):
    """The problem this round fixes: the old model charged about twice what regeneration allowed."""
    b = sum(o["budget"] for _, o, _ in replays)
    assert sum(o["charged"] for _, o, _ in replays) > 1.7 * b
    assert sum(o["low_share"] for _, o, _ in replays) / len(replays) > 0.45     # "drained" more than half of every match


def test_recorded_matches_new_estimator_stays_within_regeneration(replays):
    """Plausible band: never more than the regeneration budget in any match, and clearly more than nothing in aggregate."""
    for name, _, n in replays:
        assert n["charged"] <= 1.1 * n["budget"], name
        assert n["bad"] == 0, name
    b = sum(n["budget"] for _, _, n in replays)
    c = sum(n["charged"] for _, _, n in replays)
    assert 0.45 * b <= c <= 0.95 * b                          # opponents spend most of what they get, some of it on spells we cannot see
    assert sum(n["low_share"] for _, _, n in replays) / len(replays) < 0.25
    assert sum(n["deploys"] for _, _, n in replays) < 0.6 * sum(o["deploys"] for _, o, _ in replays)
