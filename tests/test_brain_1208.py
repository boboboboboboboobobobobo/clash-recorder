"""2026-12-08: paired explore logging, uncertainty-driven explore choice, per-match cap, brain.compare, tools/brain_status.py."""
import json
import sys
import time
from pathlib import Path

import numpy as np

import brain
import play
from clash_recorder import tiles

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import brain_data as bd  # noqa: E402
import brain_status as bs  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
WIN = {"left": 0, "top": 0, "width": 524, "height": 868}


def _state(units=None, loss=0.0, t=40.0):
    hand = [{"card": c, "cost": KB["cards"][c]["cost"]} for c in ("Knight", "Musketeer", "Fireball", "Valkyrie")]
    return {"elixir": 9.0, "t": t, "hand": hand, "enemy_units": units or [], "friendly_units": [], "towers": {},
            "hp_loss_rate": {"your_left": loss, "your_right": 0.0}}


def _plan():
    return [{"slot": 0, "card": "Knight", "cost": 3, "to_ref": [150.0, 520.0], "from_frame": (100.0, 800.0), "to_frame": (150.0, 520.0),
             "why": "test", "lane": "left"}]


def _ex(p=1.0):
    ex = play.Executor(KB, None, "auto", True, lambda rec: None, lambda: 1)
    ex.explore_p = p
    return ex


def test_explore_logs_the_advisors_original_play_alongside():
    for seed in range(20):
        ex = _ex()
        ex.rng.seed(seed)
        q = ex._explore(_state(), _plan(), WIN, 0.0)[0]
        assert q["orig"]["card"] == "Knight" and q["orig"]["slot"] == 0 and q["orig"]["to_ref"] == [150.0, 520.0]
        assert q["explore_pick"]["how"] in ("uncertain", "uniform") and q["explore_pick"]["n_alt"] == 3   # Musketeer, Valkyrie, other lane
        note = ex._brain_note(_state(), q)
        assert note["explore"] == q["explore"] and note["orig"] == q["orig"] and note["explore_pick"] == q["explore_pick"]
    assert "orig" not in _ex()._brain_note(_state(), _plan()[0])        # an ordinary play carries no pair


def test_greedy_explore_takes_the_alternative_the_ensemble_is_least_sure_of(monkeypatch):
    monkeypatch.setattr(play, "EXPLORE_GREEDY", 1.0)
    # candidates in order: Musketeer (card), Valkyrie (card), other lane
    for k_best, scores in ((1, [0.0, 0.3, 0.1]), (2, [0.0, 0.1, 0.5]), (0, [0.4, 0.1, 0.1])):
        monkeypatch.setattr(brain, "compare", lambda st, kb, base, alts, s=scores: [{"adv": 0.0, "unc": u, "n": 3} for u in s])
        q = _ex()._explore(_state(), _plan(), WIN, 0.0)[0]
        assert q["explore_pick"]["how"] == "uncertain"
        assert (q["card"], q["explore"]) == [("Musketeer", "card"), ("Valkyrie", "card"), ("Knight", "lane")][k_best]
    # a big predicted disagreement with the advisor counts too
    monkeypatch.setattr(brain, "compare", lambda st, kb, base, alts: [{"adv": a, "unc": 0.0, "n": 3} for a in (0.05, -0.6, 0.1)])
    assert _ex()._explore(_state(), _plan(), WIN, 0.0)[0]["card"] == "Valkyrie"


def test_without_a_scorer_the_choice_is_uniform_and_still_covers_both_kinds(monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("no weights")
    monkeypatch.setattr(brain, "compare", broken)
    seen = set()
    for seed in range(40):
        ex = _ex()
        ex.rng.seed(seed)
        q = ex._explore(_state(), _plan(), WIN, 0.0)[0]
        assert q["explore_pick"]["how"] == "uniform"
        seen.add(q["explore"])
    assert seen == {"card", "lane"}


def test_at_most_max_per_match_and_the_count_resets_with_a_new_match():
    ex = _ex()
    n = sum(1 for _ in range(10) if ex._explore(_state(), _plan(), WIN, 0.0)[0].get("explore"))
    assert n == play.EXPLORE_MAX_PER_MATCH
    ex.m = ex._new_match_counters()
    assert ex._explore(_state(), _plan(), WIN, 0.0)[0].get("explore")


def test_safety_conditions_unchanged_even_when_greedy(monkeypatch):
    monkeypatch.setattr(play, "EXPLORE_GREEDY", 1.0)
    monkeypatch.setattr(brain, "compare", lambda st, kb, base, alts: [{"adv": 1.0, "unc": 1.0, "n": 3} for _ in alts])
    far = [{"x": 300.0, "y": 60.0, "type": "Archers"}]                   # any live enemy unit anywhere, even deep in their half
    for st in (_state(far), _state([{"x": 150.0, "y": 420.0}]), _state(loss=20.0), _state(t=10.0), _state(t=play.EXPLORE_UNTIL_S)):
        plan = _plan()
        assert _ex()._explore(st, plan, WIN, 0.0) is plan
    spell = [{**_plan()[0], "card": "Fireball", "slot": 2}]
    assert _ex()._explore(_state(), spell, WIN, 0.0) is spell
    two = _plan() * 2
    assert _ex()._explore(_state(), two, WIN, 0.0) is two
    assert play.EXPLORE_FROM_S == 30.0 and play.EXPLORE_UNTIL_S == 150.0 and play.EXPLORE_CLEAR_Y == 300.0
    assert brain.BRAIN_PICK is False


def test_compare_shapes_spread_and_speed(tmp_path):
    assert brain.compare(_state(), KB, {"card": "Knight", "cost": 3, "x": 150.0, "y": 520.0}, [{"card": "Valkyrie", "cost": 4, "x": 150.0, "y": 520.0}],
                         paths=[tmp_path / "none.npz"]) == []
    if brain.load() is None:
        return
    base = {"card": "Knight", "cost": 3, "x": 150.0, "y": 520.0}
    alts = [{"card": "Valkyrie", "cost": 4, "x": 150.0, "y": 520.0}, dict(base, x=2 * float(tiles.CENTRE_X) - 150.0)]
    one = brain.compare(_state(), KB, base, alts, paths=[brain.WEIGHTS, brain.WEIGHTS])
    assert len(one) == 2 and all(r["unc"] == 0.0 and np.isfinite(r["adv"]) for r in one)
    brain.compare(_state(), KB, base, alts)                      # loads the extra-seed nets once
    t0 = time.perf_counter()
    for _ in range(20):
        brain.compare(_state(), KB, base, alts)
    assert (time.perf_counter() - t0) / 20 < 0.005


def test_rank_still_under_5_ms():
    if brain.load() is None:
        return
    st = _state([{"x": 150.0, "y": 450.0, "type": "Giant"}])
    brain.rank(st, KB)
    t0 = time.perf_counter()
    for _ in range(20):
        brain.rank(st, KB)
    assert (time.perf_counter() - t0) / 20 < 0.005


def test_brain_data_rebuilds_or_reads_the_original_play():
    play_ = {"card": "Valkyrie", "cost": 4.0, "x": 150.0, "y": 520.0}
    o = bd.explore_orig({"explore": "card", "why": "trying Valkyrie where the plan had Knight"}, play_, KB)
    assert o["card"] == "Knight" and (o["x"], o["y"]) == (150.0, 520.0) and o["src"] == "rebuilt"
    o = bd.explore_orig({"explore": "lane"}, play_, KB)
    assert o["card"] == "Valkyrie" and abs(o["x"] - (2 * float(tiles.CENTRE_X) - 150.0)) < 0.11
    o = bd.explore_orig({"explore": "card", "orig": {"card": "Knight", "slot": 0, "to_ref": [140.0, 510.0]}}, play_, KB)
    assert o["src"] == "logged" and (o["x"], o["y"]) == (140.0, 510.0)


def test_status_go_no_go_threshold():
    good = {"explore": {"n": 240, "acc": 0.65, "acc_ci": [0.59, 0.71], "corr": 0.2, "corr_ci": [0.05, 0.33]},
            "general": {"ours": {"adds": 0.25, "adds_control": 0.22}}}
    assert bs.go_no_go(good)[0]
    for k, v in (("n", 150), ("acc", 0.58), ("acc_ci", [0.48, 0.66]), ("corr_ci", [-0.02, 0.3])):
        bad = json.loads(json.dumps(good))
        bad["explore"][k] = v
        assert not bs.go_no_go(bad)[0]
    assert not bs.go_no_go({})[0]
