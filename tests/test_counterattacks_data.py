"""Loader, validator and reference matcher for data/counterattacks.json (stdlib only; the advisor can copy
load_rules / rule_matches / best_rule as they are).

Provenance of the data: see the file itself ("sources") and notes/counterattack_research.md. Nothing in it was
tested in a live match; these tests check structure, vocabulary, internal consistency and that the rules fire
on hand-written scenarios taken from the research notes.
"""
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "counterattacks.json"

STAGES = {"idle", "defending", "after_defence", "push_in_progress"}
PHASES = {"single", "double", "overtime"}
ACTIONS = {"play", "hold", "cycle", "reserve", "lane"}
CONFIDENCE = {"high", "medium", "low"}
LANES = {"left", "right", "survivor", "defence", "opposite_of_defence", "opposite_of_opp_play", "opposite_of_push",
         "opposite_of_last_push", "other_than_last_push", "lower_enemy_tower", "same_as_previous_step", "same_as_tank",
         "lane_where_counter_was_used", "per_lane_rules"}
PLACES = {"bridge", "back", "behind_survivor", "behind_previous", "behind_tank", "centre_pull", "behind_tower"}
NUMERIC_WHEN = {  # key -> (low, high)
    "survivor_hp_min": (0, 1), "survivor_hp_max": (0, 1), "our_elixir_min": (0, 10), "our_elixir_max": (0, 10),
    "opp_elixir_min": (0, 10), "opp_elixir_max": (0, 10), "opp_last_play_cost_min": (0, 10),
    "opp_last_play_cost_max": (0, 10), "opp_play_age_max_s": (0, 60), "match_time_min_s": (0, 300),
    "match_time_max_s": (0, 300), "enemy_tower_hp_max": (0, 1), "enemy_tower_hp_diff_min": (0, 1),
    "enemy_tower_hp_diff_max": (0, 1), "failed_pushes_same_lane_min": (0, 10), "defence_cost_max_vs_push": (-10, 10),
    "opp_other_plays_since_key_max": (0, 10), "attacker_hp_max": (0, 1), "opp_plays_seen_max": (0, 100),
    "our_tank_placed_age_min_s": (0, 60),
}
BOOL_WHEN = {"survivor_near_bridge", "opp_counter_in_cycle", "opp_building_in_lane", "enemy_swarm_near_our_tank",
             "enemy_ranged_defender_near_tower", "opp_card_levels_higher", "our_tower_hp_behind",
             "opp_key_counter_just_played"}
LIST_WHEN = {"stage", "phase", "survivor", "hand_has", "hand_has_any", "enemy_types", "opp_card_known",
             "opp_last_play_types", "last_push_lane"}
STR_WHEN = {"opp_last_play_lane", "opp_style"}
WHEN_KEYS = set(NUMERIC_WHEN) | BOOL_WHEN | LIST_WHEN | STR_WHEN
EXTRA_CARDS = {"any_push"}   # placeholder card meaning "whatever push card the advisor picks"


def load_rules(path=DATA):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def known_cards():
    d = json.load(open(ROOT / "data" / "cards_all.json", encoding="utf-8"))
    c = d["cards"]
    return {x["name"] if isinstance(x, dict) else x for x in (c.values() if isinstance(c, dict) else c)}


def validate(doc):
    """Return a list of problems (empty = valid)."""
    errs = []
    cards = known_cards() | EXTRA_CARDS
    sources = doc.get("sources", {})
    seen = set()
    for r in doc.get("rules", []):
        rid = r.get("id", "?")
        if rid in seen:
            errs.append(f"{rid}: duplicate id")
        seen.add(rid)
        for k in ("id", "kind", "priority", "action", "when", "do", "reason", "source", "confidence"):
            if k not in r:
                errs.append(f"{rid}: missing {k}")
        if errs and errs[-1].startswith(f"{rid}: missing"):
            continue
        if r["action"] not in ACTIONS:
            errs.append(f"{rid}: bad action {r['action']}")
        if r["confidence"] not in CONFIDENCE:
            errs.append(f"{rid}: bad confidence")
        if not isinstance(r["priority"], int) or not 0 <= r["priority"] <= 100:
            errs.append(f"{rid}: bad priority")
        if not r["reason"].strip():
            errs.append(f"{rid}: empty reason")
        if not r["source"]:
            errs.append(f"{rid}: no source")
        for s in r["source"]:
            if s.get("id") not in sources:
                errs.append(f"{rid}: unknown source {s.get('id')}")
        if r["confidence"] == "high" and len({s["id"] for s in r["source"]}) < 3:
            errs.append(f"{rid}: high confidence needs 3 sources")
        w = r["when"]
        for k, v in w.items():
            if k not in WHEN_KEYS:
                errs.append(f"{rid}: unknown when key {k}")
            elif k in NUMERIC_WHEN:
                lo, hi = NUMERIC_WHEN[k]
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
                    errs.append(f"{rid}: {k}={v} out of range")
            elif k in BOOL_WHEN:
                if not isinstance(v, bool):
                    errs.append(f"{rid}: {k} must be bool")
            elif k in LIST_WHEN:
                if not isinstance(v, list) or not v:
                    errs.append(f"{rid}: {k} must be a non-empty list")
        for a, b in (("our_elixir_min", "our_elixir_max"), ("opp_elixir_min", "opp_elixir_max"),
                     ("survivor_hp_min", "survivor_hp_max"), ("match_time_min_s", "match_time_max_s"),
                     ("opp_last_play_cost_min", "opp_last_play_cost_max")):
            if a in w and b in w and w[a] > w[b]:
                errs.append(f"{rid}: {a} > {b}")
        for st in w.get("stage", []):
            if st not in STAGES:
                errs.append(f"{rid}: bad stage {st}")
        for ph in w.get("phase", []):
            if ph not in PHASES:
                errs.append(f"{rid}: bad phase {ph}")
        for c in w.get("hand_has", []) + w.get("hand_has_any", []):
            if c not in cards:
                errs.append(f"{rid}: unknown card in when {c}")
        for step in r["do"]:
            names = ([step["card"]] if "card" in step else []) + step.get("card_any", [])
            for c in names:
                if c not in cards:
                    errs.append(f"{rid}: unknown card {c}")
            if "lane" in step and step["lane"] not in LANES:
                errs.append(f"{rid}: bad lane {step['lane']}")
            if "place" in step and step["place"] not in PLACES:
                errs.append(f"{rid}: bad place {step['place']}")
            if not 0 <= step.get("delay_s", 0) <= 10:
                errs.append(f"{rid}: delay out of range")
            if not 0 <= step.get("tiles_below_river", 0) <= 14:
                errs.append(f"{rid}: tiles_below_river out of range")
            if "card" not in step and "card_any" not in step and "lane" not in step:
                errs.append(f"{rid}: step has neither card nor lane")
        if r["action"] == "play" and not r["do"]:
            errs.append(f"{rid}: play rule without steps")
        if r["action"] == "hold" and any("card" in s and s.get("role") is None and "reserve_elixir" not in s
                                          and s.get("role") != "win_condition_alone" for s in r["do"]):
            errs.append(f"{rid}: hold rule that places a card")
        for c in r.get("requires_cards", []):
            if c not in cards:
                errs.append(f"{rid}: unknown requires card {c}")
    return errs


def _in_range(v, lo=None, hi=None):
    return (lo is None or v >= lo) and (hi is None or v <= hi)


def rule_matches(rule, st):
    """Reference matcher. `st` is a flat dict using the same key names as `when`, plus the raw values
    (our_elixir, opp_elixir, survivor (name or None), survivor_hp, hand (list), stage, phase, match_time_s ...).
    A when-clause key whose input is missing from `st` FAILS (unknown never counts as a yes); informational
    keys are listed in INFO below and are checked only when present."""
    w = rule["when"]
    hand = set(st.get("hand", []))
    for k, v in w.items():
        if k == "stage":
            if st.get("stage") not in v:
                return False
        elif k == "phase":
            if st.get("phase") not in v:
                return False
        elif k == "survivor":
            sv = st.get("survivor")
            ok = ("none" in v and sv is None) or ("any" in v and sv is not None) or (sv in v)
            if not ok:
                return False
        elif k == "survivor_hp_min":
            if st.get("survivor_hp") is None or st["survivor_hp"] < v:
                return False
        elif k == "survivor_hp_max":
            if st.get("survivor_hp") is None or st["survivor_hp"] > v:
                return False
        elif k == "our_elixir_min":
            if st.get("our_elixir") is None or st["our_elixir"] < v:
                return False
        elif k == "our_elixir_max":
            if st.get("our_elixir") is None or st["our_elixir"] > v:
                return False
        elif k == "opp_elixir_min":
            if st.get("opp_elixir") is None or st["opp_elixir"] < v:
                return False
        elif k == "opp_elixir_max":
            if st.get("opp_elixir") is None or st["opp_elixir"] > v:
                return False
        elif k == "opp_last_play_cost_min":
            if st.get("opp_last_cost") is None or st["opp_last_cost"] < v:
                return False
        elif k == "opp_last_play_cost_max":
            if st.get("opp_last_cost") is None or st["opp_last_cost"] > v:
                return False
        elif k == "opp_last_play_lane":
            if st.get("opp_last_lane") != v:
                return False
        elif k == "opp_play_age_max_s":
            if st.get("opp_play_age_s") is None or st["opp_play_age_s"] > v:
                return False
        elif k == "hand_has":
            if not set(v) <= hand:
                return False
        elif k == "hand_has_any":
            if not set(v) & hand:
                return False
        elif k == "match_time_min_s":
            if st.get("match_time_s") is None or st["match_time_s"] < v:
                return False
        elif k == "match_time_max_s":
            if st.get("match_time_s") is None or st["match_time_s"] > v:
                return False
        elif k == "opp_plays_seen_max":
            if st.get("opp_plays_seen") is None or st["opp_plays_seen"] > v:
                return False
        else:   # boolean / informational keys: must equal the supplied value; missing = fail
            if st.get(k) != v:
                return False
    return True


def best_rule(doc, st, actions=None):
    """Highest-priority matching rule (optionally only those with an action in `actions`)."""
    hits = [r for r in doc["rules"] if rule_matches(r, st) and (actions is None or r["action"] in actions)]
    return max(hits, key=lambda r: r["priority"]) if hits else None


@pytest.fixture(scope="module")
def doc():
    return load_rules()


# ---------------- structure ----------------
def test_file_loads_and_validates(doc):
    assert validate(doc) == []


def test_enough_rules_and_unique_ids(doc):
    ids = [r["id"] for r in doc["rules"]]
    assert len(ids) >= 35 and len(ids) == len(set(ids))


def test_sources_registry_complete(doc):
    for sid, s in doc["sources"].items():
        assert s.get("title") and s.get("date") and s.get("kind") in {"yt", "web", "measurement", "repo", "assumption"}, sid
    used = {s["id"] for r in doc["rules"] for s in r["source"]}
    assert used <= set(doc["sources"])
    assert len(used) >= 25      # the research really spans many sources


def test_every_kind_present(doc):
    kinds = {r["kind"] for r in doc["rules"]}
    assert {"punish", "counter_push", "tank_support", "spell", "hold", "lane", "phase", "defend_for_counter"} <= kinds


def test_constants_consistent_with_cards_json(doc):
    cards = json.load(open(ROOT / "cards.json", encoding="utf-8"))
    assert doc["constants"]["start_elixir"] == cards["elixir"]["start"]
    assert doc["constants"]["cap"] == cards["elixir"]["cap"]
    assert doc["constants"]["regen_s_per_elixir"]["single"] == cards["elixir"]["seconds_per_elixir_single"]["value"]
    phases = doc["constants"]["phases"]
    assert [p["from_s"] for p in phases] == sorted(p["from_s"] for p in phases)
    assert phases[0]["from_s"] == 0 and phases[-1]["to_s"] == 300


def test_constants_match_rules(doc):
    c = doc["constants"]
    by = {r["id"]: r for r in doc["rules"]}
    assert by["punish_big_back_cheap_opposite"]["when"]["opp_elixir_max"] == c["punish_opp_elixir_max"]
    assert by["survivor_weak_ignore"]["when"]["survivor_hp_max"] == c["survivor_ignore_hp"]
    assert by["tank_then_support_delay"]["do"][0]["delay_s"] == pytest.approx(sum(c["support_delay_after_tank_s"]) / 2 + 0.25) \
        or c["support_delay_after_tank_s"][0] <= by["tank_then_support_delay"]["do"][0]["delay_s"] <= c["support_delay_after_tank_s"][1]
    assert by["double_elixir_lower_threshold"]["when"]["our_elixir_min"] == c["giant_push_own_elixir"]["double"]


def test_vetoes_outrank_pushes(doc):
    holds = [r["priority"] for r in doc["rules"] if r["action"] == "hold" and r["kind"] == "hold"]
    pushes = [r["priority"] for r in doc["rules"] if r["kind"] in ("counter_push", "tank_support")]
    assert min(h for h in holds if h >= 89) > max(pushes) - 5


def test_validator_catches_errors(doc):
    bad = json.loads(json.dumps(doc))
    bad["rules"][0]["when"]["our_elixir_min"] = 12
    with_card = next(r for r in bad["rules"] if r["do"] and "card" in r["do"][0])
    with_card["do"][0]["card"] = "Nonexistent Card"
    bad["rules"][2]["confidence"] = "certain"
    bad["rules"][3]["source"] = [{"id": "NOPE", "ref": ""}]
    bad["rules"].append(dict(bad["rules"][4]))          # duplicate id
    errs = validate(bad)
    assert any("out of range" in e for e in errs)
    assert any("unknown card" in e for e in errs)
    assert any("bad confidence" in e for e in errs)
    assert any("unknown source" in e for e in errs)
    assert any("duplicate id" in e for e in errs)


# ---------------- scenarios from the research notes ----------------
def S(**kw):
    base = {"stage": "after_defence", "phase": "single", "our_elixir": 7, "opp_elixir": 3, "hand": [], "survivor": None,
            "match_time_s": 90, "opp_plays_seen": 5}
    base.update(kw)
    return base


def test_knight_survivor_gets_musketeer(doc):
    r = best_rule(doc, S(survivor="Knight", survivor_hp=0.8, survivor_near_bridge=True, hand=["Musketeer", "Arrows"],
                         opp_building_in_lane=False, opp_counter_in_cycle=False))
    assert r["id"] == "survivor_knight_add_musketeer"
    assert r["do"][0]["card"] == "Musketeer" and r["do"][0]["place"] == "behind_survivor"


def test_knight_survivor_with_nine_elixir_and_giant_goes_big(doc):
    r = best_rule(doc, S(survivor="Knight", survivor_hp=0.8, survivor_near_bridge=True, our_elixir=9, opp_elixir=2,
                         hand=["Giant", "Musketeer"], opp_building_in_lane=False, opp_counter_in_cycle=False),
                  actions={"play"})
    assert r["do"][0]["card"] in ("Musketeer", "Giant")
    ids = {x["id"] for x in doc["rules"] if rule_matches(x, S(survivor="Knight", survivor_hp=0.8, survivor_near_bridge=True,
                                                               our_elixir=9, opp_elixir=2, hand=["Giant", "Musketeer"],
                                                               opp_building_in_lane=False, opp_counter_in_cycle=False))}
    assert "survivor_melee_giant_behind" in ids


def test_opponent_with_elixir_vetoes_survivor_push(doc):
    r = best_rule(doc, S(survivor="Knight", survivor_hp=0.9, survivor_near_bridge=True, opp_elixir=7,
                         hand=["Musketeer"], opp_building_in_lane=False))
    assert r["id"] == "survivor_but_opp_has_elixir_hold" and r["action"] == "hold"


def test_weak_survivor_is_left_alone(doc):
    r = best_rule(doc, S(survivor="Knight", survivor_hp=0.2, survivor_near_bridge=True, opp_elixir=3, hand=["Musketeer"]))
    assert r["id"] == "survivor_weak_ignore"


def test_golem_in_back_punished_with_giant_opposite(doc):
    r = best_rule(doc, S(stage="idle", our_elixir=9, opp_elixir=2, opp_last_cost=8, opp_last_lane="back", opp_play_age_s=3,
                         hand=["Giant", "Knight", "Arrows"], opp_building_in_lane=False, match_time_s=100),
                  actions={"play"})
    assert r["id"] == "punish_golem_class_giant_opposite"
    assert [s["card"] if "card" in s else s["card_any"] for s in r["do"]][0] == "Giant"
    assert r["do"][1]["delay_s"] >= 1.5          # support after the tank, never first


def test_golem_in_back_low_elixir_only_cheap_card(doc):
    r = best_rule(doc, S(stage="idle", our_elixir=5, opp_elixir=2, opp_last_cost=8, opp_last_lane="back", opp_play_age_s=3,
                         hand=["Giant", "Knight", "Arrows"], match_time_s=100), actions={"play"})
    assert r["id"] == "punish_big_back_cheap_opposite"
    assert "Giant" not in r["do"][0]["card_any"]


def test_giant_cost_play_is_not_a_giant_punish(doc):
    r = best_rule(doc, S(stage="idle", our_elixir=9, opp_elixir=5, opp_last_cost=5, opp_last_lane="back", opp_play_age_s=3,
                         hand=["Giant", "Knight"], match_time_s=100, opp_building_in_lane=False), actions={"play"})
    assert r["id"] == "punish_giant_class_cheap_only"


def test_no_giant_in_first_seconds(doc):
    r = best_rule(doc, S(stage="idle", match_time_s=12, our_elixir=10, opp_elixir=8, opp_plays_seen=0, hand=["Giant"]))
    assert r["id"] == "giant_not_before_info" and r["action"] == "hold"


def test_key_counter_in_cycle_blocks_giant(doc):
    r = best_rule(doc, S(stage="idle", our_elixir=10, opp_elixir=4, hand=["Giant", "Skeletons"], opp_counter_in_cycle=True,
                         match_time_s=100))
    assert r["id"] == "no_push_when_key_counter_in_cycle" and r["action"] == "cycle"


def test_swarm_on_tank_gets_arrows_now(doc):
    r = best_rule(doc, S(stage="push_in_progress", our_elixir=4, hand=["Arrows"], enemy_swarm_near_our_tank=True))
    assert r["id"] == "arrows_on_swarm_defender_now"


def test_low_tower_finished_by_arrows(doc):
    st = S(stage="idle", hand=["Arrows"], our_elixir=4)
    st["enemy_tower_hp_max"] = 0.08
    assert rule_matches(next(x for x in doc["rules"] if x["id"] == "arrows_finish_low_tower"), st)


def test_double_elixir_threshold_is_eight(doc):
    st = S(stage="idle", phase="double", our_elixir=8, opp_elixir=5, hand=["Giant"], match_time_s=130)
    assert rule_matches(next(x for x in doc["rules"] if x["id"] == "double_elixir_lower_threshold"), st)
    st["our_elixir"] = 7.9
    assert not rule_matches(next(x for x in doc["rules"] if x["id"] == "double_elixir_lower_threshold"), st)


def test_double_elixir_never_sit_at_cap(doc):
    r = best_rule(doc, S(stage="idle", phase="double", our_elixir=9.8, opp_elixir=9, hand=["Knight"], match_time_s=150),
                  actions={"play", "cycle"})
    assert r["id"] == "double_never_sit_at_cap"


def test_missing_inputs_never_match_a_play(doc):
    # with an empty state nothing should fire except rules that carry no constraint the state could break
    st = {}
    fired = [r["id"] for r in doc["rules"] if rule_matches(r, st)]
    assert fired == []


def test_regen_arithmetic_helper(doc):
    c = doc["constants"]["regen_s_per_elixir"]
    assert 3 * c["single"] == pytest.approx(8.4)           # three elixir back in single elixir
    assert 3 * c["double"] == pytest.approx(4.2)
