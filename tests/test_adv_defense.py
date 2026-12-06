"""adv_defense: fast chargers answered when seen, one cheap card per decision against bridge spam (synthetic states, like test_live_1204)."""
import advise
import adv_defense as D
from tests.test_cardlogic import KB

WIN = {"left": 0, "top": 0, "width": 524, "height": 868}
HOLD = {"action": "hold", "why": "no threat, elixir 6.0; save for a push or an answer"}


def _st(t, hand, enemies, elixir=6.0, friendly=(), towers=None):
    return {"status": "ok", "in_match": True, "match": 1, "t": t, "elixir": elixir, "window": WIN,
            "towers": towers or {"your_left": 1.0, "your_right": 1.0},
            "hand": [{"slot": i, "state": "empty"} if h is None else {"slot": i, "state": "card", "card": h, "cost": (KB["cards"].get(h) or {}).get("cost")}
                     for i, h in enumerate(hand)],
            "enemy_units": list(enemies), "friendly_units": list(friendly)}


def _ram(y=304.0, x=170.0, age=0.5, tid=7, typ="Battle Ram", **kw):
    return {"team": "enemy", "x": x, "y": y, "type": typ, "stale": False, "track_id": tid, "age_s": age, **kw}


def _play(card, lane, y, cost, why="x", slot=0):
    return {"action": "play", "plan": [{"action": "play", "slot": slot, "card": card, "cost": cost, "lane": lane, "to_ref": [170 if lane == "left" else 412, y], "why": why}]}


def test_ram_at_the_bridge_is_answered_at_once_with_the_killer_in_front_of_it():
    mem = {}
    out = D.apply(_st(10.0, ["Knight", "Mini P.E.K.K.A", "Bomber", "Arrows"], [_ram()]), KB, 1.0, mem, dict(HOLD))
    assert out["action"] == "play" and out["card"] == "Mini P.E.K.K.A" and out["lane"] == "left" and out["advdef"] == "fast"
    x, y = out["plan"][0]["to_ref"]
    assert x == advise.LANE_X["left"] and advise.BRIDGE_ROW_Y - 1 <= y <= 440          # at the bridge exit, not beside the tower
    a = mem["answers"][-1]
    assert a["lane"] == "left" and a["cost"] == 4 and a["cards"] == ["Mini P.E.K.K.A"] and a["t"] == 10.0 and {"x", "y", "n"} <= set(a)


def test_one_card_per_ram_and_the_lane_budget_is_respected():
    mem = {}
    st = _st(10.0, ["Knight", "Mini P.E.K.K.A", "Bomber", "Arrows"], [_ram()])
    assert D.apply(st, KB, 1.0, mem, dict(HOLD))["action"] == "play"
    st2 = _st(10.6, ["Knight", None, "Bomber", "Arrows"], [_ram(y=312.0, age=1.1)], elixir=5.0)
    assert D.apply(st2, KB, 1.0, mem, dict(HOLD))["action"] == "hold"                  # the card is landing
    mine = [{"team": "friendly", "x": 170, "y": 425, "type": None, "stale": False, "track_id": 90}]
    st3 = _st(14.0, ["Knight", None, "Bomber", "Arrows"], [_ram(y=380.0, age=4.5, tid=8)], elixir=6.0, friendly=mine)
    assert D.apply(st3, KB, 1.0, mem, dict(HOLD))["action"] == "hold"                  # 4 elixir already given to a 4 elixir attack (round 29)


def test_cheapest_card_that_kills_in_time_and_troops_before_the_building_for_a_ram():
    cands = D.hand_cards(_st(1.0, ["Knight", "Mini P.E.K.K.A", "Cannon", "Bomber"], []), KB, 10.0)
    lead = advise.DRAG_LATENCY_S + D.DEPLOY_S
    c, share = D.choose_counter(cands, _ram(), lead)
    assert c["name"] == "Mini P.E.K.K.A" and share >= 1.0
    c, _ = D.choose_counter([k for k in cands if k["name"] != "Mini P.E.K.K.A"], _ram(), lead)
    assert c["name"] == "Cannon"                                                       # the only other card that deals its hit points in time
    c, _ = D.choose_counter(cands, _ram(typ="Hog Rider"), lead)
    assert c["name"] == "Cannon"                                                       # other building-targeters: the building first
    close = _ram(y=440.0, age=6.0)
    c, share = D.choose_counter([k for k in cands if k["name"] in ("Knight", "Bomber")], close, lead) or (None, 0.0)
    assert c is None and share == 0.0                                                  # too late for a small card: the other rules decide


def test_no_card_when_nothing_affordable_or_not_a_charger_or_walking_away():
    assert D.apply(_st(5.0, ["Knight", "Mini P.E.K.K.A", "Bomber", "Arrows"], [_ram()], elixir=1.5), KB, 1.0, {}, dict(HOLD))["action"] == "hold"
    assert D.apply(_st(5.0, ["Knight", "Mini P.E.K.K.A", "Bomber", "Arrows"], [_ram(typ="Giant")]), KB, 1.0, {}, dict(HOLD))["action"] == "hold"
    assert D.apply(_st(5.0, ["Knight", "Mini P.E.K.K.A", "Bomber", "Arrows"], [_ram(typ=None)]), KB, 1.0, {}, dict(HOLD))["action"] == "hold"
    assert D.apply(_st(5.0, ["Knight", "Mini P.E.K.K.A", "Bomber", "Arrows"], [_ram(y=200.0)]), KB, 1.0, {}, dict(HOLD))["action"] == "hold"
    assert D.apply(_st(5.0, ["Knight", "Mini P.E.K.K.A", "Bomber", "Arrows"], [_ram(vy=-30.0)]), KB, 1.0, {}, dict(HOLD))["action"] == "hold"
    assert D.apply(_st(5.0, ["Battle Ram", "Arrows", None, None], [_ram()]), KB, 1.0, {}, dict(HOLD))["action"] == "hold"   # no spell, no win condition


def test_a_plan_that_already_defends_the_lane_or_an_override_is_left_alone():
    st = _st(5.0, ["Knight", "Mini P.E.K.K.A", "Bomber", "Arrows"], [_ram()])
    own = _play("Knight", "left", 470, 3)
    assert D.apply(st, KB, 1.0, {}, own) is own
    ov = _play("Arrows", "right", 150, 3, why="OVERRIDE: Arrows finishes the crown tower", slot=3)
    assert D.apply(st, KB, 1.0, {}, ov) is ov


def test_an_offensive_plan_goes_behind_the_answer_only_when_the_elixir_covers_both():
    st = _st(5.0, ["Knight", "Mini P.E.K.K.A", "Bomber", "Arrows"], [_ram()], elixir=6.5)
    out = D.apply(st, KB, 1.0, {}, _play("Bomber", "right", 300, 2, slot=2))
    assert [p["card"] for p in out["plan"]] == ["Mini P.E.K.K.A", "Bomber"]
    out = D.apply(_st(5.0, ["Knight", "Mini P.E.K.K.A", "Bomber", "Arrows"], [_ram()], elixir=5.0), KB, 1.0, {}, _play("Bomber", "right", 300, 2, slot=2))
    assert [p["card"] for p in out["plan"]] == ["Mini P.E.K.K.A"]


def test_a_defender_of_ours_already_in_its_path_is_the_answer():
    mine = [{"team": "friendly", "x": 172, "y": 430, "type": "Mini P.E.K.K.A", "stale": False, "track_id": 50}]
    st = _st(5.0, ["Knight", "Valkyrie", "Bomber", "Arrows"], [_ram()], friendly=mine)
    assert D.apply(st, KB, 1.0, {}, dict(HOLD))["action"] == "hold"


def test_arrival_and_position_follow_the_measured_ram_profile():
    u = _ram(y=304.0, age=0.0)
    assert 5.5 <= D.arrival_s(u) <= 7.5                               # measured: at the tower about 6 s after it is first seen
    assert 320 <= D.position_at(u, 2.0) <= 335                        # measured median y 328 after 2 s
    assert D.position_at(_ram(y=390.0, age=4.0), 1.0) == 430.0


def _spam(mem, t0=20.0):
    for i, t in enumerate((t0, t0 + 3.0, t0 + 6.0)):
        D.note_tracks(_st(t, [], [_ram(y=300.0, age=0.0, tid=100 + i, typ="Goblins")]), mem)


def test_spam_needs_three_separate_bridge_deploys_in_one_lane():
    mem = {}
    five = [_ram(y=300.0, x=150 + 8 * i, age=0.0, tid=i, typ="Barbarians") for i in range(5)]
    assert D.note_tracks(_st(20.0, [], five), mem) == {"left": 1, "right": 0}           # one card
    D.note_tracks(_st(23.0, [], [_ram(y=150.0, age=0.0, tid=20, typ="Archers")]), mem)  # played at the back: not a bridge deploy
    D.note_tracks(_st(24.0, [], [_ram(y=420.0, age=9.0, tid=21, typ="Archers")]), mem)  # first met as an old track
    assert mem["advdef"]["spam"]["left"] == 1
    mem = {}
    _spam(mem)
    assert mem["advdef"]["spam"] == {"left": 3, "right": 0}
    assert D.note_tracks(_st(45.0, [], []), mem)["left"] == 0                           # the window has passed


def test_spam_one_card_per_decision_and_a_cheaper_card_within_the_group_value():
    mem = {}
    _spam(mem)
    gob = [_ram(y=400.0, x=170 + 6 * i, age=5.0, tid=100 + i, typ="Goblins") for i in range(3)]
    st = _st(27.0, ["Valkyrie", "Knight", "Bomber", "Mini P.E.K.K.A"], gob, elixir=8.0)
    plan = _play("Valkyrie", "left", 470, 4)
    plan["plan"].append({"action": "play", "slot": 3, "card": "Mini P.E.K.K.A", "cost": 4, "lane": "left", "to_ref": [170, 500], "why": "support"})
    mem["answers"] = [{"t": 27.0, "lane": "left", "x": 170, "y": 400, "n": 3, "cards": ["Valkyrie", "Mini P.E.K.K.A"], "cost": 8}]
    out = D.apply(st, KB, 1.0, mem, plan)
    assert out["advdef"] == "spam" and len(out["plan"]) == 1 and out["plan"][0]["cost"] <= 3 and out["plan"][0]["card"] in ("Knight", "Bomber")
    assert mem["answers"][-1]["cost"] == out["plan"][0]["cost"] and mem["answers"][-1]["cards"] == [out["plan"][0]["card"]]
    assert "bridge spam" in out["plan"][0]["why"]


def test_spam_rule_keeps_its_hands_off_big_pushes_low_towers_the_cap_and_non_defensive_plans():
    gob = [_ram(y=400.0, x=170 + 6 * i, age=5.0, tid=100 + i, typ="Goblins") for i in range(3)]

    def run(elixir=8.0, towers=None, enemies=gob, answer=True, spam=True):
        mem = {}
        if spam:
            _spam(mem)
        if answer:
            mem["answers"] = [{"t": 27.0, "lane": "left", "x": 170, "y": 400, "n": 3, "cards": ["Valkyrie"], "cost": 4}]
        plan = _play("Valkyrie", "left", 470, 4)
        return D.apply(_st(27.0, ["Valkyrie", "Knight", "Bomber", "Mini P.E.K.K.A"], enemies, elixir=elixir, towers=towers), KB, 1.0, mem, plan), plan

    out, plan = run()
    assert out is not plan
    for kw in ({"spam": False}, {"answer": False}, {"elixir": 9.5}, {"towers": {"your_left": 0.3, "your_right": 1.0}},
               {"enemies": gob + [_ram(y=420.0, age=8.0, tid=200, typ="Giant"), _ram(y=410.0, age=8.0, tid=201, typ="Musketeer")]}):
        out, plan = run(**kw)
        assert out is plan, kw


def test_apply_never_raises_and_ignores_states_outside_a_match():
    assert D.apply({"status": "ok", "in_match": False}, KB, 1.0, {}, HOLD) is HOLD
    assert D.apply({"status": "ok", "in_match": True, "t": 3.0, "elixir": 5.0, "enemy_units": [{"x": "a"}], "hand": None}, KB, 1.0, {}, HOLD) is HOLD
    mem = {}
    bad = _st(5.0, ["Knight", "Mini P.E.K.K.A", "Bomber", "Arrows"], [_ram()])
    bad["window"] = {"left": 0}
    assert D.apply(bad, KB, 1.0, mem, HOLD) is HOLD and "advdef_error" in mem
    assert D.apply(_st(5.0, [], []), KB, 1.0, None, HOLD) is HOLD


def test_without_a_killer_the_cheapest_card_near_the_best_share_goes():
    cands = D.hand_cards(_st(1.0, ["Knight", "Valkyrie", "Bomber", "Wizard"], []), KB, 10.0)
    c, share = D.choose_counter(cands, _ram(), advise.DRAG_LATENCY_S + D.DEPLOY_S)
    assert c["name"] == "Knight" and 0.5 < share < 1.0                 # not the 5 elixir Wizard for 12 points more


def test_no_second_card_while_the_first_has_not_met_the_ram_but_reinforcements_and_tower_damage_lift_the_wait():
    def later(enemies, rate=0.0, elixir=5.0):
        mem = {}
        assert D.apply(_st(10.0, ["Knight", "Mini P.E.K.K.A", "Bomber", "Arrows"], [_ram()]), KB, 1.0, mem, dict(HOLD))["card"] == "Mini P.E.K.K.A"
        st = _st(13.0, ["Knight", None, "Bomber", "Arrows"], enemies, elixir=elixir)
        st["hp_loss_rate"] = {"your_left": rate}
        mem["answers"].append({"t": 13.0, "lane": "left", "x": 170, "y": 350, "n": 1, "cards": ["Knight"], "cost": 3})
        plan = _play("Knight", "left", 470, 3)
        return D.apply(st, KB, 1.0, mem, plan), plan, mem

    out, plan, mem = later([_ram(y=350.0, age=3.5)])
    assert out["action"] == "hold" and out["advdef"] == "wait" and len(mem["answers"]) == 1 and mem["answers"][0]["cards"] == ["Mini P.E.K.K.A"]
    out, plan, _ = later([_ram(y=350.0, age=3.5), _ram(y=330.0, age=1.0, tid=9, typ="Musketeer")])
    assert out is plan
    out, plan, _ = later([_ram(y=350.0, age=3.5)], rate=40.0)
    assert out is plan
    out, plan, _ = later([_ram(y=350.0, age=3.5)], elixir=9.5)
    assert out is plan


import pytest as _pt


@_pt.fixture(autouse=True)
def _rules_on(monkeypatch):
    """Rules switched off in the live build are still tested here."""
    import adv_defense as _m
    monkeypatch.setattr(_m, 'D3_GATE', True)


# ---- D4 Goblin Barrel (2026-12-06) ----
def _gob(x, y, tid, age=0.3, typ="Goblins"):
    return {"team": "enemy", "x": x, "y": y, "type": typ, "stale": False, "track_id": tid, "age_s": age}


def test_units_that_appear_beside_our_tower_are_a_barrel_and_get_a_spell_or_a_cheap_troop_at_once():
    gobs = [_gob(395, advise.MY_TOWER_Y - 30, 21), _gob(420, advise.MY_TOWER_Y - 20, 22), _gob(408, advise.MY_TOWER_Y - 45, 23, typ=None)]
    out = D.apply(_st(50.0, ["Mini P.E.K.K.A", "Arrows", "Knight", "Wizard"], gobs), KB, 1.0, {}, dict(HOLD))
    assert out["action"] == "play" and out["card"] == "Arrows" and out["advdef"] == "barrel" and out["lane"] == "right"
    x, y = out["plan"][0]["to_ref"]
    assert abs(x - 408) <= 15 and abs(y - (advise.MY_TOWER_Y - 32)) <= 15                       # the spell lands on them
    out = D.apply(_st(50.0, ["Mini P.E.K.K.A", "Knight", "Wizard", "Cannon"], gobs), KB, 1.0, {}, dict(HOLD))
    assert out["card"] == "Knight"                                                               # no small spell: the cheap troop, not the Mini P.E.K.K.A
    mem = {}
    assert D.apply(_st(50.0, ["Arrows", "Knight", "Wizard", "Cannon"], gobs), KB, 1.0, mem, dict(HOLD))["action"] == "play"
    again = [dict(g, age_s=0.9) for g in gobs]
    assert D.apply(_st(50.6, [None, "Knight", "Wizard", "Cannon"], again, elixir=5.0), KB, 1.0, mem, dict(HOLD))["action"] == "hold"   # one answer per barrel


def test_units_that_walked_in_are_not_a_barrel():
    mem = {}
    walk = [_gob(395, advise.RIVER_Y + 10, 31), _gob(420, advise.RIVER_Y + 15, 32)]
    D.apply(_st(40.0, ["Arrows", "Knight", "Wizard", "Cannon"], walk), KB, 1.0, mem, dict(HOLD))
    later = [_gob(395, advise.MY_TOWER_Y - 30, 31, age=4.0), _gob(420, advise.MY_TOWER_Y - 20, 32, age=4.0)]
    out = D.apply(_st(44.0, ["Arrows", "Knight", "Wizard", "Cannon"], later), KB, 1.0, mem, dict(HOLD))
    assert out.get("advdef") != "barrel"
