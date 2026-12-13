"""tests for data/cards_knowledge/interactions.json (built by tools/build_interactions.py, checked by tools/check_interactions.py)."""
import copy
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import check_interactions as CI  # noqa: E402

DATA = json.loads(CI.OUT.read_text(encoding="utf-8"))
CARDS = DATA["cards"]
FACTS = CI.load_facts()


def test_file_validates():
    assert CI.validate() == []


def test_every_card_present_exactly():
    assert set(CARDS) == set(FACTS) and len(CARDS) == 125


def test_every_entry_has_source_and_confidence():
    ents = []
    CI._walk_entries(CARDS, "", ents)
    assert len(ents) > 1000
    assert all(e["source"] in CI.SOURCES and e["confidence"] in CI.CONFS for _, e in ents)
    assert {e["source"] for _, e in ents} == CI.SOURCES


def test_log_kills_goblin_gang_by_hand():
    # Log 290 vs Goblin Gang 202 hp per goblin (card_facts level 11)
    assert FACTS["The Log"]["dmg"] >= FACTS["Goblin Gang"]["hp"]
    assert "The Log" in {e["card"] for e in CARDS["Goblin Gang"]["one_shot_by"]}
    assert "Goblin Gang" in {e["card"] for e in CARDS["The Log"]["one_shots"]}


def test_log_does_not_hit_air():
    assert "The Log" not in {e["card"] for e in CARDS["Minions"]["one_shot_by"] + CARDS["Minions"]["survives"]}


def test_fireball_plus_tower_kills_musketeer():
    m, f = FACTS["Musketeer"], FACTS["Fireball"]
    assert f["dmg"] < m["hp"] <= f["dmg"] + CI.TOWER_HIT_DMG       # Fireball alone leaves her alive, one tower hit finishes
    row = [e for e in CARDS["Musketeer"]["spell_plus_tower"] if e["card"] == "Fireball"]
    assert row and row[0]["tower_hits"] == 1
    assert "Fireball" in {e["card"] for e in CARDS["Musketeer"]["survives"]}


def test_shield_counts_toward_one_shot():
    # Guards: 81 hp + 256 shield = 337 > Zap 192, so Zap must not one-shot them; Arrows (366) does
    one = {e["card"] for e in CARDS["Guards"]["one_shot_by"]}
    assert "Zap" not in one and "Arrows" in one


def test_trade_sign_convention():
    e = [x for x in CARDS["Goblin Gang"]["one_shot_by"] if x["card"] == "The Log"][0]
    assert e["trade_elixir"] == FACTS["Goblin Gang"]["cost"] - FACTS["The Log"]["cost"] == 1.0


def test_building_targeters_have_pull_entry():
    for n, c in FACTS.items():
        if c["targets"] == "buildings":
            assert any(e.get("kind") == "building_targeter" for e in CARDS[n]["distraction"]), n


def test_free_hits_musketeer_vs_giant():
    r = [e for e in CARDS["Musketeer"]["free_hits"] if e["card"] == "Giant"][0]
    assert r["gap_tiles"] == FACTS["Musketeer"]["range"] - FACTS["Giant"]["range"]
    assert r["free_hits"] >= 2


def test_tampering_is_detected():
    bad = copy.deepcopy(DATA)
    bad["cards"]["Goblin Gang"]["one_shot_by"] = []
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "x.json"
        p.write_text(json.dumps(bad), encoding="utf-8")
        assert any("does not reproduce" in e for e in CI.validate(p))


def test_unknown_card_reference_is_detected():
    bad = copy.deepcopy(DATA)
    bad["cards"]["Knight"]["synergies"].append({"card": "Nonexistent Card", "source": "general knowledge", "confidence": "low"})
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "x.json"
        p.write_text(json.dumps(bad), encoding="utf-8")
        assert any("does not exist" in e for e in CI.validate(p))


def test_missing_card_is_detected():
    bad = copy.deepcopy(DATA)
    del bad["cards"]["Zap"]
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "x.json"
        p.write_text(json.dumps(bad), encoding="utf-8")
        assert any("card missing: Zap" in e for e in CI.validate(p))
