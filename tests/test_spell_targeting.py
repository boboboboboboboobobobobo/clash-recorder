"""Spell targeting (2026-11-27 spell audit): ground positions under the level badges, best-coverage cluster pick, flight-time lead, tower centre from
the tile grid, units beside the tower, finish only when lethal, the Log as a rolling band, and the audit tool's truth model."""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import advise  # noqa: E402
import audit_spells  # noqa: E402
import cardlogic as cl  # noqa: E402
from clash_recorder import tiles  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
CARDS = KB["cards"]
WIN = {"left": 555, "top": 0, "width": 730, "height": 1200, "screen_w": 1920, "screen_h": 1200}


def U(kind, x, y, **kw):
    u = {"team": "enemy", "x": float(x), "y": float(y), "hp": 1.0}
    if kind:
        u["type"] = kind
    u.update(kw)
    return u


def state(elixir, names, enemies=(), t=100.0, **kw):
    s = {"status": "ok", "in_match": True, "elixir": elixir, "t": t, "match": 1,
         "hand": [{"slot": i, "state": "card", "card": n} for i, n in enumerate(names)], "window": WIN,
         "towers": {"enemy_left": 1.0, "enemy_right": 1.0, "your_left": 1.0, "your_right": 1.0}, "enemy_units": list(enemies),
         "opponent": {"elixir_high": 8}}
    s.update(kw)
    return s


def tdist(a, b):
    return math.dist(advise._tp(*a), advise._tp(*b))


# ---- ground position ----------------------------------------------------------------------------------------------------------------------
def test_ground_position_is_below_the_badge_and_grows_with_the_unit():
    assert advise.body_dy(U("Skeletons", 0, 0)) < advise.body_dy(U("Archers", 0, 0)) < advise.body_dy(U("Giant", 0, 0))
    assert advise.body_dy(U(None, 0, 0, coarse={"hp_class": "heavy"})) == advise.BODY_DY_CLASS["heavy"]
    assert advise.body_dy(U(None, 0, 0)) == advise.BODY_DY_UNKNOWN
    x, y = advise.predict_ground(U("Giant", 200, 400), 0.0)
    assert (x, y) == (200, 400 + advise.BODY_DY["Giant"])


def test_the_audit_tool_scores_with_the_advisor_s_own_offsets():
    assert audit_spells.BODY_DY == advise.BODY_DY
    assert audit_spells.BODY_DY_CLASS == advise.BODY_DY_CLASS and audit_spells.BODY_DY_UNKNOWN == advise.BODY_DY_UNKNOWN
    assert audit_spells.PROJECTILE_TPS == advise.SPELL_SPEED_TPS == cl.PROJECTILE_TPS
    assert audit_spells.LINE_SPELLS == cl.LINE_SPELLS


# ---- cluster pick -------------------------------------------------------------------------------------------------------------------------
def test_fireball_takes_the_most_valuable_cluster_not_a_single_unit_or_the_mean():
    cluster = [U("Archers", 170, 420), U("Archers", 185, 428), U("Musketeer", 178, 410)]
    lone = U("Wizard", 260, 470)                                          # 4.6 tiles away: no 2.5-tile circle holds it with the cluster
    pl = advise.plan_spell("Fireball", cluster + [lone], CARDS, 0.0)
    assert pl["n"] == 3
    r = advise.spell_radius_t("Fireball") - advise.SPELL_MARGIN_T
    for u in cluster:
        assert tdist((pl["x"], pl["y"]), advise.predict_ground(u, 0.0)) <= r + 1e-6
    assert tdist((pl["x"], pl["y"]), advise.predict_ground(lone, 0.0)) > r
    gy = sum(advise.predict_ground(u, 0.0)[1] for u in cluster) / 3
    assert abs(pl["y"] - gy) < 12                                         # centred on the GROUND positions, not on the badges above them
    assert pl["y"] > max(u["y"] for u in cluster)


def test_arrows_use_the_3_5_tile_data_radius():
    assert advise.spell_radius_t("Arrows") == 3.5 and advise.SPELLS["Arrows"]["radius_t"] == 3.5
    # two units 6.8 tiles apart (y): inside one 4.0 - 0.4 circle, not inside one 3.5 - 0.4 circle
    a, b = U("Goblins", 170, 400), U("Goblins", 170, 400 + 6.8 * tiles.ROW_PITCH)
    pl = advise.plan_spell("Arrows", [a, b], CARDS, 0.0)
    assert pl["n"] == 1


def test_a_clump_straddling_the_centre_line_is_one_target():
    left = [U("Minions", 270, 420), U("Minions", 278, 432), U("Minions", 284, 412)]
    right = [U("Minions", 298, 425), U("Minions", 306, 416), U("Minions", 302, 436)]
    pool = advise.spell_pool(left, left + right + [U("Minions", 470, 420)], "Arrows")
    assert len(pool) == 6                                                 # the far right unit is not in reach
    a = advise.advise(state(9, ["Arrows", "Knight", "Giant", "Archers"], left + right), KB, 868 / 1200, {})
    assert a["card"] == "Arrows" and a["aim"]["n"] == 6                   # one Arrows for the whole clump, not for each half


def test_no_four_elixir_spell_on_one_or_two_cheap_units():
    for units in ([U("Goblins", 170, 420)], [U("Goblins", 170, 420), U("Goblins", 180, 425)], [U("Archers", 170, 420), U("Archers", 185, 420)],
                  [U("Skeletons", 170, 420), U("Skeletons", 175, 428)]):
        a = advise.advise(state(9, ["Fireball", "Knight", "Giant", "Spear Goblins"], units), KB, 868 / 1200, {})
        assert a.get("card") != "Fireball", units


# ---- lead ---------------------------------------------------------------------------------------------------------------------------------
def test_flight_time_grows_with_distance_from_our_king_tower():
    near = advise.spell_travel_s("Fireball", 170, 540)
    bridge = advise.spell_travel_s("Fireball", 170, 386)
    assert 0.3 < near < 0.8 < bridge < 1.6
    assert advise.spell_travel_s("Rocket", 412, 214) > 3.0               # Rocket at their tower: about 4 s
    arrows = advise.spell_travel_s("Arrows", 170, 386)
    assert arrows - advise.SPELL_EXTRA_S["Arrows"] < bridge                # the flight alone is almost twice as fast as Fireball
    assert 1.0 < arrows < 1.6                                              # with the delay measured on 2026-12-04
    assert cl.spell_travel_s("Arrows", 170, 386) == arrows
    assert cl.spell_travel_s("Fireball", 170, 386) == advise.spell_travel_s("Fireball", 170, 386)


def test_a_moving_clump_is_led_by_velocity_times_latency_plus_flight():
    pts = [(170, 360), (182, 368), (176, 352)]
    still = [U("Goblins", x, y) for x, y in pts]
    moving = [U("Goblins", x, y, vx=0.0, vy=40.0) for x, y in pts]
    a, b = advise.plan_spell("Fireball", still, CARDS, 0.4), advise.plan_spell("Fireball", moving, CARDS, 0.4)
    lead = 0.4 + advise.spell_travel_s("Fireball", b["x"], b["y"])
    assert abs(b["lead_s"] - lead) < 0.05
    assert abs((b["y"] - a["y"]) - advise.VELOCITY_TRUST * 40 * lead) < 3
    # the same clump near our tower is led less: the flight is shorter
    near = [U("Goblins", x, y + 150, vx=0.0, vy=40.0) for x, y in pts]
    c = advise.plan_spell("Fireball", near, CARDS, 0.4)
    assert c["lead_s"] < b["lead_s"]


# ---- towers -------------------------------------------------------------------------------------------------------------------------------
def test_tower_aim_is_the_footprint_centre_mirror_symmetric():
    lx, ly = advise.ENEMY_TOWER_XY["left"]
    rx, ry = advise.ENEMY_TOWER_XY["right"]
    assert ly == ry and abs((lx + rx) / 2 - tiles.CENTRE_X) < 0.2
    assert abs(lx - tiles.tile_to_ref(3, 6)[0]) < 0.1 and abs(ly - tiles.tile_to_ref(3, 6)[1]) < 0.1
    a = advise.aim_tower_spell("Arrows", "right", [], 0.4)
    assert (a["x"], a["y"]) == (rx, ry) and a["n"] == 0


def test_tower_spell_moves_toward_units_beside_the_tower_but_keeps_the_tower_inside():
    rx, ry = advise.ENEMY_TOWER_XY["right"]
    beside = [U("Archers", rx + 40, ry + 45), U("Archers", rx + 50, ry + 40)]      # about 2-3 tiles from the tower centre
    a = advise.aim_tower_spell("Fireball", "right", beside, 0.4, CARDS)
    reach = advise.spell_radius_t("Fireball") - advise.SPELL_MARGIN_T
    assert a["n"] == 2 and a["value"] > 0
    assert tdist((a["x"], a["y"]), (rx, ry)) <= reach + 1e-6               # the tower centre stays inside the shrunk circle
    for u in beside:
        assert tdist((a["x"], a["y"]), advise.predict_ground(u, 0.0)) <= reach + 1e-6
    far = [U("Archers", rx - 200, ry + 200)]
    b = advise.aim_tower_spell("Fireball", "right", far, 0.4, CARDS)
    assert (b["x"], b["y"]) == (rx, ry) and b["n"] == 0                     # out of reach: stays on the tower


def _tower_state(hp_abs, frac, names=("Arrows", "Knight", "Giant", "Archers"), src="digits+bar", **kw):
    return state(9, list(names), [], t=120.0, towers={"enemy_left": 1.0, "enemy_right": frac, "your_left": 1.0, "your_right": 1.0},
                 towers_abs={"enemy_left": 1890, "enemy_right": hp_abs}, towers_src={"enemy_left": "digits+bar", "enemy_right": src},
                 towers_max={"enemy_princess": 1890}, **kw)


def test_finish_override_only_when_the_spell_is_lethal():
    dmg = advise.tower_spell_damage("Arrows")
    ok = advise.advise(_tower_state(int(dmg) - 5, 0.04), KB, 868 / 1200, {})
    assert ok["card"] == "Arrows" and ok.get("rule") == "tower_finish_override"
    rx, ry = advise.ENEMY_TOWER_XY["right"]
    assert tuple(ok["to_ref"]) == (round(rx), round(ry))
    no = advise.advise(_tower_state(int(dmg) + 5, 0.045), KB, 868 / 1200, {})        # 5 hp more than Arrows deal: no override
    assert no.get("rule") != "tower_finish_override"
    # bar only (no digits): bar x towers_max must be within the damage
    bar_ok = advise.advise(_tower_state(None, (dmg - 10) / 1890), KB, 868 / 1200, {})
    assert bar_ok.get("rule") == "tower_finish_override"
    bar_no = advise.advise(_tower_state(None, (dmg + 30) / 1890), KB, 868 / 1200, {})
    assert bar_no.get("rule") != "tower_finish_override"


def test_no_spell_into_a_destroyed_tower():
    a = advise.advise(_tower_state(0, None, src="destroyed"), KB, 868 / 1200, {})
    assert a.get("rule") != "tower_finish_override" and not (a.get("card") == "Arrows" and a.get("lane") == "right")
    ch = advise.tower_spell_choice(0.0, {"Arrows": {"cost": 3}}, 0, True, 9.0, 3.0, hp_abs=0.0)
    assert ch is None


def test_rule_1b_finish_uses_the_printed_hit_points():
    dmg = advise.tower_spell_damage("Fireball")
    av = {"Fireball": {"cost": 4}}
    assert advise.tower_spell_choice(0.05, av, 0, False, 9.0, 3.0, hp_abs=dmg - 1)["kind"] == "finish"
    assert advise.tower_spell_choice(0.05, av, 0, False, 9.0, 3.0, hp_abs=dmg + 20) is None      # not lethal, not drained, nobody at the tower


# ---- rolling spells -----------------------------------------------------------------------------------------------------------------------
def test_log_rolls_as_a_band_and_starts_behind_the_deepest_unit():
    col = [U("Goblins", 170, 330), U("Goblins", 175, 380), U("Goblins", 168, 430), U("Spear Goblins", 172, 470)]    # one lane, 8 tiles deep
    pl = cl.plan_spell("The Log", col, 0.0, None, None)
    assert pl is not None and pl["n"] == 4 and pl.get("line")
    assert pl["y"] > max(u["y"] for u in col)                              # dropped behind them, rolling up through all of them
    assert abs(pl["x"] - 171) < 10
    side = cl.plan_spell("The Log", [U("Goblins", 170, 400), U("Goblins", 300, 400)], 0.0, None, None)
    assert side["n"] == 1                                                  # 6 tiles apart sideways: the band is under 4 tiles wide


def test_barbarian_barrel_is_short():
    col = [U("Goblins", 170, 330), U("Goblins", 170, 470)]                 # 7.8 tiles apart: longer than the Barrel's roll
    pl = cl.plan_spell("Barbarian Barrel", col, 0.0, None, None)
    assert pl["n"] == 1


def test_audit_scores_a_spell_on_the_units_at_impact():
    frames = [(10.0, [U("Goblins", 170, 400, track_id=1), U("Goblins", 180, 405, track_id=2)]),
              (11.0, [U("Goblins", 170, 420, track_id=1), U("Goblins", 180, 425, track_id=2)])]
    tr = audit_spells.Tracks(frames)
    gy = 410 + advise.BODY_DY["Goblins"]
    hit = audit_spells.score_cast("Arrows", 175, gy, 10.5 - audit_spells.flight_s("Arrows", 175, gy), tr, {})
    assert hit["units"] == 2 and not hit["miss"]
    miss = audit_spells.score_cast("Arrows", 175, gy - 5 * tiles.ROW_PITCH, 10.2, tr, {"enemy_left": False, "enemy_right": False, "enemy_king": False})
    assert miss["units"] == 0 and miss["miss"]
