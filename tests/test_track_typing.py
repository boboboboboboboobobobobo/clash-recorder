"""Live per-unit typing in the recorder: fields published, velocity, caching, cost model with the new type names."""
import json
import time
from pathlib import Path

import pytest

from clash_recorder import cards as cards_kb
from clash_recorder import opponent
from clash_recorder.analyze import load_config
from clash_recorder import track_typing as ty
from clash_recorder.track_typing import TrackTyper, compact, velocity
from clash_recorder.unit_types import UnitTyper
from clash_recorder.units import detect_units, unit_crop
from test_recorder_loop import CFG, img, jl, run_loop

ROOT = Path(__file__).resolve().parent.parent
CFG0 = load_config(ROOT / "config.json")


@pytest.fixture(scope="module")
def typer():
    t = UnitTyper(ROOT / "exemplars_units")
    assert t.model is not None
    return t


def test_velocity_least_squares_in_reference_px_per_s():
    pts = [(i / 10, 100 + 30 * i / 10, 200 - 12 * i / 10) for i in range(8)]
    vx, vy = velocity(pts)
    assert abs(vx - 30) < 0.5 and abs(vy + 12) < 0.5
    assert velocity(pts[:2]) is None                                      # too few samples
    assert velocity([(0.0, 1, 1), (0.05, 1, 1), (0.1, 1, 1)]) is None   # span under 0.25 s


def test_compact_keeps_three_candidates_and_argmax_coarse():
    g = {"type": "Valkyrie", "type_p": 0.93, "candidates": [("Valkyrie", .9), ("Prince", .05), ("Knight", .03), ("Bomber", .01)],
         "coarse": {"air": {"ground": .99, "air": .01}, "speed": {"medium": .8, "fast": .2}, "range": {"melee": 1.0},
                    "hp": {"heavy": .7, "medium": .3}, "archetype": {"melee_tank": .8, "melee_fighter": .2}, "count": {"single": 1}},
         "group": "medium ground melee heavy melee_tank", "p_not_unit": 0.0}
    c = compact(g)
    assert len(c["candidates"]) == 3 and c["candidates"][0] == ["Valkyrie", 0.9]
    assert c["coarse"]["air_ground"] == "ground" and c["coarse"]["hp_class"] == "heavy" and c["coarse"]["archetype"] == "melee_tank"
    assert c["coarse"]["p"]["speed"] == 0.8 and "count" not in c["coarse"]
    json.dumps(c)


def _walk(tt, base, img_, frames=40, dx_per_frame=1.0):
    outs = []
    for i in range(frames):
        t = i / 10
        us = [{**u, "x": u["x"] + dx_per_frame * i} for u in base]
        tt.update(t, us, img_, CFG0, [])
        outs = [tt.public(u, t) for u in us]
    return outs


def _enemies(name):
    im = img(name)
    return im, [u for u in detect_units(im, CFG0) if u["team"] == "enemy"]


def test_tracks_get_types_candidates_coarse_age_and_velocity(typer):
    im, base = _enemies("units_7_enemies.png")
    assert len(base) >= 4
    tt = TrackTyper(typer, threaded=False)
    outs = _walk(tt, base, im)
    assert all(o["track_id"] for o in outs)
    assert all(abs(o["age_s"] - 3.9) < 0.01 for o in outs)
    assert all(abs(o["vx"] - 10.0) < 0.5 and abs(o["vy"]) < 0.5 for o in outs)        # 1 px per 0.1 s
    # 2026-12-03: an enemy name needs the real-crop classifier's agreement on the newest crops, and this walk slides the badges off
    # the (static) sprites, so the names are checked on the same units standing still
    still = TrackTyper(typer, threaded=False)
    outs = _walk(still, base, im, dx_per_frame=0.0)
    typed = [o for o in outs if o["type"]]
    assert typed, "no unit was named"
    for o in typed:
        assert 0.5 <= o["type_p"] <= 1.0 and len(o["candidates"]) <= 3 and o["type_src"] in ("model", "svm")
        assert {"air_ground", "speed", "range", "hp_class", "archetype"} <= set(o["coarse"]) and o["group"]
    json.dumps(outs)
    assert 1 <= tt.calls <= 6 * len(base)                    # a few calls per track, cached in between


def test_classification_runs_on_an_age_schedule_not_every_frame(typer):
    im, base = _enemies("units_4_enemies.png")
    tt = TrackTyper(typer, threaded=False)
    _walk(tt, base[:1], im, frames=100, dx_per_frame=0.2)
    assert tt.calls == 6                                      # recorder cycle 2: ages 0, 0.4, 1.2, 2.5, 4.5, 7.5 s (9.9 s walk)


def test_threaded_typing_never_blocks_the_frame_and_delivers_later(typer):
    im, base = _enemies("units_7_enemies.png")
    tt = TrackTyper(typer, threaded=True)
    t0 = time.perf_counter()
    tt.update(0.0, [dict(u) for u in base], im, CFG0, [])      # first sample submits jobs and returns at once
    assert (time.perf_counter() - t0) < 0.05 * len(base)
    for _ in range(200):
        if tt.calls >= len(base):
            break
        time.sleep(0.05)
    assert tt.calls >= len(base)
    later = [tt.public({**u, "track_id": i + 1}, 0.1) for i, u in enumerate(base)]
    assert any(o["type"] for o in later)
    tt.close()


def test_friendly_units_are_typed_only_with_a_known_deck(typer):
    im, base = _enemies("units_7_enemies.png")
    base = [{**u, "team": "friendly"} for u in base]
    none = TrackTyper(typer, threaded=False, allowed=lambda: None)
    out = _walk(none, base, im, frames=5)
    assert all(o["type"] is None and o["track_id"] for o in out)       # id, age and velocity still published
    deck = ["Giant", "Archers", "Goblins", "Valkyrie", "Minions"]
    some = TrackTyper(typer, threaded=False, allowed=lambda: deck)
    out = _walk(some, base, im, frames=5)
    assert all(o["type"] in deck + [None] for o in out) and any(o["type"] for o in out)
    assert all(o.get("type_src") == "model_deck" for o in out if o["type"])


def test_reset_forgets_tracks(typer):
    im, base = _enemies("units_4_enemies.png")
    tt = TrackTyper(typer, threaded=False)
    _walk(tt, base, im, frames=5)
    tt.reset()
    assert tt.public({**base[0], "track_id": 1}, 0.0) == {"type": None}


def test_standard_crop_unchanged_and_wide_crop_is_larger():
    im, base = _enemies("units_7_enemies.png")
    a, b = unit_crop(im, base[0], CFG0), unit_crop(im, base[0], CFG0, wide=True)
    assert a.shape[0] <= 61 and a.shape[1] <= 67
    assert b.shape[0] > a.shape[0] and b.shape[1] > a.shape[1]


def test_recorder_publishes_the_new_fields_in_latest_json(monkeypatch, tmp_path):
    quiet, busy = img("towers_all_full.png"), img("units_7_enemies.png")
    cfg = {**CFG, "units": {**CFG["units"], "track_typing": True}}
    out = run_loop(monkeypatch, tmp_path, [quiet] * 25 + [busy] * 14, cfg=cfg)
    latest = json.loads((out / "latest.json").read_text(encoding="utf-8"))
    en = [u for u in latest["enemy_units"] if not u["stale"]]
    assert en and all({"team", "x", "y", "side", "hp", "type", "stale"} <= set(u) for u in latest["enemy_units"])   # old fields kept
    assert all(u["track_id"] and u["age_s"] > 0.5 for u in en)
    assert any(u.get("type_p") and len(u["candidates"]) <= 3 and u["coarse"] for u in en)
    assert (out / "unit_crops_wide").is_dir()
    rows = jl(out / "units.jsonl")
    # recorder cycle 2: the log keeps compact coarse (no probabilities) and top-3 candidates (improver cycle 5 replays size-class rules)
    assert all(len(u.get("candidates", [])) <= 3 and "p" not in u.get("coarse", {}) and "p_not_unit" not in u for r in rows for u in r["units"])


def test_cost_model_names_new_cards_with_real_costs():
    t = opponent.type_cards(None)
    assert t["Valkyrie"] == (4, 1) and t["Knight"] == (3, 1) and t["Wizard"][0] == 5 and t["Hog Rider"][0] == 4
    assert "Goblin Cage" in opponent.BUILDINGS and "Tombstone" in opponent.BUILDINGS
    assert opponent.group_cost(["Valkyrie"], t) == 4
    assert opponent.group_cost(["Skeletons", "Skeleton Army", "Skeleton Army"], t) == 3        # one card, most voted name
    assert opponent.group_cost(["Goblins", "Spear Goblins", "Goblins"], t) == 2
    assert opponent.group_cost(["Giant", "Archers", "Archers"], t) == 8


def test_deploy_of_a_typed_new_card_charges_its_cost_and_respects_the_cap():
    m = opponent.OpponentModel(cards_kb.load())
    for i in range(6):
        m.update(10.0 + i * 0.1, [{"team": "enemy", "x": 250.0, "y": 200.0 + i, "type": "Valkyrie", "stale": False}])
    m.update(13.0, [])
    assert m.deploys and m.deploys[0]["assumed_cost"] == 4 and m.deploys[0]["types"] == ["Valkyrie"]
    assert m.snapshot()["elixir_high"] <= 10.0


def test_a_track_called_decoration_without_a_break_gets_decor_s_and_is_dropped_after_the_limit():
    from clash_recorder import recorder as rec
    tt = TrackTyper.__new__(TrackTyper)
    tt.builders, tt._lock = {}, __import__("threading").Lock()
    deco = {"type": None, "type_p": 0.0, "candidates": [], "coarse": {}, "group": None, "p_not_unit": 0.95, "type_src": "svm"}
    tt.state = {("enemy", 7): {"guess": dict(deco)}}
    d = {"team": "enemy", "track_id": 7}
    assert tt.public(d, 10.0)["decor_s"] == 0.0
    out = tt.public(d, 10.0 + ty.DECOR_DROP_S)
    assert out["decor_s"] == ty.DECOR_DROP_S and rec.long_decoration({**d, **out})
    assert not rec.long_decoration({**d, **tt.public(d, 10.5)}) and not rec.long_decoration({"team": "friendly", "decor_s": 9.0})
    tt.state[("enemy", 7)]["guess"] = {**deco, "type": "Giant", "type_p": 0.9, "p_not_unit": None}      # a troop after the deploy clock
    assert "decor_s" not in tt.public(d, 12.0)
    tt.state[("enemy", 7)]["guess"] = dict(deco)
    assert tt.public(d, 13.0)["decor_s"] == 0.0                                                         # the count starts again
