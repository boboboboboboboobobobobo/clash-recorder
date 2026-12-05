"""2026-12-03 planner fixes: tower shot lag and soft tower calibration in the arena, stronger default for untyped attackers, standing
untyped tracks and unseen attackers in perception, Cannon not offered against flyers, urgent defence, unknown hand cards, any deck."""
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import planner  # noqa: E402
from clash_recorder import tiles as T  # noqa: E402
from crsim import arena as AR  # noqa: E402
from crsim import cards as C  # noqa: E402
from crsim import fromstate as FS  # noqa: E402
from crsim.arena import Arena  # noqa: E402
from crsim.synth import Perceiver  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
DECK_A = ["Knight", "Musketeer", "Arrows", "Cannon"]
DECK_B = ["Valkyrie", "Bomber", "Mini P.E.K.K.A", "Battle Ram"]


def scenario(enemies, hand, elixir=7.0, t=40.0, opp_el=4.0, typing=1.0, arena=False):
    a = Arena(t=t, elixir=(elixir, opp_el))
    for c, x, y in enemies:
        for s, n in C.card_spec(c, 4).units:
            a.add_unit(1, s, x, y, n, deploy=0)
    p = Perceiver(typing_rate=typing)
    p.state(a, hand)
    a.step(0.2)
    st = p.state(a, hand)
    return (st, a, p) if arena else st


def decide(st, mem=None, budget=200.0):
    return planner.plan(st, KB, 1.0, {} if mem is None else mem, budget_ms=budget)


def kind_of(out):
    return (out.get("why") or "").split(" at tile")[0].split()[-1]


def lost(a, a0=None):
    full = Arena(t=0.0)
    return sum(full.tower_hp(0, k) - a.tower_hp(0, k) for k in ("left", "right", "king"))


# ---- arena -------------------------------------------------------------------------------------------------------------------------

def _lone(card, soft=None, secs=20.0):
    a = Arena(t=40.0, elixir=(0.0, 0.0))
    if soft is not None:
        a.troop_tower_soft = [soft, soft]
    for s, n in C.card_spec(card, 4).units:
        a.add_unit(1, s, 14.0, 13.5, n, deploy=0)
    a.run(secs, 0.1)
    return a


def _goblins_at_tower(soft=None):
    return _lone("Goblins", soft)


def test_tower_shot_lag_lets_small_units_do_damage(monkeypatch):
    """Logged: lone Minions on our half cost 200 hp on average; with instant tower shots the model said they never get a hit in."""
    with_lag = {c: lost(_lone(c)) for c in ("Minions", "Archers", "Spear Goblins")}
    monkeypatch.setattr(AR, "TOWER_ACQUIRE_S", 0.0)
    monkeypatch.setattr(AR, "TOWER_PROJ_SPEED", {})
    instant = {c: lost(_lone(c)) for c in with_lag}
    # Minions hit every 1.2 s since the 2026-12-03 stat correction: at level 4 they land one volley with or without the lag, so
    # the lag must never make a card do LESS and must help at least the two ground cards.
    assert all(with_lag[c] >= instant[c] for c in with_lag), (with_lag, instant)
    assert all(with_lag[c] > instant[c] for c in ("Archers", "Spear Goblins")), (with_lag, instant)
    assert with_lag["Minions"] >= 50


def test_soft_tower_calibration_keeps_small_damage_and_cuts_big_damage():
    free, tail = planner.TOWER_SOFT[0]
    small_raw, small = lost(_goblins_at_tower()), lost(_goblins_at_tower((free, tail)))
    assert small_raw <= free and abs(small - small_raw) < 1e-6          # under the free amount nothing is cut

    def giant(soft):
        a = Arena(t=40.0, elixir=(0.0, 0.0))
        if soft is not None:
            a.troop_tower_soft = [soft, soft]
        for s, n in C.card_spec("Giant", 4).units:
            a.add_unit(1, s, 14.0, 13.5, n, deploy=0)
        a.run(25.0, 0.1)
        return lost(a)
    raw, cut = giant(None), giant((free, tail))
    assert raw > free + 200
    assert abs(cut - (free + (raw - free) * tail)) < 60, (raw, cut)


def test_soft_calibration_survives_clone():
    a = Arena(t=40.0)
    a.troop_tower_soft = [(300.0, 0.45), (300.0, 0.45)]
    a.troop_dealt[5] = 123.0
    b = a.clone()
    assert b.troop_tower_soft == a.troop_tower_soft and b.troop_dealt == {5: 123.0}
    b.troop_dealt[5] = 1.0
    assert a.troop_dealt[5] == 123.0


def test_generic_medium_unit_is_a_real_threat():
    """Logged: a lone untyped unit on our half cost 207 hp (465 once at the tower row); the old default (650 hp, 110 dps) said 141."""
    u = C.generic_unit({"hp_class": "medium"})
    assert u.hp >= 800 and u.dmg / u.hit_s >= 140
    assert C.generic_unit({"hp_class": "light"}).hp < u.hp < C.generic_unit({"hp_class": "heavy"}).hp


# ---- perception --------------------------------------------------------------------------------------------------------------------

def _untyped_state(t, x, y, tid=71):
    st = scenario([("Knight", 14, 12.0)], DECK_A)
    st = copy.deepcopy(st)
    xr, yr = T.tile_to_ref(x, y)
    u = {"team": "enemy", "type": None, "coarse": None, "candidates": [], "hp": 1.0, "track_id": tid, "stale": False, "x": xr, "y": yr,
         "age_s": 5.0}
    u["y"] = yr - FS.body_dy(u)
    st["enemy_units"] = [u]
    st["t"] = t
    return st


def test_untyped_track_that_never_moves_becomes_a_building():
    mem, info = {}, {}
    for i in range(9):
        info = {}
        a = FS.build_arena(_untyped_state(40.0 + 0.5 * i, 6.0, 9.0), memory=mem, info=info)
    assert info.get("still") == 1
    es = a.units(1)
    assert len(es) == 1 and es[0].speed == 0
    # one that walks is still a troop
    mem, info = {}, {}
    for i in range(9):
        info = {}
        a = FS.build_arena(_untyped_state(40.0 + 0.5 * i, 6.0, 9.0 + 0.5 * i, tid=72), memory=mem, info=info)
    assert not info.get("still") and a.units(1)[0].speed > 0


def _rate_state(t, rate, enemies=()):
    st = copy.deepcopy(scenario(list(enemies) or [("Knight", 14, 3.0)], DECK_A))
    if not enemies:
        st["enemy_units"] = []
    st["t"] = t
    st["hp_loss_rate"] = dict(st.get("hp_loss_rate") or {}, your_right=rate)
    return st


def test_tower_losing_hp_with_nobody_in_sight_gets_an_unseen_attacker():
    mem = {}
    info = {}
    FS.build_arena(_rate_state(40.0, 80.0), memory=mem, info=info)
    assert not info.get("phantom")                       # one frame is not enough
    info = {}
    a = FS.build_arena(_rate_state(41.0, 80.0), memory=mem, info=info)
    assert info.get("phantom") == 1
    e = [x for x in a.units(1) if getattr(x, "tag", None) == ("phantom", "right")]
    assert len(e) == 1 and e[0].x > 9
    # the rate stops: no attacker; a visible attacker at the tower: no extra one
    info = {}
    FS.build_arena(_rate_state(42.0, 0.0), memory=mem, info=info)
    assert not info.get("phantom")
    mem = {}
    for t in (40.0, 41.0, 42.0):
        info = {}
        FS.build_arena(_rate_state(t, 80.0, [("Knight", 14, 22.0)]), memory=mem, info=info)
    assert not info.get("phantom")
    # without memory (one-shot callers) nothing is invented
    info = {}
    FS.build_arena(_rate_state(41.0, 80.0), memory=None, info=info)
    assert not info.get("phantom")


def test_planner_prices_an_unseen_attacker():
    """The unseen attacker is small on purpose (250 hp): it raises what waiting costs, it does not force a card out on its own."""
    mem = {}
    out = None
    for t in (40.0, 40.5, 41.0, 41.5):
        st = _rate_state(t, 90.0)
        st["elixir"] = 6.0
        out = decide(st, mem)
        assert "planner_error" not in out, out
    assert out["planner"]["perception"].get("phantom") == 1
    assert out["planner"]["wait_loss"] >= 100
    first = decide(_rate_state(40.0, 90.0), {})
    assert first["planner"]["wait_loss"] == 0


# ---- candidates / scoring ----------------------------------------------------------------------------------------------------------

def test_no_cannon_against_flyers():
    for en in ("Minion Horde", "Baby Dragon", "Minions", "Balloon"):
        out = decide(scenario([(en, 14, 15.0)], DECK_A, elixir=5.0))
        assert out.get("card") != "Cannon", (en, out.get("why"))


def test_cannon_still_pulls_a_building_targeter():
    out = decide(scenario([("Giant", 14, 15.0)], DECK_A, elixir=5.0))
    assert out["action"] == "play" and out["card"] == "Cannon", out.get("why")


def test_air_hitter_or_spell_against_air_when_in_hand():
    out = decide(scenario([("Baby Dragon", 14, 15.0)], DECK_A, elixir=5.0))
    assert out["action"] == "play" and out["card"] == "Musketeer", out.get("why")
    out = decide(scenario([("Minion Horde", 14, 15.0)], DECK_A, elixir=5.0))
    assert out["action"] == "play" and out["card"] == "Arrows", out.get("why")


def test_tank_decoy_against_air_when_nothing_in_hand_hits_air():
    """Hand B has no air-hitter: a tank dropped as a decoy keeps the flyers under the tower's fire instead of on the tower."""
    st, a, per = scenario([("Minion Horde", 14, 13.5)], DECK_B, elixir=5.0, arena=True)
    hand = list(DECK_B)
    played = []
    mem = {}
    last = -9.0
    while a.t < 60.0:
        a.step(0.25)
        if a.t - last < 1.0:
            continue
        out = planner.plan(per.state(a, hand), KB, 1.0, mem, budget_ms=200.0)
        if out["action"] == "play":
            x, y = T.ref_to_tile(*out["to_ref"])
            if a.deploy_card(0, out["card"], x, y, delay=0.4):
                played.append((out["card"], kind_of(out)))
                hand[out["slot"]] = None
                last = a.t
    assert played and played[0][1] == "kite" and played[0][0] in ("Valkyrie", "Mini P.E.K.K.A"), played
    assert C.card_spec(played[0][0], 4).units[0][0].hp >= planner.TANK_DECOY_HP
    assert lost(a) <= 300, (played, lost(a))             # undefended: 9 Minions take the tower's first 1200+


def test_defends_at_four_elixir_with_the_attacker_at_the_tower():
    """The reserve term (elixir kept for the opponent's next card) used to price a 4-elixir answer at -5..-7 while a Giant hit the tower."""
    st = scenario([("Giant", 14, 22.0)], ["Mini P.E.K.K.A", "Arrows", "Battle Ram", "Bomber"], elixir=4.2, opp_el=8.0)
    out = decide(st)
    assert out["action"] == "play" and out["card"] in ("Mini P.E.K.K.A", "Bomber"), out.get("why")
    assert out["planner"]["wait_loss"] >= planner.RES_DEF_LOSS


def test_urgent_only_with_a_predicted_loss_and_a_near_attacker():
    out = decide(scenario([("Knight", 14, 22.5)], DECK_B, elixir=5.0))
    assert out["planner"].get("urgent") is True and out["action"] == "play", out.get("why")
    out = decide(scenario([("Knight", 14, 2.0)], DECK_B, elixir=5.0))
    assert not out["planner"].get("urgent")


def test_quiet_board_low_elixir_still_waits():
    out = decide(scenario([("Knight", 14, 3.0)], DECK_A, elixir=3.0))
    st = copy.deepcopy(scenario([("Knight", 14, 3.0)], DECK_A, elixir=3.0))
    st["enemy_units"] = []
    out = decide(st)
    assert out["action"] == "wait", out.get("why")


# ---- deck --------------------------------------------------------------------------------------------------------------------------

def test_hand_card_without_sim_data_is_not_a_crash_and_the_rest_still_plays():
    hand = ["Totally New Card", "Knight", "Arrows", "Cannon"]
    st = scenario([("Knight", 14, 21.0)], hand, elixir=6.0)
    out = decide(st)
    assert "planner_error" not in out, out
    assert out["action"] == "play" and out["card"] in ("Knight", "Cannon"), out.get("why")


def test_cards_outside_the_configured_deck_are_played_from_the_hand():
    """The planner reads the hand names, not state/deck_applied.json: a deck it was never told about works."""
    hand = ["Archers", "Mega Minion", "Goblin Cage", "Fireball"]
    assert all(C.known(c) for c in hand)
    out = decide(scenario([("Baby Dragon", 14, 16.0)], hand, elixir=6.0))
    assert out["action"] == "play" and out["card"] in ("Archers", "Mega Minion"), out.get("why")
    out = decide(scenario([("Giant", 14, 16.0)], hand, elixir=6.0))
    assert out["action"] == "play" and out["card"] == "Goblin Cage", out.get("why")


def test_every_card_of_the_knowledge_base_has_sim_data():
    missing = [n for n in KB.get("cards", KB) if isinstance(n, str) and not C.known(n)] if isinstance(KB.get("cards", KB), dict) else []
    assert len(missing) <= 0, missing
