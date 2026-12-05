"""2026-11-27 planner fixes after the first live A/B (run 20261127-172425): elixir reserve, WAIT's option value, calibrated push damage,
the reply weight, the time cap, the Archers double count, and the honest self-play judge (crsim/variant.py, tools/selfplay.py --honest)."""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import planner  # noqa: E402
from crsim import cards as C  # noqa: E402
from crsim import fromstate as FS  # noqa: E402
from crsim.arena import Arena  # noqa: E402
from crsim.synth import Perceiver  # noqa: E402
from crsim.variant import HonestPerceiver, Variant  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
FIX = ROOT / "tests" / "fixtures" / "planner_live_m5_goblins.json"


def scenario(enemies, hand, elixir=7.0, t=40.0, opp_el=4.0, friends=()):
    a = Arena(t=t, elixir=(elixir, opp_el))
    for c, x, y in enemies:
        for s, n in C.card_spec(c, 4).units:
            a.add_unit(1, s, x, y, n, deploy=0)
    for c, x, y in friends:
        for s, n in C.card_spec(c, C.our_levels().get(c, 4)).units:
            a.add_unit(0, s, x, y, n, deploy=0)
    p = Perceiver(typing_rate=1.0)
    p.state(a, hand)
    a.step(0.2)
    return p.state(a, hand)


def reserve_after(e_us, e_them, t=40.0, secs=9.0):
    a = Arena(t=t, elixir=(e_us, e_them))
    a.res_t0, a.res_sum, a.res_n = t, 0.0, 0
    planner._run(a, t + secs, 0.4)
    return planner.reserve_value(a)


def test_reserve_grows_with_our_shortfall_and_their_bank():
    low_vs_full = reserve_after(0.2, 9.0)
    high_vs_full = reserve_after(6.0, 9.0)
    low_vs_broke = reserve_after(0.2, 0.0)
    assert high_vs_full == 0.0
    assert low_vs_full > 1.0, low_vs_full                 # ~3.8 short at the start, refilling: about RES_K x 1.7
    assert low_vs_broke < low_vs_full                     # they cannot punish with nothing in the bank
    assert reserve_after(0.2, 9.0, t=130.0) < low_vs_full  # double elixir refills twice as fast


def test_reserve_counts_the_shortfall_inside_the_window_not_at_the_horizon():
    # a bank refilled by the horizon still paid for the seconds it was empty (the live planner's 9 s horizon hid exactly that)
    a = Arena(t=40.0, elixir=(0.1, 10.0))
    a.res_t0, a.res_sum, a.res_n = 40.0, 0.0, 0
    planner._run(a, 55.0, 0.4)
    assert a.elixir[0] > 4.0 and planner.reserve_value(a) > 1.0


def test_troop_tower_mult_scales_troops_not_spells():
    def giant_damage(mult):
        a = Arena(t=10.0, elixir=(10, 10))
        a.troop_tower_mult = [mult, 1.0]
        a.add_unit(0, C.card_spec("Giant", 4).units[0][0], 3.0, 9.0, 1, deploy=0)
        a.run(8.0, 0.1)
        return a.tower_dmg[1]
    full, cal = giant_damage(1.0), giant_damage(0.6)
    assert full > 300 and abs(cal / full - 0.6) < 0.08, (full, cal)
    for mult in (1.0, 0.6):
        a = Arena(t=10.0, elixir=(10, 10))
        a.troop_tower_mult = [mult, mult]
        a.deploy_card(0, "Arrows", 3.0, 6.0)
        a.run(3.0, 0.1)
        if mult == 1.0:
            spell = a.tower_dmg[1]
        else:
            assert a.tower_dmg[1] == spell and spell > 0


def test_variant_is_deterministic_and_leaves_the_shared_specs_alone():
    spec = C.card_spec("Knight", 4).units[0][0]
    hp0 = spec.hp
    s1, s2 = Variant(3).spec_for(1, spec), Variant(3).spec_for(1, spec)
    assert s1.hp == s2.hp and s1.dmg == s2.dmg
    assert spec.hp == hp0
    v = Variant(4)
    assert 0.55 <= v.tower_mult <= 0.85
    a = Arena()
    a.variant = v
    e = a.add_unit(1, spec, 5.0, 10.0)
    assert e.body_hp == v.spec_for(1, spec).hp
    assert a.clone().variant is v


def test_honest_perceiver_hides_spells_and_estimates_elixir_from_visible_deploys():
    a = Arena(t=0.0, elixir=(5.0, 5.0))
    per = HonestPerceiver(seed=1, dropout=0.0, never_seen=0.0, elixir_noise=0.0)
    a.run(10.0, 0.1)
    a.deploy_card(1, "Arrows", 3.0, 24.0, tag=("card", "Arrows", -1))
    per.note_enemy_play("Arrows", a.t, is_spell=True)
    a.deploy_card(1, "Knight", 3.0, 12.0, tag=("card", "Knight", -2))
    per.note_enemy_play("Knight", a.t, is_spell=False)
    a.run(1.5, 0.1)
    st = per.state(a, ["Knight", "Arrows", "Giant", "Cannon"])
    assert "Arrows" not in st["opponent"]["seen"] and "Knight" in st["opponent"]["seen"]
    est = st["opponent"]["elixir_est"]
    assert 5.5 < est < 6.8, est                            # 5 + 11.5 s of regen - 3 (Knight); the Arrows were never seen
    assert a.elixir[1] < est                               # the truth paid for the Arrows too


def test_two_archers_tracks_are_one_card():
    a = Arena(t=30.0)
    for s, n in C.card_spec("Archers", 4).units:
        a.add_unit(1, s, 4.0, 12.0, n, deploy=0)
    per = Perceiver(typing_rate=1.0, swarm_badges=2)
    st = per.state(a, ["Knight", "Arrows", "Giant", "Cannon"])
    assert len([u for u in st["enemy_units"] if u["type"] == "Archers"]) == 2
    b = FS.build_arena(st)
    assert sum(len(e.hps) for e in b.units(1) if e.card == "Archers") == 2


def test_live_m5_does_not_spend_the_bar_on_two_goblins():
    """20261127-172425_m5 42.8-44.8 s: Goblins at their bridge, a Musketeer and Archers behind. Live, the planner played Bomber (43.3 s)
    and Cannon (45.8 s), sat at 1.1 elixir from 46 s and lost the left tower (1890 hp in 6 s) to Musketeer + Goblins + Minions at 55.8 s."""
    states = json.loads(FIX.read_text(encoding="utf-8"))
    mem: dict = {}
    for t in ("42.8", "44.8"):
        out = planner.plan(states[t], KB, 1.0, mem, budget_ms=200.0)
        assert out["action"] == "wait" and "later" in out["why"], (t, out.get("why"))     # WAIT's option value: the same play later


def test_does_not_drop_a_cannon_for_a_mini_pekka_still_on_their_side():
    # the old planner dropped the Cannon at once (+3.65 vs 'do nothing for 9 s') with 3.1 elixir, leaving 0.1
    out = planner.plan(scenario([("Mini P.E.K.K.A", 3.0, 9.0)], ["Valkyrie", "Knight", "Cannon", "Bomber"], elixir=3.1), KB, 1.0, {},
                       budget_ms=200.0)
    assert out["action"] == "wait", out.get("why")


def test_still_defends_at_the_tower():
    out = planner.plan(scenario([("Mini P.E.K.K.A", 3.0, 21.0)], ["Knight", "Valkyrie", "Cannon", "Bomber"], elixir=6.0), KB, 1.0, {},
                       budget_ms=200.0)
    assert out["action"] == "play", out.get("why")


def test_time_cap_on_a_busy_board():
    enemies = [("Knight", 3, 14), ("Archers", 4, 12), ("Minions", 13, 13), ("Goblins", 14, 15), ("Musketeer", 12, 10), ("Giant", 3, 9),
               ("Valkyrie", 14, 11), ("Skeletons", 5, 16)]
    st = scenario(enemies, ["Valkyrie", "Knight", "Cannon", "Arrows"], elixir=9.0, opp_el=6.0, friends=[("Knight", 4, 20)])
    planner.plan(st, KB, 1.0, {})                          # warm caches
    worst = 0.0
    for _ in range(5):
        t = time.perf_counter()
        out = planner.plan(st, KB, 1.0, {}, budget_ms=8.0)
        worst = max(worst, (time.perf_counter() - t) * 1000)
        assert out["action"] in ("play", "wait")
    assert worst < 60.0, worst                             # generous for a loaded test machine; the cap itself is checked below
    meta = planner.plan(st, KB, 1.0, {}, budget_ms=8.0).get("planner") or {}
    assert meta.get("scored", 0) >= min(planner.MIN_SCREEN, meta.get("cands", 0))


def test_honest_selfplay_match_reports_elixir_stats():
    import selfplay
    r = selfplay.play_match(("advise", "bot", 1, True, "live"))
    assert r["honest"] is True and 0.0 <= r["broke"] <= 1.0 and r["mean_elixir"] > 0 and r["plays"] > 5
