"""Tests for clash_recorder.cardstats against the real dataset data/cards_all.json
(RoyaleAPI/cr-api-data, 2023-10-18).  Only things the data shows are asserted."""
import json
from clash_recorder import cardstats as cs

OBSERVED = {"Knight": 3, "Archers": 3, "Arrows": 3, "Minions": 3, "Spear Goblins": 2,
            "Musketeer": 4, "Mini P.E.K.K.A": 4, "Giant": 5, "Skeletons": 1,
            "Fireball": 4, "Goblin Cage": 4}


def test_observed_costs_match_dataset():
    for name, v in OBSERVED.items():
        assert cs.cost(name) == v, name


def test_dataset_provenance_and_owned_flags():
    doc = cs.load()
    assert doc["source_date"] == "2023-10-18" and "cr-api-data" in doc["source_url"]
    assert all(c["source"] and c["source_date"] for c in doc["cards"])
    owned = {c["name"] for c in doc["cards"] if c["owned"]}
    assert owned == set(OBSERVED)
    assert len(doc["cards"]) >= 100


def test_name_lookup_tolerant():
    assert cs.cost("mini pekka") == 4
    assert cs.cost("Mini P.E.K.K.A") == 4
    assert cs.cost("archer") == 3
    assert cs.cost("No Such Card") is None


def test_known_values_level_11():
    assert cs.hp("Knight", 11) == 1766
    assert cs.damage("Knight", 11) == 202
    assert cs.damage("Fireball", 11) == 689


def test_levels_below_first_level_are_none():
    assert cs.hp("Giant", 1) is None  # rare cards start at level 3
    assert cs.hp("Giant", 3) is not None
    assert cs.hp("Knight", 1) is not None


def test_mini_pekka_outdamages_knight_per_second():
    for lv in (3, 5, 9, 11):
        assert cs.dps("Mini P.E.K.K.A", lv) > cs.dps("Knight", lv)


def test_targets():
    assert cs.targets_air("Archers") is True
    assert cs.targets_air("Knight") is False
    assert cs.targets_air("Mini P.E.K.K.A") is False
    assert cs.targets_air("Minions") is True
    assert cs.targets_buildings_only("Giant") is True
    assert cs.is_flying("Minions") is True and cs.is_flying("Knight") is False
    assert cs.targets_air("Arrows") is True  # projectile aoe_to_air in the data
    assert cs.is_building("Goblin Cage") is True


def test_arrows_building_targeting_not_in_data():
    # the dataset has no field saying whether Arrows hit buildings, so we expose none
    assert not hasattr(cs, "arrows_hits_buildings")
    assert "buildings" not in json.dumps(cs.card("Arrows")["spell"])


def test_splash():
    assert cs.is_splash("Fireball") is True
    assert cs.is_splash("Arrows") is True
    assert cs.is_splash("Knight") is False
    assert cs.is_splash("Valkyrie") is True


def test_goblin_cage_has_no_damage_so_none():
    assert cs.dps("Goblin Cage", 5) is None
    assert cs.hp("Goblin Cage", 5) == 423
    assert cs.can_hit("Goblin Cage", "Knight") is None


def test_missing_returns_none():
    assert cs.hp("Knight", 99) is None
    assert cs.dps("Nothing", 5) is None
    assert cs.time_to_kill("Knight", "Minions", 5, 5) is None  # Knight cannot hit air


def test_group_values():
    assert cs.count("Archers") == 2 and cs.count("Minions") == 3
    assert cs.group_hp("Minions", 5) == 3 * cs.hp("Minions", 5)
    assert cs.group_dps("Archers", 5) == 2 * cs.dps("Archers", 5)


def test_time_to_kill_sane():
    t = cs.time_to_kill("Mini P.E.K.K.A", "Knight", 5, 5)
    assert t is not None
    # hand check: ceil-free estimate hp/dps
    approx = cs.hp("Knight", 5) / cs.dps("Mini P.E.K.K.A", 5)
    assert abs(t - approx) < 0.1
    assert cs.time_to_kill("Giant", "Knight", 5, 5) is None  # Giant only hits buildings


def test_elixir_efficiency_structure_and_spell():
    r = cs.elixir_efficiency("Mini P.E.K.K.A", "Knight", 5, 5)
    assert r["we_win"] is True and r["value_per_elixir"] == 3 * (1 - r["their_hp_left"]) / 4
    assert "assumptions" in r
    a = cs.elixir_efficiency("Arrows", "Skeletons", 5, 5)  # arrows kill 3 skeletons
    assert a["we_win"] is True and a["value_per_elixir"] == 1 / 3
    assert cs.elixir_efficiency("Knight", "Goblin Cage", 5, 5) is None  # cage has no damage data


def test_answers_ranking_vs_minions():
    hand = ["Knight", "Mini P.E.K.K.A", "Musketeer", "Archers", "Fireball", "Giant", "Goblin Cage"]
    out = cs.answers("Minions", hand, 10, 5, enemy_level=5)
    names = [n for n, _, _ in out]
    assert set(names) == set(hand)
    vals = [v for _, v, _ in out if v is not None]
    assert vals == sorted(vals, reverse=True)
    pos = {n: i for i, n in enumerate(names)}
    # ground-only cards cannot hit Minions (air) and rank below those that can
    assert pos["Musketeer"] < pos["Knight"] and pos["Archers"] < pos["Mini P.E.K.K.A"]
    assert all(isinstance(r, str) and r for _, _, r in out)


def test_answers_respects_elixir_and_unknown_level():
    out = dict((n, (v, r)) for n, v, r in cs.answers("Knight", ["Giant", "Archers"], 3, 5, enemy_level=5))
    assert out["Giant"][0] is None and "costs 5" in out["Giant"][1]
    out2 = cs.answers("Knight", ["Archers"], 5, {}, enemy_level=5)
    assert out2[0][1] is None and "level" in out2[0][2]
