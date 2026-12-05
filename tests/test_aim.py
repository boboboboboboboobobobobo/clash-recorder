"""Spell aim (lead the target, centre on the densest cluster) and swarm play (no duplicate answers, no Arrows twice on one spot)."""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import advise  # noqa: E402
import aim_replay  # noqa: E402
import play  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
WIN = {"left": 555, "top": 0, "width": 730, "height": 1200, "screen_w": 1920, "screen_h": 1200}


def state(elixir, names, enemies=(), t=100.0, opponent=None, **kw):
    s = {"status": "ok", "in_match": True, "elixir": elixir, "t": t,
         "hand": [{"slot": i, "state": "card", "card": n} for i, n in enumerate(names)], "window": WIN,
         "towers": {"enemy_left": 1.0, "enemy_right": 1.0}, "enemy_units": list(enemies),
         "opponent": opponent if opponent is not None else {"elixir_high": 8}}
    s.update(kw)
    return s


def typed(kind, *xy, hp=1.0, vx=None, vy=None):
    out = []
    for x, y in xy:
        u = {"team": "enemy", "x": x, "y": y, "hp": hp, "type": kind}
        if vx is not None:
            u["vx"], u["vy"] = vx, vy
        out.append(u)
    return out


def run(s, memory=None):
    return advise.advise(s, KB, 868 / 1200, memory)


def tdist(a, b):
    return math.dist(advise._tp(*a), advise._tp(*b))


GOBLINS = [(150, 380), (165, 395), (158, 410)]
SPREAD4 = [(150, 380), (260, 395), (100, 410), (90, 360)]       # four units, no three of them clumped: never an Arrows target
HAND = ["Knight", "Archers", "Spear Goblins", "Giant"]


# ---- aim leads a moving clump ----------------------------------------------------------------------------------------
def test_aim_leads_a_moving_clump():
    still = run(state(6, ["Knight", "Archers", "Giant", "Arrows"], typed("Goblins", *GOBLINS)))
    moving = run(state(6, ["Knight", "Archers", "Giant", "Arrows"], typed("Goblins", *GOBLINS, vx=0.0, vy=60.0), age_s=0.1))
    assert still["card"] == moving["card"] == "Arrows"
    dy = moving["to_ref"][1] - still["to_ref"][1]
    # 2026-11-27: the flight time is the Arrows' flight from our king tower to the aim point (advise.spell_travel_s), not a constant
    lead = 0.1 + advise.DRAG_LATENCY_S + advise.spell_travel_s("Arrows", moving["aim"]["x"], moving["aim"]["y"])
    assert dy > 20                                              # clearly ahead of where they are now
    assert abs(dy - advise.VELOCITY_TRUST * 60 * lead) <= 3     # by velocity x (state age + drag latency + flight time), damped
    assert abs(moving["aim"]["lead_s"] - lead) < 0.05


def test_aim_still_works_without_velocities_and_aims_at_the_units():
    a = run(state(6, ["Knight", "Archers", "Giant", "Arrows"], typed("Goblins", *GOBLINS)))
    cx = sum(x for x, _ in GOBLINS) / 3
    assert a["card"] == "Arrows" and abs(a["to_ref"][0] - cx) < 25 and 380 <= a["to_ref"][1] <= 410 + advise.BODY_DY["Goblins"]   # ground, below the badges


def test_a_unit_at_the_tower_is_not_led_past_it():
    assert advise.predict({"x": 170, "y": 480, "vx": 0.0, "vy": 80.0}, 2.0)[1] == advise.MY_TOWER_Y - 25
    assert advise.predict({"x": 170, "y": 530, "vx": 0.0, "vy": 80.0}, 2.0)[1] == 530       # already past the line: stays
    assert advise.predict({"x": 170, "y": 300}, 2.0) == (170, 300)


# ---- centred on the densest cluster, spell radius in tiles ------------------------------------------------------------------
def test_best_cover_takes_the_densest_cluster_not_the_mean():
    pts = [(0.0, 0.0), (1.0, 0.5), (0.5, 1.0), (9.0, 0.0)]          # tile space: three together, one far away
    idx, c = advise.best_cover(pts, [1.0] * 4, 2.5)
    assert sorted(idx) == [0, 1, 2]
    mean = (sum(p[0] for p in pts) / 4, sum(p[1] for p in pts) / 4)
    assert math.dist(c, (0.5, 0.5)) < 0.5 < math.dist(mean, (0.5, 0.5))


def test_best_cover_uses_the_minimum_enclosing_circle_not_the_centroid():
    pts = [(0.0, 0.0), (0.2, 0.0), (0.4, 0.0), (4.0, 0.0)]          # centroid 1.15, minimal circle centre 2.0 holds all with r=2
    idx, c = advise.best_cover(pts, [1.0] * 4, 2.05)
    assert sorted(idx) == [0, 1, 2, 3] and abs(c[0] - 2.0) < 1e-6


def test_fireball_is_centred_on_the_densest_cluster_with_the_radius_in_tiles():
    cluster = [(170, 400), (182, 410), (176, 392)]
    stray = (300, 330)                                              # another lane's lone unit, far from the cluster
    units = typed("Archers", *cluster[:2]) + typed("Musketeer", cluster[2]) + typed("Archers", stray)
    pl = advise.plan_spell("Fireball", units, KB["cards"], 0.0)
    assert pl["n"] == 3 and pl["value"] >= 4
    assert all(tdist((pl["x"], pl["y"]), c) <= advise.SPELLS["Fireball"]["radius_t"] for c in cluster)
    assert tdist((pl["x"], pl["y"]), stray) > advise.SPELLS["Fireball"]["radius_t"]
    a = run(state(8, ["Fireball", "Knight", "Giant", "Spear Goblins"], units))
    assert a["card"] == "Fireball" and abs(a["to_ref"][0] - 176) < 20


def test_fireball_is_never_thrown_at_a_lone_cheap_unit_or_a_lone_musketeer():
    for kind in ("Skeletons", "Goblins", "Archers", "Musketeer"):
        a = run(state(8, ["Fireball", "Knight", "Giant", "Spear Goblins"], typed(kind, (170, 420))))
        assert a.get("card") != "Fireball", kind


def test_arrows_are_not_used_on_a_lone_unit_or_a_pair():
    for n in (1, 2):
        a = run(state(6, ["Arrows", "Knight", "Giant", "Spear Goblins"], typed("Goblins", *GOBLINS[:n])))
        assert a.get("card") != "Arrows"


# ---- no duplicate answer inside the window --------------------------------------------------------------------------------
def test_no_second_card_for_the_same_group_inside_the_window():
    mem = {}
    names = ["Arrows", "Musketeer", "Knight", "Giant"]
    first = run(state(9, names, typed("Goblins", *GOBLINS), t=100.0), mem)
    assert first["card"] == "Arrows"
    second = run(state(6, names, typed("Goblins", *GOBLINS), t=100.8), mem)       # same group, Arrows still flying
    assert second["action"] == "hold" and "waiting" in second["why"]
    third = run(state(6, names, typed("Goblins", *GOBLINS), t=101.9), mem)
    assert third["action"] == "hold"


def test_a_melee_answer_is_not_followed_by_support_inside_the_window_either():
    # round 5 (R13, deliberate): the cheapest answer within the group value + 1 may now be Spear Goblins instead of Knight
    mem = {}
    first = run(state(9, HAND, typed("Skeletons", *SPREAD4), t=50.0), mem)
    assert first["action"] == "play" and first["card"] in ("Knight", "Spear Goblins") and len(first["plan"]) == 1   # swarm of 4: the cheap answer alone
    assert run(state(6, HAND, typed("Skeletons", *SPREAD4), t=51.0), mem)["action"] == "hold"


def test_a_group_that_is_still_winning_after_the_engagement_time_gets_more():
    mem = {}
    run(state(9, HAND, typed("Skeletons", *SPREAD4), t=50.0), mem)
    healthy_at_tower = typed("Skeletons", (150, 500), (260, 505), (100, 510), (90, 500))
    assert run(state(6, HAND, healthy_at_tower, t=51.8), mem)["action"] == "play"   # 1.8 s on, still full health at the tower


def test_reinforcements_are_answered_inside_the_window():
    mem = {}
    run(state(9, HAND, typed("Skeletons", *SPREAD4), t=50.0), mem)
    more = typed("Skeletons", *SPREAD4, (120, 340), (200, 350))
    assert run(state(6, HAND, more, t=50.6), mem)["action"] == "play"


def test_the_window_closes_after_two_and_a_half_seconds_and_other_lanes_are_unaffected():
    mem = {}
    run(state(9, HAND, typed("Skeletons", *SPREAD4), t=50.0), mem)
    assert run(state(6, HAND, typed("Skeletons", *SPREAD4), t=52.6), mem)["action"] == "play"
    mem2 = {}
    run(state(9, HAND, typed("Skeletons", *SPREAD4), t=50.0), mem2)
    right = typed("Goblins", (450, 380), (440, 395), (460, 410))
    a = run(state(9, HAND, typed("Skeletons", *SPREAD4) + right, t=50.5), mem2)
    assert a["action"] == "play" and all(p["lane"] == "right" for p in a["plan"])


# ---- no Arrows twice on one spot ----------------------------------------------------------------------------------------------
def test_no_arrows_twice_on_one_spot_within_seven_seconds():
    mem = {}
    names = ["Arrows", "Musketeer", "Knight", "Giant"]
    assert run(state(9, names, typed("Goblins", *GOBLINS), t=100.0), mem)["card"] == "Arrows"
    for dt in (3.0, 5.0, 6.9):                                                  # the window is over; the stuck arrows still look like units
        assert run(state(9, names, typed("Goblins", *GOBLINS), t=100.0 + dt), mem).get("card") != "Arrows", dt
    far = typed("Goblins", (420, 380), (430, 395), (415, 410))
    assert run(state(9, names, far, t=103.0), mem)["card"] == "Arrows"          # a different spot is fine
    assert run(state(9, names, typed("Goblins", *GOBLINS), t=108.5), {"last_arrows": (100.0, 160, 395)})["card"] == "Arrows"


# ---- swarm choice -------------------------------------------------------------------------------------------------------------
def test_air_swarm_is_not_answered_by_the_ground_only_knight():
    a = run(state(7, HAND, typed("Minions", *SPREAD4)))
    assert a["card"] in ("Archers", "Spear Goblins") and all(p["card"] != "Knight" for p in a["plan"])


def test_support_is_not_added_behind_a_small_swarm_answer():
    a = run(state(9, HAND, typed("Goblins", (150, 380), (260, 395), (100, 410))))
    assert a["card"] == "Knight" and len(a["plan"]) == 1


def test_a_risky_cycle_keeps_four_elixir_back_for_extras():
    big = typed("Skeletons", *SPREAD4, (120, 340), (200, 350))
    safe = run(state(9, HAND, big, opponent={"elixir_high": 8}))
    risky = run(state(7, HAND, big, opponent={"elixir_high": 8, "cycle": {"verdict": "risky"}}))
    assert len(safe["plan"]) == 2 and len(risky["plan"]) == 1


# ---- executor side: velocity from tracks ---------------------------------------------------------------------------------------
def test_tracker_measures_velocity_and_ignores_jitter():
    trk = play.MotionTracker()
    out = []
    for i in range(6):
        out = trk.update([{"team": "enemy", "x": 150.0, "y": 300.0 + 20 * 0.3 * i, "type": "Goblins"},
                          {"team": "enemy", "x": 400.0 + (i % 2), "y": 300.0, "type": "Giant"}], 0.3 * i)
    assert abs(out[0]["vy"] - 20.0) < 1.0 and out[0]["vx"] == 0.0
    assert out[1]["vx"] == 0.0 and out[1]["vy"] == 0.0 and out[0]["tid"] != out[1]["tid"]


def test_tracker_does_not_link_different_types_and_skips_stale_ghosts():
    trk = play.MotionTracker()
    a = trk.update([{"x": 100.0, "y": 300.0, "type": "Giant"}], 0.0)[0]
    b = trk.update([{"x": 102.0, "y": 300.0, "type": "Goblins"}], 0.3)[0]
    assert a["tid"] != b["tid"]
    g = trk.update([{"x": 100.0, "y": 300.0, "type": "Goblins", "stale": True}], 0.6)[0]
    assert "vx" not in g


class _Backend:
    def key_down(self, vk):
        return False

    def foreground_root(self):
        return 1

    def drag(self, a, b):
        pass

    def bring_to_front(self, h):
        pass


def test_executor_feeds_the_advisor_velocities_and_the_aim_leads():
    names = ["Arrows", "Musketeer", "Knight", "Giant"]
    ex = play.Executor(KB, _Backend(), "training", True, lambda r: None, lambda: 1)
    for i in range(6):
        wall = 100.0 + 0.3 * i
        moving = typed("Goblins", *[(x, y - 60 + 60 * 0.3 * i) for x, y in GOBLINS])
        ex.tick(state(9, names, moving, wall=wall, t=wall), now=10.0 + 0.3 * i, wall=wall + 0.05)
    assert ex.last_enemies and all(u["vy"] > 30 for u in ex.last_enemies)
    # the same clump standing still, fresh executor: the aimed drop is lower on screen than the stationary aim
    still = play.Executor(KB, _Backend(), "training", True, lambda r: None, lambda: 1)
    s_still = state(9, names, typed("Goblins", *[(x, y - 60 + 60 * 0.3 * 5) for x, y in GOBLINS]), wall=100.0, t=100.0)
    o_still = still.tick(s_still, now=10.0, wall=100.05)
    ex.last_batch_t = -1e9
    ex.slot_t.clear()
    ex.memory.clear()
    last = state(9, names, typed("Goblins", *[(x, y - 60 + 60 * 0.3 * 5) for x, y in GOBLINS]), wall=101.6, t=101.6)
    ex.last_wall = None                                       # force the last frame to be re-tracked as the newest
    o_move = ex.tick(last, now=12.0, wall=101.65)
    assert o_still["plays"][0]["card"] == o_move["plays"][0]["card"] == "Arrows"
    assert o_move["plays"][0]["to"][1] > o_still["plays"][0]["to"][1]


def test_a_new_battle_resets_the_tracks():
    ex = play.Executor(KB, _Backend(), "training", True, lambda r: None, lambda: 1)
    ex.tick(state(9, HAND, typed("Goblins", *GOBLINS), wall=100.0), now=1.0, wall=100.05)
    assert ex.motion.tracks
    ex.tick(state(9, HAND, (), wall=100.3, in_match=False), now=1.3, wall=100.35)
    assert not ex.motion.tracks


# ---- replay on the recorded matches ----------------------------------------------------------------------------------------------
def test_replay_aim_covers_at_least_as_many_units_as_the_old_aim(tmp_path):
    src = ROOT / "state" / "units.jsonl"
    if not src.exists():
        return
    # the live file can hold a torn line (two recorders writing one file corrupted it on 2026-11-26): keep only the valid lines
    good = []
    for line in src.read_text(encoding="utf-8").splitlines():
        try:
            if line.strip():
                json.loads(line)
                good.append(line)
        except ValueError:
            continue
    path = tmp_path / "units.jsonl"
    path.write_text("\n".join(good) + "\n", encoding="utf-8")
    res = aim_replay.run(path, 0.7)
    for name, r in res.items():
        assert r["events"] >= 20
        assert r["new_hit"] >= r["old_hit"] - 0.01 * r["units"], name
