"""Brain version 3 (2026-12-07): the hand_known flag, the mirrored opponent rows (brain_feats.mirror_frame, tools/brain_data.mirror_label /
opp_card), and brain.load refusing version-2 weights."""
import json
import sys
from pathlib import Path

import numpy as np

import brain
import brain_feats as bf
from clash_recorder import tiles as T

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import brain_data as bd  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
FRAME = {"elixir": 7.0, "opp_elixir": 3.0, "t": 80.0, "opp_spent": 4.0, "since_ours": 2.0, "since_theirs": 9.0,
         "towers": {"your_left": 0.5, "your_right": 1.0, "enemy_left": 0.9, "enemy_right": 0.0, "your_king": 1.0, "enemy_king": 0.8},
         "loss": {"your_left": 30.0, "enemy_left": 0.0},
         "units": [{"team": "enemy", "x": 170.0, "y": 470.0, "hp": 1.0, "type": "Giant", "air": False},
                   {"team": "friendly", "x": 400.0, "y": 300.0, "hp": 0.5, "type": "Knight", "air": False}],
         "hand": [{"card": "Knight", "cost": 3}, {"card": "Arrows", "cost": 3}]}


def test_version_3_layout_and_hand_flag():
    assert bf.VERSION >= 3 and bf.N_GLOBAL == 17 and bf.N_FEATS == 2 * bf.N_LANE + bf.N_GLOBAL + bf.N_ACTION
    g = bf.board(FRAME, KB)["g"]
    assert len(g) == bf.N_GLOBAL and g[-1] == 1.0 and any(g[10:16])
    m = bf.board(dict(FRAME, hand_known=False), KB)["g"]
    assert m[-1] == 0.0 and not any(m[10:16])


def test_arena_mirrors_about_the_river():
    for side in ("left", "right", "king"):
        a = T.TOWERS["own_" + side]
        b = T.TOWERS["enemy_" + side]
        ya = T.tile_to_ref(0, (a[2] + a[3]) / 2.0)[1]
        yb = T.tile_to_ref(0, (b[2] + b[3]) / 2.0)[1]
        assert abs(bf.mirror_y(ya) - yb) < 0.5


def test_mirror_frame_swaps_sides_and_hides_the_hand():
    m = bf.mirror_frame(FRAME, our_spent=5.0)
    assert m["elixir"] == 3.0 and m["opp_elixir"] == 7.0 and m["opp_spent"] == 5.0
    assert m["since_ours"] == 9.0 and m["since_theirs"] == 2.0 and m["hand_known"] is False and m["hand"] == []
    assert m["towers"]["your_right"] == 0.0 and m["towers"]["enemy_left"] == 0.5 and m["towers"]["your_king"] == 0.8
    assert m["loss"]["enemy_left"] == 30.0
    giant = next(u for u in m["units"] if u["type"] == "Giant")
    assert giant["team"] == "friendly" and abs(giant["y"] - (2 * bf.RIVER_Y - 470.0)) < 0.2 and giant["x"] == 170.0
    twice = bf.mirror_frame(dict(m, hand=FRAME["hand"], hand_known=True), 4.0)
    assert twice["towers"] == FRAME["towers"] and [u["y"] for u in twice["units"]] == [u["y"] for u in FRAME["units"]]
    v = bf.features(m, {"card": None, "cost": 4.0, "x": 170.0, "y": bf.mirror_y(250.0)}, KB)
    assert v.shape == (bf.N_FEATS,) and np.isfinite(v).all()


def test_mirror_label_and_opponent_card():
    lab = {"dmg": {"your_left": [1, 2], "your_right": [0, 0], "enemy_left": [5, 6], "enemy_right": [0, 9]},
           "rev": {"your_left": True, "your_right": False, "enemy_left": False, "enemy_right": False},
           "el": {"ours0": 4.0, "opp0": 6.0, "ours12": 5.0, "opp12": 2.0, "spent_ours12": 3.0, "spent_opp12": 8.0, "spent_opp_left12": 1.0}}
    m = bd.mirror_label(lab)
    assert m["dmg"]["your_left"] == [5, 6] and m["dmg"]["enemy_left"] == [1, 2] and m["rev"]["enemy_left"] is True
    assert m["el"] == {"opp0": 4.0, "ours0": 6.0, "opp12": 5.0, "ours12": 2.0, "spent_opp12": 3.0, "spent_ours12": 8.0}
    assert bd.opp_card({"card": "Giant", "types": ["Knight"]}) == "Giant"
    assert bd.opp_card({"types": ["Goblins", "Goblins"]}) == "Goblins"
    assert bd.opp_card({"types": ["Goblins", "Archers"]}) is None and bd.opp_card({"types": []}) is None


def test_load_refuses_version_2_weights(tmp_path):
    p = tmp_path / "v2.npz"
    n = bf.N_FEATS
    np.savez(p, mu=np.zeros(n, np.float32), sd=np.ones(n, np.float32), n_feats=np.int32(n), version=np.int32(2),
             w0=np.zeros((n, 3), np.float32), b0=np.zeros(3, np.float32))
    assert brain.load(p) is None


def test_version_4_card_matchup_features():
    """v4 (2026-12-08): the action block ends with spell kill value / share / swarm count and the troop duel against the nearest enemy."""
    assert bf.VERSION == 4 and bf.N_ACTION == 44
    fr = {"elixir": 7, "t": 60, "towers": {}, "loss": {}, "opp_spent": 0,
          "units": [{"team": "enemy", "x": 200, "y": 470, "hp": 1.0, "type": "Hog Rider"}]}
    knight = bf.features(fr, {"card": "Knight", "cost": 3, "x": 200, "y": 460}, KB)
    pekka = bf.features(fr, {"card": "Mini P.E.K.K.A", "cost": 4, "x": 200, "y": 460}, KB)
    assert len(knight) == bf.N_FEATS
    assert pekka[-5] < knight[-5]          # the Mini P.E.K.K.A kills the Hog Rider faster than the Knight
    hold = bf.features(fr, None, KB)
    assert not any(hold[-8:])
