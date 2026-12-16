"""Tests for clash_recorder.deckbuilder and tools/build_deck.py on the real account files."""
import json
import sys
from math import comb
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from clash_recorder import collection as col  # noqa: E402
from clash_recorder import deckbuilder as db  # noqa: E402
import build_deck  # noqa: E402

CURRENT = ["Knight", "Archers", "Minions", "Arrows", "Spear Goblins", "Giant", "Musketeer", "Mini P.E.K.K.A"]


# the account of 2026-11-26, which the expected numbers below belong to (data/account_levels.json changes with every scan)
LEVELS = {"Knight": 4, "Archers": 5, "Minions": 3, "Arrows": 1, "Spear Goblins": 4, "Giant": 3, "Musketeer": 4, "Mini P.E.K.K.A": 5, "Skeletons": 1, "Fireball": 3, "Goblin Cage": 5}


@pytest.fixture(scope="module")
def levels():
    return dict(LEVELS)


@pytest.fixture(scope="module")
def advisor():
    return db.advisor_knowledge()


def test_account_state_table_is_the_current_deck():
    assert build_deck.deck_from_account_state() == CURRENT


def test_profiles_roles_and_level_factor():
    g = db.profile("Giant", 3, 4)
    assert g["win_condition"] and g["tank"] and not g["air_answer"] and g["ground_answer"]
    assert db.profile("Minions", 3, 4)["air_answer"]
    cage = db.profile("Goblin Cage", 5, 4)
    assert cage["building"] and not cage["ground_answer"]
    assert db.profile("Arrows", 1, 4)["spell"] and db.profile("Arrows", 1, 4)["lf"] < 0.8
    assert db.profile("Mini P.E.K.K.A", 5, 4)["tank_killer"]
    assert db.profile("Not A Card", 3, 4) is None
    assert 1.07 < db.level_factor("Knight", 5, 4)[0] < 1.13      # about +10% per level in the data
    assert db.level_factor("Knight", 4, 4)[0] == 1.0


def test_current_deck_score_is_the_sum_of_its_parts(levels, advisor):
    r = db.score_deck(CURRENT, levels, 4, advisor, True)
    assert r["violations"] == [] and abs(r["avg_elixir"] - 3.375) < 1e-9
    assert abs(sum(v for _, v, _ in r["parts"]) - r["total"]) < 1e-9
    text = db.format_score(r, "x")
    assert "strength: Giant" in text and "TOTAL" in text


def test_wrong_size_deck_is_refused(levels, advisor):
    assert db.score_deck(CURRENT[:7], levels, 4, advisor)["total"] <= -1000


def test_elixir_violation_marks_deck_unusable():
    lv = {n: 4 for n in ["Skeletons", "Spear Goblins", "Ice Spirit", "Fire Spirit", "Zap", "Bats", "Goblins",
                         "Bomber"]}
    r = db.score_deck(sorted(lv), lv, 4, None, False)
    assert r["violations"] and r["total"] < -900


def test_best_deck_is_valid_and_not_worse_than_current(levels, advisor):
    ranked = db.best_decks(db.with_assumed(levels)[0], 4, advisor, top=1000)
    full, _ = db.with_assumed(levels)
    assert len(ranked) == comb(len(full), 8)         # exhaustive over the 11 owned cards + assumed Valkyrie
    best = ranked[0]
    names = [p["name"] for p in best["cards"]]
    assert len(set(names)) == 8 and set(names) <= set(levels)
    assert names.count("Giant") == 1 and sum(p["win_condition"] for p in best["cards"]) == 1
    assert set(names) <= set(full)
    assert 3.0 <= best["avg_elixir"] <= 4.2 and not best["violations"]
    cur = db.score_deck(CURRENT, levels, 4, advisor, True)
    assert best["total"] >= cur["total"]
    assert db.best_decks(levels, 4, advisor, top=1)[0]["total"] == best["total"]       # deterministic
    d = db.compare(cur, best)
    assert set(d["out"]).isdisjoint(d["in"]) and d["score_delta"] >= 0


def test_too_few_cards_gives_no_deck():
    assert db.best_decks({"Knight": 4, "Giant": 3}, 4) == []


def test_hill_climb_path_returns_a_valid_deck(levels, advisor, monkeypatch):
    monkeypatch.setattr(db, "MAX_COMBOS", 10)        # force the non-exhaustive branch
    ranked = db.best_decks(levels, 4, advisor, top=3)
    assert ranked and len(ranked[0]["cards"]) == 8 and not ranked[0]["violations"]


def test_advisor_knowledge_reads_advise_py(advisor):
    assert "Giant" in advisor["push_cards"]
    assert "Goblin Cage" in advisor["lists"]["NO_PULL_CARDS"] and "Musketeer" in advisor["lists"]["RANGED"]
    assert advisor["refs"]["Giant"] >= 5
    assert "Sparky" not in advisor["refs"]            # a card advise.py never names has no rules


def test_advisor_knowledge_on_a_tiny_file(tmp_path):
    f = tmp_path / "adv.py"
    f.write_text('RANGED = ("Archers",)\nif "Hog Rider" in avail:\n    push()\n', encoding="utf-8")
    k = db.advisor_knowledge(f)
    assert k["push_cards"] == ["Hog Rider"] and k["lists"] == {"RANGED": ["Archers"]}


def test_unsupported_win_condition_is_penalised(levels, advisor):
    lv = dict(levels)
    lv["Hog Rider"] = 4
    fake = {"refs": advisor["refs"], "push_cards": ["Giant"]}
    r = db.score_deck(["Hog Rider", "Knight", "Archers", "Arrows", "Spear Goblins", "Musketeer", "Mini P.E.K.K.A",
                       "Skeletons"], lv, 4, fake, False)
    assert any("advisor cannot push" in label for label, _, _ in r["parts"])


def test_plan_spends_stock_and_gold(levels):
    plan = db.plan_upgrades(CURRENT, levels, {"Giant": 6}, 100, 4)
    assert [s["card"] for s in plan["steps"]] == ["Giant"]       # 50 gold + 2 cards; next costs 150 gold / 4 cards
    assert plan["gold_spent"] == 50 and plan["gold_left"] == 50
    assert plan["steps"][0]["from"] == 3 and plan["steps"][0]["to"] == 4
    assert any(b["card"] == "Giant" and "costs 150 gold" in b["why"] for b in plan["blocked"])


def test_plan_orders_by_value_per_gold(levels):
    have = {"Giant": 100, "Knight": 100, "Arrows": 100}
    plan = db.plan_upgrades(CURRENT, levels, have, 100000, 4, max_steps=3)
    assert plan["steps"][0]["card"] == "Arrows"                  # level 1 card, 5 gold: biggest relative gain
    assert len(plan["steps"]) == 3


def test_plan_unknown_stock_needs_assumption(levels):
    assert db.plan_upgrades(CURRENT, levels, {}, 5000, 4)["steps"] == []
    assumed = db.plan_upgrades(CURRENT, levels, {}, 60, 4, assume_cards_ok=True)
    assert assumed["steps"] and assumed["gold_spent"] <= 60


def test_plan_without_gold_waits(levels):
    plan = db.plan_upgrades(CURRENT, levels, {"Giant": 6}, 0, 4)
    assert plan["steps"] == [] and any("gold" in b["why"] for b in plan["blocked"])


def test_account_counts_file_is_consistent_with_the_tables():
    doc = json.loads((ROOT / "data" / "account_counts.json").read_text(encoding="utf-8"))
    lv = LEVELS
    assert doc["have"]["Knight"] == 17 and col.upgrade_step("Knight", lv["Knight"])["need"] == 20
    assert set(doc["have"]) == set(lv)
    cage = col.upgrade_step("Goblin Cage", 3)["need"] + col.upgrade_step("Goblin Cage", 4)["need"]
    assert doc["have"]["Goblin Cage"] == 6 - cage                # the derived stock


def test_cli_prints_all_sections(capsys):
    assert build_deck.main(["--top", "3", "--no-write"]) == 0
    out = capsys.readouterr().out
    for s in ("What advise.py knows", "CURRENT DECK", "PROPOSED DECK", "UPGRADE PLAN for the proposed deck",
              "RUNNERS-UP"):
        assert s in out


def test_cli_json_and_bad_current(capsys):
    assert build_deck.main(["--json", "--gold", "0", "--no-write"]) == 0
    assert build_deck.main(["--current", "Knight,Princess"]) == 2


def test_valkyrie_is_assumed_level_3_and_flagged(levels):
    full, notes = db.with_assumed(levels)
    assert full["Valkyrie"] == 3 and "Valkyrie" not in levels and "assumed level 3" in notes[0]
    assert db.with_assumed({"Valkyrie": 5})[0]["Valkyrie"] == 5 and db.with_assumed({"Valkyrie": 5})[1] == []
    v = db.profile("Valkyrie", 3, 4)
    assert v["splash_answer"] and not v["air_answer"] and v["ground_answer"]


def test_current_deck_comes_from_the_newest_matches():
    old, new = list("abcdefgh"), list("abcdefgi")
    ms = [{"ours": old}] * 20 + [{"ours": new}] * 9 + [{"ours": new[:7]}] * 3
    assert sorted(build_deck.deck_from_matches(ms)) == new
    assert build_deck.deck_from_matches([{"ours": old[:5]}]) == []


def test_cards_missing_from_cards_json_still_score():
    assert db.profile("Battle Ram", 7, 8)["win_condition"] and db.kb()["Goblin Hut"]["kind"] == "building"


def test_only_a_proven_deck_replaces_the_current_one(tmp_path):
    cur = ["Arrows", "Battle Ram", "Cannon", "Knight", "Mini P.E.K.K.A", "Skeleton Dragons", "Valkyrie", "P.E.K.K.A"]
    new = cur[:7] + ["Hog Rider"]
    lv = {c: 7 for c in cur + new}
    f = tmp_path / "sim.json"

    def propose(gained, lost, current=cur):
        f.write_text(json.dumps({"current": cur, "levels": lv, "decks": [
            {"deck": cur, "wins": 100, "n": 153, "gained": 0, "lost": 0},
            {"deck": new, "wins": 100 + gained - lost, "n": 153, "gained": gained, "lost": lost}]}), encoding="utf-8")
        return [c["card"] for c in build_deck.tested_proposal(lv, current, {}, f)["deck"]]
    assert propose(30, 10) == new                        # 20 more wins: beyond luck (1.64 * sqrt(40) = 10.4)
    assert propose(22, 18) == cur                        # 4 more wins: not proven
    assert propose(30, 10, new) == new                   # the test was made for another current deck: ignored


def test_hard_constraints_are_violations(levels, advisor):
    full, _ = db.with_assumed(levels)
    no_spell = ["Knight", "Archers", "Minions", "Spear Goblins", "Giant", "Musketeer", "Mini P.E.K.K.A", "Valkyrie"]
    r = db.score_deck(no_spell, full, 4, advisor)
    assert any("spell" in v for v in r["violations"]) and r["total"] < -900
    no_air = ["Knight", "Valkyrie", "Arrows", "Skeletons", "Giant", "Mini P.E.K.K.A", "Goblin Cage", "Fireball"]
    assert any("air" in v for v in db.score_deck(no_air, full, 4, advisor)["violations"])
    two_wins = CURRENT[:6] + ["Hog Rider", "Fireball"]
    lv = dict(full, **{"Hog Rider": 4})
    assert any("win condition" in v for v in db.score_deck(two_wins, lv, 4, advisor)["violations"])


def test_rank_upgrades_is_pure_and_handles_partial_counts(levels):
    full, _ = db.with_assumed(levels)
    before = dict(full)
    rows = db.rank_upgrades(CURRENT, full, {"Giant": 6, "Knight": 100}, 100, 4)
    assert full == before and len(rows) == 8
    assert [r["rank"] for r in rows] == list(range(1, 9))
    by = {r["card"]: r for r in rows}
    assert by["Giant"]["status"] == "ready" and by["Giant"]["gold"] == 50
    assert by["Knight"]["status"] == "need_gold"           # 100 cards but 150 gold > 100
    assert by["Arrows"]["status"] == "unknown_cards"       # not in counts
    assert rows[0]["card"] == "Giant"                      # the only ready row comes first
    assert db.rank_upgrades(CURRENT, full, None, None, 4)[0]["status"] == "unknown_cards"
    full_ready = db.rank_upgrades(CURRENT, full, {n: 999 for n in CURRENT}, 10**6, 4)
    vals = [r["value_per_1000_gold"] for r in full_ready]
    assert vals == sorted(vals, reverse=True) and full_ready[0]["card"] == "Arrows"


def test_proposal_json_and_last_line(tmp_path, capsys):
    out = tmp_path / "p.json"
    assert build_deck.main(["--out", str(out), "--rules"]) == 0      # the hand-written score; the default is now the deck brain
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[-1].startswith("DECK: ") and "avg elixir" in lines[-1]
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert len(doc["deck"]) == 8 and 3.0 <= doc["avg_elixir"] <= 4.2
    assert doc["upgrade_order"] and set(doc) >= {"why", "caveats", "runners_up"}
