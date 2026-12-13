from clash_recorder.friendly_crops import FriendlyCropLabeler, sidecar


def fu(tid, x, y, age=0.0, **kw):
    return {"team": "friendly", "track_id": tid, "x": x, "y": y, "age_s": age, "side": "your_half", **kw}


def run(lab, frames):
    out = []
    for t, units in frames:
        out += [(u["track_id"], l) for u, l in lab.update(t, units)]
    return out


def appear(tracks, start, n=20):
    """frames of tracks [(tid, x, y)] that first appear at `start` (0.1 s steps)"""
    return [(start + i * 0.1, [fu(tid, x, y, age=i * 0.1) for tid, x, y in tracks]) for i in range(n)]


def test_new_unit_after_play_is_labelled_once():
    lab = FriendlyCropLabeler()
    lab.on_play(10.0, "Knight")
    assert run(lab, appear([(1, 200, 600)], 11.2)) == [(1, "Knight")]


def test_track_starting_right_at_the_play_is_too_early():
    lab = FriendlyCropLabeler()
    lab.on_play(10.0, "Knight")
    assert run(lab, appear([(1, 200, 600)], 10.1)) == []


def test_old_tracks_spells_far_units_and_enemies_are_ignored():
    lab = FriendlyCropLabeler()
    lab.update(9.0, [fu(5, 100, 600)])                     # existed before the play
    lab.on_play(10.0, "Fireball")
    lab.on_play(14.0, "Skeletons")
    frames = [(15.0 + i * 0.1, [fu(5, 100, 600, age=6), fu(6, 300, 650, age=i * 0.1), fu(7, 305, 655, age=i * 0.1),
                                fu(8, 50, 450, age=i * 0.1), {"team": "enemy", "track_id": 9, "x": 300, "y": 640, "age_s": 0}])
              for i in range(15)]
    got = run(lab, frames)
    assert sorted(got) == [(6, "Skeletons"), (7, "Skeletons")]


def test_reacquired_old_unit_and_tower_badge_are_ignored():
    lab = FriendlyCropLabeler()
    lab.update(10.5, [fu(1, 250, 450, age=3)])              # an old unit ...
    lab.on_play(10.0, "Knight")
    frames = [(11.0 + i * 0.1, [fu(2, 255, 452, age=i * 0.1), fu(3, 160, 530, age=i * 0.1)]) for i in range(15)]   # ... gets a new id; tower box
    assert run(lab, frames) == []


def test_overlapping_plays_are_dropped_and_late_units_too():
    lab = FriendlyCropLabeler()
    lab.on_play(10.0, "Knight")
    lab.on_play(10.8, "Archers")
    assert run(lab, appear([(1, 200, 600)], 11.2)) == []
    lab.on_play(20.0, "Knight")
    assert run(lab, appear([(2, 200, 600)], 23.0)) == []


def test_caps_and_reset():
    lab = FriendlyCropLabeler(per_match=1, per_run=2)
    for m in range(3):
        lab.reset()
        lab.on_play(10.0, "Goblins")
        run(lab, appear([(1, 200, 600), (2, 210, 600)], 11.0))
    assert lab.saved_run == 2


def test_sidecar():
    s = sidecar("Knight", fu(3, 200.04, 600, type="Knight"), 2, 12.345, "20261207-000000")
    assert s["label"] == "Knight" and s["team"] == "friendly" and s["t"] == 12.35 and s["recognised_as"] == "Knight"
