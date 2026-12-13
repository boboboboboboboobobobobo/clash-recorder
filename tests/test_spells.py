from clash_recorder import spells
from clash_recorder.spells import detect, new_history, scan, tower_damage, level_mult, merge_frames


def U(tid, x, y, hp=1.0, team="friendly", src="nobar"):
    return {"team": team, "x": x, "y": y, "gx": x, "gy": y + 20, "hp": hp, "hp_src": src, "track_id": tid}


def F(t, units=(), towers=None, tmax=None):
    return {"t": t, "units": list(units), "towers_abs": towers or {},
            "towers_max": tmax or {"enemy_princess": 2352, "your_princess": 2352}}


def run(frames, side="enemy", **kw):
    return scan(frames, side=side, **kw)


def test_spell_table_has_core_spells():
    for c in ("Arrows", "Fireball", "Zap", "The Log", "Rocket", "Poison"):
        s = spells.SPELLS[c]
        assert s["dmg"] > 0 and s["radius"] > 0 and s["cost"] >= 2


def test_level_adjusted_tower_damage():
    assert level_mult(2352) == 1.0 and level_mult(None) == 1.0
    assert tower_damage("Fireball", 2030) < tower_damage("Fireball", 2352)
    assert abs(tower_damage("Arrows", 2352) - 366 * 0.25) < 1e-6


def test_area_two_units_killed_together_is_a_spell():
    a = [U(1, 200, 450), U(2, 215, 455), U(3, 400, 300)]
    frames = [F(0.0, a), F(0.3, a), F(0.6, [a[2]])] + [F(0.6 + 0.3 * i, [a[2]]) for i in range(1, 6)]
    d = run(frames)
    assert len(d) == 1 and d[0]["signal"] == "area" and d[0]["n_hit"] == 2 and abs(d[0]["t"] - 0.6) < 1e-9
    assert 195 < d[0]["x"] < 220 and d[0]["cost"] == spells.SPELLS[d[0]["card"]]["cost"]


def test_flicker_is_not_a_kill():
    a = [U(1, 200, 450), U(2, 215, 455)]
    frames = [F(0.0, a), F(0.3, []), F(0.6, a)] + [F(0.6 + 0.3 * i, a) for i in range(1, 6)]
    assert run(frames) == []


def test_far_apart_hits_are_not_one_spell():
    a = [U(1, 120, 300), U(2, 460, 600)]
    frames = [F(0.0, a), F(0.3, [])] + [F(0.3 + 0.3 * i, []) for i in range(1, 6)]
    assert run(frames) == []


def test_hp_drop_counts_and_side_selects_team():
    a = [U(1, 200, 450, team="enemy"), U(2, 210, 460, team="enemy")]
    b = [U(1, 200, 450, 0.5, "enemy", "bar"), U(2, 210, 460, 0.6, "enemy", "bar")]
    frames = [F(0.0, a), F(0.3, b)] + [F(0.3 + 0.3 * i, b) for i in range(1, 6)]
    assert run(frames, side="enemy") == []          # enemy units hit -> that is OUR spell, not theirs
    d = run(frames, side="own")
    assert len(d) == 1 and d[0]["signal"] == "area"


def test_tower_burst_matching_spell_with_no_attacker():
    exp = tower_damage("Fireball", 2352)
    t0 = {"your_left": 2000, "your_right": 2352}
    t1 = {"your_left": 2000 - round(exp), "your_right": 2352}
    frames = [F(0.0, towers=t0), F(0.3, towers=t1)] + [F(0.3 + 0.3 * i, towers=t1) for i in range(1, 5)]
    d = run(frames, signals=("tower",), deck=["Fireball", "Knight"])
    assert len(d) == 1 and d[0]["card"] == "Fireball" and d[0]["signal"] == "tower"


def test_tower_burst_ignored_when_enemy_unit_near():
    exp = tower_damage("Fireball", 2352)
    near = [U(9, 170, 520, team="enemy")]
    t0 = {"your_left": 2000}
    t1 = {"your_left": 2000 - round(exp)}
    frames = [F(0.0, near, t0), F(0.3, near, t1)] + [F(0.3 + 0.3 * i, near, t1) for i in range(1, 5)]
    assert run(frames, signals=("tower",), deck=["Fireball"]) == []


def test_cycle_rule_penalises_recent_card():
    h = new_history("enemy", deck=["Zap", "Arrows"])
    base = spells._rank(h, {"Zap": 1.0, "Arrows": 1.0})
    spells.note_play(h, "Zap")
    after = dict(spells._rank(h, {"Zap": 1.0, "Arrows": 1.0}))
    assert after["Zap"] < dict(base)["Zap"]


def test_push_signal_unit_thrown_back():
    a = [U(1, 200, 450)]
    b = [U(1, 200, 450 + 25)]                      # friendly moved DOWN (toward our side) by > 1 tile in 0.3 s
    frames = [F(0.0, a), F(0.3, b)] + [F(0.3 + 0.3 * i, b) for i in range(1, 6)]
    d = run(frames, signals=("push",))
    assert len(d) == 1 and spells.SPELLS[d[0]["card"]]["push"]


def test_dedup_one_detection_per_spell():
    a = [U(i, 200 + 5 * i, 450) for i in range(1, 5)]
    frames = [F(0.0, a), F(0.3, a[2:]), F(0.6, [])] + [F(0.6 + 0.3 * i, []) for i in range(1, 6)]
    assert len(run(frames)) == 1


def test_merge_frames_joins_on_t():
    tl = [{"t": 0.0, "towers_abs": {"your_left": 1}}, {"t": 0.25, "towers_abs": {}}]
    un = [{"t": 0.25, "units": [U(1, 1, 1)]}]
    m = merge_frames(tl, un)
    assert m[0]["units"] == [] and len(m[1]["units"]) == 1


def test_detect_is_incremental_and_delayed():
    a = [U(1, 200, 450), U(2, 215, 455)]
    h = new_history("enemy")
    out = []
    frames = [F(0.0, a), F(0.3, [])] + [F(0.3 + 0.3 * i, []) for i in range(1, 6)]
    prev = None
    for f in frames:
        got = detect(prev, f, h)
        if got:
            assert f["t"] - got[0]["t"] >= spells.CONFIRM_S - 1e-9
        out += got
        prev = f
    assert len(out) == 1
