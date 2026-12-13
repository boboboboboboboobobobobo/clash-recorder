"""brain_policy / brain_drive: output format, hand / elixir safety, fallback to advise.advise on errors. No game, no live state."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import brain_drive  # noqa: E402
import brain_feats as bf  # noqa: E402
import brain_options as bo  # noqa: E402
import brain_policy as bp  # noqa: E402
import advise  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
WIN = {"left": 0, "top": 0, "width": 524, "height": 868, "screen_w": 524, "screen_h": 868}


def _state(elixir=5.0, hand=("Knight", "Archers", "Musketeer", "Valkyrie")):
    return {"status": "ok", "in_match": True, "t": 60.0, "game_t": 60.0, "elixir": elixir, "window": dict(WIN),
            "hand": [{"card": c, "cost": bf.card_info(c, KB)["cost"], "state": "card"} for c in hand],
            "towers": {"your_left": 1.0, "your_right": 1.0, "enemy_left": 1.0, "enemy_right": 1.0},
            "enemy_units": [{"x": 150.0, "y": 520.0, "type": "Knight", "hp": 1.0}], "friendly_units": [], "hp_loss_rate": {}}


def _weights(tmp: Path, seed=0, hold_bias=0.0, beta=0.0) -> Path:
    rng = np.random.default_rng(seed)
    pol = [(rng.normal(0, 0.1, (bp.N_FEATS, 8)), np.zeros(8)), (rng.normal(0, 0.1, (8, 1)), np.zeros(1))]
    q = [(rng.normal(0, 0.1, (bf.N_FEATS, 8)), np.zeros(8)), (rng.normal(0, 0.1, (8, 3)), np.zeros(3))]
    p = tmp / "policy.npz"
    bp.save(p, pol, q, np.zeros(bp.N_FEATS), np.ones(bp.N_FEATS), np.zeros(bf.N_FEATS), np.ones(bf.N_FEATS), beta, hold_bias)
    return p


def test_options_only_affordable_cards_in_hand():
    st = _state(elixir=3.0)
    opts = bo.options(st, KB)
    assert opts[0] is None
    hand = {h["card"] for h in st["hand"]}
    for o in opts[1:]:
        assert o["card"] in hand and o["cost"] <= 3.0


def test_rank_and_pick(tmp_path):
    p = _weights(tmp_path)
    r = bp.rank(_state(), KB, p)
    assert r and all("score" in x for x in r)
    assert sum(1 for x in r if x["play"] is None) == 1
    assert [x["score"] for x in r] == sorted((x["score"] for x in r), reverse=True)


def test_hold_bias_forces_hold(tmp_path):
    p = _weights(tmp_path, hold_bias=1e6)
    assert bp.pick(_state(), KB, p) is None


def test_decide_play_format(tmp_path, monkeypatch):
    p = _weights(tmp_path, hold_bias=-1e6)          # never hold
    monkeypatch.setattr(bp, "WEIGHTS", p)
    monkeypatch.setattr(bp.pick, "__defaults__", (None, p, None))
    st = _state()
    out = brain_drive.decide(st, KB, 1.0, {})
    assert out["action"] == "play" and out["rule"] == "policy"
    for k in ("slot", "card", "cost", "lane", "from_frame", "to_frame", "to_ref", "plan", "elixir"):
        assert k in out
    assert st["hand"][out["slot"]]["card"] == out["card"] and out["cost"] <= st["elixir"]


def test_safe_play_rejects_bad_picks():
    st = _state(elixir=3.0)
    assert brain_drive.safe_play(st, {"slot": 1, "card": "Archers", "cost": 3.0})
    assert not brain_drive.safe_play(st, {"slot": 0, "card": "Archers", "cost": 3.0})       # not that slot's card
    assert not brain_drive.safe_play(st, {"slot": 3, "card": "Valkyrie", "cost": 4.0})      # too little elixir
    assert not brain_drive.safe_play(st, {"slot": 7, "card": "Knight", "cost": 3.0})        # no such slot
    st["hand"][1]["state"] = "empty"
    assert not brain_drive.safe_play(st, {"slot": 1, "card": "Archers", "cost": 3.0})


def test_unsafe_pick_becomes_hold(monkeypatch):
    monkeypatch.setattr(bp, "pick", lambda state, kb=None, path=None, memory=None: {"card": "Valkyrie", "cost": 4.0, "slot": 3, "x": 100, "y": 600})
    out = brain_drive.decide(_state(elixir=3.0), KB, 1.0, {})
    assert out["action"] == "hold"


def test_fallback_to_rules_on_error(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("no weights")
    monkeypatch.setattr(bp, "pick", boom)
    called = {}
    monkeypatch.setattr(advise, "advise", lambda s, kb, fs, mem=None: called.setdefault("x", {"action": "hold", "why": "rules"}))
    mem = {}
    out = brain_drive.decide(_state(), KB, 1.0, mem)
    assert out == {"action": "hold", "why": "rules"} and "policy_error" in mem


def test_tracker_card_age_and_dead_flag():
    tr = bp.Tracker()
    for t in range(0, 20):
        st = _state(elixir=10.0)
        st["t"] = float(t)
        if t >= 5:
            st["hand"][1] = {"card": "Knight", "cost": 3.0, "state": "card"}      # Archers played at 5 s, Knight drawn
        tr.update(st)
    mem = tr.snapshot(st)
    assert abs(mem["since_play"] - 14.0) < 1e-6 and mem["ages"]["Valkyrie"] >= 19.0
    v = bp.mem_vec(mem, {"card": "Valkyrie", "x": 100.0, "y": 600.0})
    assert v[12] == 1.0 and len(v) == bp.N_MEM


def test_off_by_default(monkeypatch):
    monkeypatch.delenv("BRAIN_DRIVE", raising=False)
    assert brain_drive.ENABLED is False
    if not brain_drive.FLAG.exists():
        assert brain_drive.enabled() is False


def test_card_inputs_gated_and_matchup():
    """Card-knowledge tail only with cards=True; splash vs a swarm is flagged, single-target vs swarm too, HOLD row is zeros."""
    st = _state(hand=("Knight", "Valkyrie", "Archers", "Musketeer"))
    st["enemy_units"] = [{"type": "Skeleton Army", "x": 170.0, "y": 470.0, "hp": 1.0} for _ in range(6)]
    fr = bp.frame_of(st)
    opts = bo.options_frame(fr, KB, bp._hand(st))
    X0 = bp.option_matrix(fr, opts, KB, experts=False)
    X1 = bp.option_matrix(fr, opts, KB, experts=False, extended=True, cards=True)
    assert X0.shape[1] == bp.N_FEATS and X1.shape[1] == bp.N_FEATS_XC
    assert np.allclose(X1[:, :bp.N_FEATS], X0)
    K = bp.N_FEATS_X
    assert not X1[0, K:].any()
    cv = lambda c: bp.card_vec(bp.card_ctx(fr, KB), {"card": c, "x": 170.0, "y": 480.0}, KB)
    assert cv("Valkyrie")[17] > 0 and cv("Valkyrie")[18] == 0
    assert cv("Knight")[18] > 0 and cv("Knight")[17] == 0
    assert bp.q_input(X1, bf.N_FEATS + bp.N_NEW + bp.N_CARD).shape[1] == bf.N_FEATS + bp.N_NEW + bp.N_CARD

# 2026-12-11 defense round: options no good player makes are never offered (tools/defense_bench.py measures them on replays)
def test_buildings_only_on_the_building_tiles():
    st = _state(elixir=8.0, hand=("Cannon", "Archers", "Musketeer", "Valkyrie"))
    for o in bo.options(st, KB)[1:]:
        if o["card"] == "Cannon":
            assert o["spot"] in bo.BUILDING_SPOTS, o


def test_support_goes_behind_our_tank_never_ahead():
    st = _state(elixir=8.0, hand=("Skeleton Dragons", "Archers", "Musketeer", "Valkyrie"))
    st["enemy_units"] = []
    st["friendly_units"] = [{"x": 150.0, "y": 600.0, "type": "P.E.K.K.A", "hp": 1.0}]
    opts = [o for o in bo.options(st, KB)[1:] if o["card"] == "Skeleton Dragons"]
    assert any(o["spot"] == "behind_tank_left" and o["y"] > 600.0 for o in opts)
    assert not any(bf.lane_of(o["x"]) == "left" and o["y"] < 600.0 - 15 for o in opts if not o["spot"].startswith("on_enemy_"))


def test_no_cycling_or_bridge_play_while_their_push_is_on_our_side():
    st = _state(elixir=8.0)
    st["enemy_units"] = [{"x": 150.0, "y": 560.0, "type": "Giant", "hp": 1.0}, {"x": 160.0, "y": 520.0, "type": "Musketeer", "hp": 1.0}]
    for o in bo.options(st, KB)[1:]:
        if bf.card_info(o["card"], KB)["kind"] != "spell":
            assert not o["spot"].startswith(("king_", "bridge_", "pocket_")), o


def test_shadow_options_are_never_picked(tmp_path):
    st = _state(elixir=8.0, hand=("Cannon", "Archers", "Musketeer", "Valkyrie"))
    p = _weights(tmp_path, seed=3, hold_bias=-50.0)
    r = bp.rank(st, KB, p, memory={})
    assert any((x["play"] or {}).get("shadow") for x in r)
    for x in r:
        if x["play"] is not None and not x["play"].get("shadow"):
            x["score"] -= 1000.0            # make every real option lose to the shadows
    r.sort(key=lambda x: -x["score"])
    got = bp.choose(r, bp.load(p), st, KB)
    assert got is None or not got["play"].get("shadow")


# 2026-12-12 learned placement (brain_place2 + crsim check in brain_policy.place)
def test_place2_features_cover_every_legal_tile():
    import brain_place2 as P2
    st = _state(elixir=8.0)
    fr = bp.frame_of(st)
    tiles, xy = P2.legal_tiles(fr)
    X = P2.features(fr, "Knight", tiles, KB)
    assert X.shape == (len(tiles), P2.N_FEATS) and np.isfinite(X).all() and len(tiles) > 150


def test_learned_place_keeps_a_legal_tile_and_the_card(tmp_path):
    import adv_place as AP
    from clash_recorder import tiles as T
    st = _state(elixir=8.0)
    play = {"card": "Knight", "cost": 3.0, "x": 150.0, "y": 560.0, "slot": 0, "spot": "on_enemy_left"}
    out = bp.place(st, dict(play), KB, {})
    assert out["card"] == "Knight" and out["slot"] == 0
    assert out.get("place") in ("menu", "learned")
    if out["place"] == "learned":
        c, r = T.ref_to_tile(out["x"], out["y"])
        assert AP.legal((int(round(c)), int(round(r))))
    else:
        assert (out["x"], out["y"]) == (play["x"], play["y"])


def test_spells_are_never_moved_by_learned_place():
    st = _state(elixir=8.0, hand=("Arrows", "Knight", "Musketeer", "Valkyrie"))
    play = {"card": "Arrows", "cost": 3.0, "x": 150.0, "y": 520.0, "slot": 0, "spot": "clump"}
    assert bp.place(st, dict(play), KB, {}) == play


def test_big_card_saves_when_calm_and_plays_at_cost():
    st = _state(elixir=4.0, hand=("P.E.K.K.A", "Knight", "Arrows", "Valkyrie"))
    st["enemy_units"] = []
    assert bp.big_card(st, KB)[0] == "P.E.K.K.A"
    out = bp.big_card_decision(st, KB, {"action": "play", "card": "Knight", "cost": 3.0}, {})
    assert out is not None and out.get("action") == "wait"
    st["elixir"] = 7.5
    out = bp.big_card_decision(st, KB, {"action": "wait"}, {})
    assert out is None or out.get("card") == "P.E.K.K.A"
