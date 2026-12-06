"""Brain version 2 (2026-12-07): option generator legality, feature length, rank() speed, the off-by-default override switch, and the
shadow note in play.Executor._brain_note never changing what is played."""
import copy
import json
import time
from pathlib import Path

import numpy as np

import adv_place as AP
import brain
import brain_feats as bf
import brain_options as bo
import play
from clash_recorder import tiles as T

ROOT = Path(__file__).resolve().parent.parent
KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
HAND = ("Knight", "Musketeer", "Arrows", "Cannon")


def _state(enemy=(), friendly=(), elixir=10.0, towers=None, loss=0.0):
    hand = [{"slot": i, "state": "card", "card": c, "cost": KB["cards"][c]["cost"] if c in KB["cards"] else 3} for i, c in enumerate(HAND)]
    return {"elixir": elixir, "t": 60.0, "game_t": 70.0, "hand": hand,
            "enemy_units": [{"x": x, "y": y, "type": tp, "hp": 1.0} for x, y, tp in enemy],
            "friendly_units": [{"x": x, "y": y, "type": tp, "hp": 1.0} for x, y, tp in friendly],
            "towers": towers or {"your_left": 1.0, "your_right": 1.0, "enemy_left": 1.0, "enemy_right": 1.0, "your_king": 1.0},
            "hp_loss_rate": {"your_left": loss, "your_right": 0.0},
            "opponent": {"elixir_est": 4.0, "last_deploy_t": 55.0, "recent": [{"t": 55.0, "cost": 3}]},
            "last_spend": {"t": 50.0}}


BOARDS = [_state(), _state(enemy=[(170.0, 470.0, "Giant"), (180.0, 450.0, "Musketeer")]),
          _state(enemy=[(400.0, 300.0, "Minions"), (410.0, 310.0, "Minions"), (420.0, 305.0, "Minions")], friendly=[(160.0, 350.0, "Knight")]),
          _state(towers={"your_left": 0.4, "your_right": 1.0, "enemy_left": 0.0, "enemy_right": 0.7, "your_king": 1.0}, elixir=6.0),
          _state(elixir=1.0)]


def test_options_are_legal_affordable_and_start_with_hold():
    for st in BOARDS:
        opts = bo.options(st, KB)
        assert opts[0] is None
        down = bo.down_lanes(bf.frame_from_state(st))
        for o in opts[1:]:
            assert o["cost"] <= st["elixir"] + 1e-6 and o["card"] in HAND
            spell = bf.card_info(o["card"], KB)["kind"] == "spell"
            assert AP.legal(T.ref_to_tile(o["x"], o["y"]), down, spell), o
            if not spell:
                assert o["y"] >= T.RIVER_BOTTOM_Y or o["spot"].startswith("pocket"), o


def test_spells_only_with_a_target_and_pocket_only_when_a_tower_is_down():
    quiet = bo.options(BOARDS[0], KB)
    assert not any(o["card"] == "Arrows" and o["spot"] in ("clump", "top_unit") for o in quiet[1:])
    swarm = bo.options(BOARDS[2], KB)
    assert any(o["card"] == "Arrows" and o["spot"] == "clump" for o in swarm[1:])
    assert not any(o["spot"].startswith("pocket") for o in swarm[1:])
    down = bo.options(BOARDS[3], KB)
    pockets = [o for o in down[1:] if o["spot"].startswith("pocket")]
    assert pockets and all(o["y"] < T.RIVER_TOP_Y and bf.lane_of(o["x"]) == "left" for o in pockets)
    assert not any(o["card"] == "Cannon" and o["spot"].startswith("pocket") for o in down[1:])
    assert bo.options(BOARDS[4], KB) == [None]           # 1 elixir: nothing affordable, only holding


def test_features_have_the_declared_length_and_are_finite_for_every_option():
    assert bf.N_FEATS == 2 * bf.N_LANE + bf.N_GLOBAL + bf.N_ACTION and bf.N_STATE == bf.N_FEATS - bf.N_ACTION
    for st in BOARDS:
        fr = bf.frame_from_state(st)
        bd = bf.board(fr, KB)
        for o in bo.options(st, KB) + [{"card": "No Such Card", "cost": None, "x": 300.0, "y": 500.0}]:
            v = bf.features(fr, o, KB, bd)
            assert v.shape == (bf.N_FEATS,) and np.isfinite(v).all()
            assert np.array_equal(v, bf.features(fr, o, KB))          # the shared board part changes nothing


def test_load_refuses_weights_of_another_feature_layout(tmp_path):
    p = tmp_path / "old.npz"
    np.savez(p, mu=np.zeros(75, np.float32), sd=np.ones(75, np.float32), n_feats=np.int32(75),
             w0=np.zeros((75, 3), np.float32), b0=np.zeros(3, np.float32))
    assert brain.load(p) is None
    assert brain.score(BOARDS[0], None, KB, path=p) is None and brain.rank(BOARDS[0], KB, path=p) == []


def _fake_weights(tmp_path):
    rng = np.random.default_rng(0)
    p = tmp_path / "w.npz"
    sizes = (bf.N_FEATS, 64, 32, 3)
    arrs = {"mu": np.zeros(bf.N_FEATS, np.float32), "sd": np.ones(bf.N_FEATS, np.float32), "n_feats": np.int32(bf.N_FEATS),
            "version": np.int32(bf.VERSION)}
    for i, (a, b) in enumerate(zip(sizes[:-1], sizes[1:])):
        arrs["w%d" % i], arrs["b%d" % i] = rng.normal(0, 0.1, (a, b)).astype(np.float32), np.zeros(b, np.float32)
    np.savez(p, **arrs)
    return p


def test_rank_is_sorted_covers_every_option_and_takes_under_5_ms(tmp_path):
    p = _fake_weights(tmp_path)
    for st in BOARDS:
        r = brain.rank(st, KB, path=p)
        assert len(r) == len(bo.options(st, KB)) and [x["value"] for x in r] == sorted((x["value"] for x in r), reverse=True)
    st = BOARDS[2]
    brain.rank(st, KB, path=p)
    times = []
    for _ in range(30):
        t0 = time.perf_counter()
        brain.rank(st, KB, path=p, extra=[{"card": "Knight", "cost": 3, "x": 170.0, "y": 500.0}])
        times.append(time.perf_counter() - t0)
    assert np.median(times) < 0.005, "rank() median %.1f ms" % (1000 * np.median(times))


def test_pick_is_off_by_default_and_never_on_a_busy_board(tmp_path):
    p = _fake_weights(tmp_path)
    assert brain.BRAIN_PICK is False and not brain.pick_enabled()
    mine = {"card": "Knight", "cost": 3, "x": 170.0, "y": 500.0}
    assert brain.pick(BOARDS[0], KB, mine) is None                       # switched off
    busy = BOARDS[1]
    assert not brain.quiet(busy)
    assert brain.pick(busy, KB, mine, brain.rank(busy, KB, path=p, extra=[mine]), force=True) is None


def _ex():
    return play.Executor(KB, None, "auto", True, lambda rec: None, lambda: 1)


def test_shadow_note_never_alters_the_play_or_the_state_and_never_raises(monkeypatch):
    ex = _ex()
    p = {"slot": 0, "card": "Knight", "cost": 3, "to_ref": [170.0, 500.0], "from_frame": (100.0, 800.0), "to_frame": (170.0, 500.0),
         "why": "test", "lane": "left"}
    for st in BOARDS:
        st0, p0 = copy.deepcopy(st), copy.deepcopy(p)
        note = ex._brain_note(st, p)
        assert st == st0 and p == p0
        assert set(note) <= {"explore", "brain"}
        if "brain" in note:
            b = note["brain"]
            assert 1 <= b["rank"] <= b["n_options"] + 1 and len(b["top"]) <= 3
            assert "would_pick" not in b or b["would_pick"]["on"] is False
        json.dumps(note)
    def boom(*a, **k):
        raise RuntimeError("scorer broke")
    monkeypatch.setattr(brain, "rank", boom)
    assert ex._brain_note(BOARDS[0], p) == {}
    assert ex._brain_note(BOARDS[0], {**p, "explore": "lane"}) == {"explore": "lane"}
    assert ex._brain_note({}, {"card": None}) == {}
