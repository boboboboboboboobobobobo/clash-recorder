import json
from pathlib import Path

import pytest

from clash_recorder import cardstats, draft

DATA = Path(__file__).resolve().parent.parent / "data" / "draft.json"


def test_data_file_consistent_with_dataset():
    doc = json.loads(DATA.read_text(encoding="utf-8"))
    missing = [n for n in doc["cards"] if cardstats.card(n) is None and n not in doc["extra_cards"]]
    assert missing == []
    for rec in doc["cards"].values():
        assert 0 <= rec["tier"] <= 10
        assert all(s in doc["sources"] for s in rec["src"])
    for p in doc["pairs"]:
        assert p["a"] in doc["cards"] and p["b"] in doc["cards"] and p["src"] in doc["sources"]
    for k, v in doc["countered_by"].items():
        assert k in doc["cards"] and all(x in doc["cards"] for x in v)
    # extra costs are flagged as assumptions
    assert all(v["assumed"] for v in doc["extra_cards"].values())


def test_first_pick_prefers_win_condition():
    r = draft.choose_pick(["Hog Rider", "Fireball", "Skeletons"])
    assert r["pick"] == "Hog Rider"
    assert r["ranking"][0]["breakdown"]["win_condition"] > 0


def test_breakdown_sums_to_total():
    r = draft.choose_pick(["Knight", "Zap", "Sparky"], ["Hog Rider", "Fireball"])
    for row in r["ranking"]:
        assert row["total"] == pytest.approx(sum(row["breakdown"].values()), abs=0.01)


def test_late_pick_without_win_condition_forces_one():
    picked = ["Knight", "Zap", "Archers", "Mega Minion", "The Log", "Musketeer", "Valkyrie"]
    r = draft.choose_pick(["Fireball", "Battle Healer", "Electro Giant"], picked)
    assert r["pick"] == "Electro Giant"


def test_second_win_condition_not_overvalued():
    picked = ["Hog Rider", "Fireball"]
    r = draft.choose_pick(["Balloon", "Zap", "Knight"], picked)
    assert r["pick"] in ("Zap", "Knight")


def test_role_surplus_penalised():
    # already have two small spells: a third is a surplus
    picked = ["Hog Rider", "Zap", "The Log"]
    row = [x for x in draft.choose_pick(["Earthquake"], picked)["ranking"]][0]
    assert row["breakdown"]["roles"] < 0


def test_synergy_counts():
    r = draft.choose_pick(["Lumberjack"], ["Hog Rider"])
    assert r["ranking"][0]["breakdown"]["synergy"] > 0
    assert any("synergy" in n for n in r["ranking"][0]["notes"])


def test_expensive_deck_penalised():
    picked = ["Golem", "Lava Hound", "P.E.K.K.A", "Mega Knight"]
    cheap = draft.choose_pick(["Ice Spirit"], picked)["ranking"][0]
    pricey = draft.choose_pick(["Rocket"], picked)["ranking"][0]
    assert pricey["breakdown"]["elixir"] < cheap["breakdown"]["elixir"]
    assert pricey["breakdown"]["elixir"] < 0


def test_counter_to_opponent_picks():
    picked = ["Hog Rider", "Fireball"]
    without = draft.choose_pick(["Inferno Tower"], picked)["ranking"][0]["breakdown"]["counters"]
    with_opp = draft.choose_pick(["Inferno Tower"], picked, opponent_picks=["Golem"])["ranking"][0]
    assert with_opp["breakdown"]["counters"] > without
    assert any("Golem" in n for n in with_opp["notes"])


def test_win_condition_countered_by_opponent_penalised():
    base = draft.choose_pick(["Hog Rider"])["ranking"][0]["breakdown"]
    opp = draft.choose_pick(["Hog Rider"], opponent_picks=["Cannon", "Tesla"])["ranking"][0]["breakdown"]
    assert opp.get("countered_by_opponent", 0) < 0
    assert "countered_by_opponent" not in base


def test_partner_required():
    row = draft.choose_pick(["Graveyard"], ["Archers"])["ranking"][0]      # round 7: Knight/Valkyrie count as tank partners
    assert row["breakdown"]["needs_partner"] < 0
    row2 = draft.choose_pick(["Graveyard"], ["Poison"])["ranking"][0]
    assert "needs_partner" not in row2["breakdown"]


def test_unknown_and_excluded_cards_flagged_not_crashing():
    r = draft.choose_pick(["Totally Fake Card", "Mirror", "Archer Queen"])
    rows = {x["card"]: x for x in r["ranking"]}
    assert "unknown_card" in rows["Totally Fake Card"]["breakdown"]
    assert "excluded" in rows["Mirror"]["breakdown"]
    assert "excluded" in rows["Archer Queen"]["breakdown"]


def test_assumed_cost_card_works():
    i = draft.info("Void")
    assert i["cost"] == 3 and i["cost_assumed"]


def test_name_normalisation():
    assert draft.info("hog rider")["name"] == "Hog Rider"
    assert draft.info("The Log")["tier"] == draft.info("the log")["tier"]


def test_summary_and_warnings():
    s = draft.deck_summary(["Hog Rider", "Fireball", "Knight", "Zap", "Archers", "Cannon", "Skeletons", "Ice Spirit"])
    assert 2.5 < s["avg_elixir"] < 3.5 and s["warnings"] == []
    bad = draft.deck_summary(["Golem", "Lava Hound", "P.E.K.K.A", "Mega Knight", "Rocket"], total=5)
    assert any("average elixir" in w for w in bad["warnings"])


def test_empty_offer_raises():
    with pytest.raises(ValueError):
        draft.choose_pick([])


def test_explain_renders():
    text = draft.explain(draft.choose_pick(["Hog Rider", "Fireball", "Skeletons"]))
    assert text.count("\n") == 2 and text.startswith("*Hog Rider")


def test_full_draft_simulation_yields_legal_deck():
    """Greedy run over 8 fixed offers: ends with a win condition, a spell, 2+ air targets."""
    offers = [["Skeletons", "Hog Rider", "Fireball"], ["Knight", "Zap", "Battle Healer"],
              ["Musketeer", "Cannon", "Witch"], ["Mega Minion", "Arrows", "Tesla"],
              ["Ice Spirit", "Bats", "Void"], ["Poison", "Tombstone", "Wizard"],
              ["Fire Spirit", "Archers", "Valkyrie"], ["Lightning", "Goblins", "Electro Wizard"]]
    picked = []
    for o in offers:
        picked.append(draft.choose_pick(o, picked)["pick"])
    s = draft.deck_summary(picked)
    assert len(picked) == 8 and len(set(picked)) == 8
    assert s["roles"].get("win_condition", 0) >= 1 and s["roles"].get("air_target", 0) >= 2
    assert s["avg_elixir"] <= 4.2
