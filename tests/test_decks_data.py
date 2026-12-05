"""Validators for data/decks.json and data/synergies.json (my research files, 2026-11-26)."""
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DECKS = json.loads((ROOT / "data/decks.json").read_text(encoding="utf-8"))
SYN = json.loads((ROOT / "data/synergies.json").read_text(encoding="utf-8"))
UNL = json.loads((ROOT / "data/unlocks.json").read_text(encoding="utf-8"))
CARDS = UNL["cards"]
LEVELS = json.loads((ROOT / "data/account_levels.json").read_text(encoding="utf-8"))["levels"]


def _all_decks():
    for a in DECKS["arenas"]:
        for d in a.get("listed_decks", []):
            yield a["arena"], d
        if "recommended" in a:
            yield a["arena"], a["recommended"]


def test_arena_cards_match_unlock_table():
    for a in DECKS["arenas"]:
        want = sorted(n for n, x in CARDS.items() if x["arena"] <= a["arena"])
        assert a["available_cards"] == want
        assert set(a["new_cards"]) <= set(a["available_cards"])
        assert all(CARDS[n]["arena"] == a["arena"] for n in a["new_cards"])


def test_arenas_are_contiguous_and_cumulative():
    nums = [a["arena"] for a in DECKS["arenas"]]
    assert nums == list(range(nums[0], nums[0] + len(nums)))
    for prev, cur in zip(DECKS["arenas"], DECKS["arenas"][1:]):
        assert set(prev["available_cards"]) <= set(cur["available_cards"])


def test_every_deck_has_eight_known_distinct_cards_and_correct_average():
    n = 0
    for arena, d in _all_decks():
        n += 1
        assert len(d["cards"]) == 8 and len(set(d["cards"])) == 8, d
        assert all(c in CARDS for c in d["cards"]), d
        assert d["avg_elixir"] == pytest.approx(sum(CARDS[c]["elixir"] for c in d["cards"]) / 8, abs=0.005)
        assert d["needs_arena"] == max(CARDS[c]["arena"] for c in d["cards"])
    assert n >= 20


def test_listed_decks_consistency_flag_is_computed_correctly():
    flagged = 0
    for a in DECKS["arenas"]:
        for d in a.get("listed_decks", []):
            assert d["consistent_with_unlock_table"] == (d["needs_arena"] <= a["arena"])
            flagged += not d["consistent_with_unlock_table"]
            assert abs(d["avg_elixir"] - d["avg_elixir_as_listed"]) <= 0.1, d["name"]
    assert flagged >= 1   # RoyaleTracker arena-5 Giant Witch / Hog Cycle contain arena-6 cards


def test_recommended_decks_use_only_available_cards_and_have_reasons():
    arenas_with = 0
    for a in DECKS["arenas"]:
        r = a.get("recommended")
        if not r:
            continue
        arenas_with += 1
        assert set(r["cards"]) <= set(a["available_cards"]), (a["arena"], set(r["cards"]) - set(a["available_cards"]))
        assert r["why"] and r["sources"] and r["confidence"]
        assert 2.8 <= r["avg_elixir"] <= 4.2
        assert sum(1 for c in r["cards"] if c in ("Giant", "Hog Rider", "Battle Ram", "Royal Giant")) <= 1
        assert any(CARDS[c]["type"] == "spell" for c in r["cards"])
    assert arenas_with == 8
    assert set(DECKS["_provenance"]["sources"]) >= {"RT", "PT", "U23", "ACC", "K"}


def test_current_recommendation_is_playable_with_owned_cards():
    a2 = next(a for a in DECKS["arenas"] if a["arena"] == 2)["recommended"]
    assert set(a2["cards"]) <= set(LEVELS), "arena-2 deck must contain only cards in data/account_levels.json"
    assert "Valkyrie" not in a2["cards"]   # no advise.py rule yet


def test_upgrade_costs_match_tables_and_counts():
    T = UNL["upgrade_tables"]
    for r in DECKS["upgrade_costs"]["cards"]:
        t = T[r["rarity"]]
        i = r["level"] - t["first_level"]
        assert r["next"]["cards"] == t["cards_to_next"][i] and r["next"]["gold"] == t["gold_to_next"][i]
        assert r["cards_short"] == max(0, r["next"]["cards"] - r["have"])
    sk = next(r for r in DECKS["upgrade_costs"]["cards"] if r["card"] == "Skeletons")
    assert sk["to_level_5"] == {"cards": 36, "gold": 225, "cards_short": 0}


# ------------------------------------------------------------------------------------------------ synergies


def test_synergy_pairs_have_valid_cards_weights_reasons_sources():
    srcs = set(SYN["_provenance"]["sources"])
    for p in SYN["pairs"]:
        assert p["a"] in CARDS and p["b"] in CARDS and p["a"] != p["b"], p
        assert -1.0 <= p["weight"] <= 1.0
        assert len(p["reason"]) > 30 and p["sources"] and set(p["sources"]) <= srcs, p
        assert p["confidence"] in ("high", "medium", "low")
    keys = [frozenset((p["a"], p["b"])) for p in SYN["pairs"]]
    assert len(keys) == len(set(keys)), "duplicate pair"
    assert any({p["a"], p["b"]} == {"Giant", "Musketeer"} and p["weight"] > 0.8 for p in SYN["pairs"])
    assert any({p["a"], p["b"]} == {"Fireball", "Hog Rider"} for p in SYN["pairs"])


def test_triples_antisynergies_counters():
    srcs = set(SYN["_provenance"]["sources"])
    for grp in ("triples", "bait_packages", "anti_synergies"):
        for t in SYN[grp]:
            assert len(t["cards"]) >= 2 and all(c in CARDS for c in t["cards"]), t
            assert -1.0 <= t["weight"] <= 1.0 and t["reason"] and set(t["sources"]) <= srcs
    assert all(t["weight"] < 0 for t in SYN["anti_synergies"])
    seen = set()
    for c in SYN["counters"]:
        assert c["card"] in CARDS and c["card"] not in seen
        seen.add(c["card"])
        assert c["hard_countered_by"] and set(c["sources"]) <= srcs
    assert {"Giant", "Hog Rider", "Skeletons"} <= seen


# Generic category / fallback-order constants in advise.py: naming a card there (round 8: a cheap swarm does no damage to a tank; round 9: the order of
# blind defenders when a tower melts and the attacker is unseen) is not a card-specific rule, and draft.py must not rate such a card as a 'base' card
# the advisor plays well. has_card_rule False stays right for Mega Minion / Skeleton Army / Ice Spirit (improver cycle 5).
GENERIC_LIST_CONSTANTS = ("NO_DAMAGE_VS_TANK", "R9_BLIND_ORDER", "R13_SWARM_TYPES", "R13_SPLASH", "R13_SOAKERS", "R13_NO_SURVIVOR")   # round 13: category lists (improver cycle 7)


def test_advisor_coverage_agrees_with_advise_py_for_valkyrie_and_giant():
    text = (ROOT / "advise.py").read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if not ln.startswith(GENERIC_LIST_CONSTANTS)]
    cov = SYN["advisor_rule_coverage"]
    for name, row in cov.items():
        if name.startswith("_"):
            continue
        assert name in CARDS
        n = sum(1 for ln in lines if '"%s"' % name in ln or "'%s'" % name in ln)
        if row["has_card_rule"] is False:
            assert n == 0, "%s is now named in advise.py: update synergies.json" % name
        elif row["has_card_rule"] is True:
            assert n >= 1, name
