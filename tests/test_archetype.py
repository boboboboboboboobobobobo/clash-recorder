"""archetype.classify / advice_for: synthetic card lists, config sanity."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from clash_recorder import archetype as ar  # noqa: E402


def test_config_consistent():
    cfg = ar.load()
    names = set(cfg["archetypes"])
    for c, ws in cfg["weights"].items():
        assert set(ws) <= names, c
    for s in cfg["synergy"]:
        assert s["arch"] in names
    assert set(cfg["advice"]) == names
    for a, es in cfg["advice"].items():
        keys = [e["key"] for e in es]
        assert len(keys) == len(set(keys)) and es
        for e in es:
            assert e["do"].get("type") and e["text"]


def test_empty_and_thin_is_unknown():
    assert ar.classify([])["archetype"] == "unknown"
    assert ar.classify(["Knight"])["archetype"] == "unknown"
    assert ar.classify(["Knight"])["conf"] == 0.0


def test_basic_archetypes():
    assert ar.classify(["Golem", "Night Witch"])["archetype"] == "beatdown"
    assert ar.classify(["Hog Rider", "Musketeer", "Ice Spirit"])["archetype"] == "hog_cycle"
    assert ar.classify(["X-Bow", "Cannon"])["archetype"] == "siege"
    assert ar.classify(["Goblin Barrel", "Princess", "Goblin Gang"])["archetype"] == "log_bait"
    assert ar.classify(["Balloon", "Lumberjack"])["archetype"] == "air"
    assert ar.classify(["Miner", "Poison"])["archetype"] == "miner_control"
    assert ar.classify(["Graveyard", "Bowler"])["archetype"] == "splashyard"
    assert ar.classify(["P.E.K.K.A", "Battle Ram"])["archetype"] == "pekka_bridge_spam"
    assert ar.classify(["Royal Giant"])["archetype"] == "royal_giant"
    assert ar.classify(["Battle Ram", "Bandit"])["archetype"] == "bridge_spam"


def test_conf_grows_with_evidence_and_normalised_names():
    a = ar.classify(["Golem"])["conf"]
    b = ar.classify(["golem", "night witch", "Mega Knight"])["conf"]
    assert 0 < a < b <= 1
    assert ar.classify(["mini pekka"])["scores"]["bridge_spam"] == ar.classify(["Mini P.E.K.K.A"])["scores"]["bridge_spam"]


def test_order_and_duplicates_irrelevant():
    x = ar.classify(["Giant", "Wizard", "Giant"])
    y = ar.classify(["Wizard", "Giant"])
    assert x["archetype"] == y["archetype"] and x["conf"] == y["conf"]


def test_key_cards_and_result_shape():
    r = ar.classify(["Hog Rider", "Knight"])
    assert r["key_cards"][0] == "Hog Rider"
    for k in ("archetype", "conf", "key_cards", "advice"):
        assert k in r


def test_advice_context_conditions():
    cards = ["Golem", "Night Witch"]
    r = ar.classify(cards)
    assert "beatdown_punish_opposite" not in r["advice"]  # needs ctx
    assert "beatdown_save_dps" in r["advice"]
    got = ar.advice_for(r, {"enemy_tank_placed": "back"}, cards)
    assert "beatdown_punish_opposite" in [e["key"] for e in got]
    got = ar.advice_for(r, {"enemy_tank_placed": "front"}, cards)
    assert "beatdown_punish_opposite" not in [e["key"] for e in got]


def test_advice_unknown_empty():
    assert ar.advice_for(ar.classify([]), {}) == []


def test_siege_any_seen():
    r = ar.classify(["X-Bow"])
    assert "siege_tank_it" in r["advice"]


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
    print("ok")
