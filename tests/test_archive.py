import json
from pathlib import Path

from clash_recorder import archive as ar
from clash_recorder.archive import archive_all, archive_match, decide_result, tower_crowns

RUN = "20260101-000000"


def tl(towers_list):
    return [{"run": RUN, "match": 1, "t": i * 0.3, "elixir": 5.0 + i % 3, "towers": t} for i, t in enumerate(towers_list)]


FULL = {"enemy_left": 0.9, "enemy_right": 0.9, "your_left": 0.9, "your_right": 0.9, "enemy_king": None, "your_king": None}


def gone(**kw):
    return {**FULL, **kw}


def write(path: Path, recs):
    path.write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")


def make_state(tmp_path, end_extra=None, towers=None, duration=60.0):
    st = tmp_path / "state"
    (st / "ends").mkdir(parents=True)
    end = {"run": RUN, "type": "match_end", "match": 1, "duration_s": duration, "wall": 1100.0}
    end.update(end_extra or {})
    write(st / "events.jsonl", [
        {"run": RUN, "type": "match_start", "match": 1, "wall": 1000.0},
        {"run": RUN, "type": "card_played", "match": 1, "t": 5, "card": "Giant"},
        {"run": RUN, "type": "card_played", "match": 1, "t": 9, "card": None},
        {"run": RUN, "type": "enemy_deploy", "match": 1, "t": 10, "units": 2, "assumed_cost": 3},
        {"run": RUN, "type": "match_start", "match": 2, "wall": 1200.0},  # unfinished
        end])
    seq = towers if towers is not None else [FULL] * 5
    write(st / "timeline.jsonl", tl(seq) + [{"run": RUN, "match": 2, "t": 0, "elixir": 1, "towers": FULL}])
    write(st / "units.jsonl", [{"run": RUN, "match": 1, "t": 1, "units": []}, {"run": "other", "match": 1, "t": 1}])
    write(st / "exec_log.jsonl", [
        {"wall": 1050.0, "event": "batch", "dry_run": True, "plays": [{"card": "Knight"}]},
        {"wall": 5000.0, "event": "batch", "plays": [{"card": "Knight"}]}])
    for i, s in enumerate(ar.FRAME_ORDER):
        (st / "ends" / f"{RUN}_m1_{s}.jpg").write_bytes(b"x" * (i + 1))
    return st


def test_hint_and_slices_and_summary(tmp_path):
    st = make_state(tmp_path, {"result_hint": "three_crown_win", "you_crowns": 3})
    s = archive_match(st, RUN, 1)
    d = st / "matches" / "win" / f"{RUN}_m1"
    assert s["result"] == "win" and s["result_source"] == "match_end.result_hint"
    assert json.loads((d / "summary.json").read_text())["cards_played"] == {"Giant": 1}
    assert s["cards_played_unnamed"] == 1 and s["opponent_deploys"] == {"count": 1, "units": 2, "assumed_cost_sum": 3}
    assert s["executor"]["plays"] == 1 and s["executor"]["dry_run_batches"] == 1
    assert len((d / "units.jsonl").read_text().splitlines()) == 1  # other run's line excluded
    assert len((d / "timeline.jsonl").read_text().splitlines()) == 5
    assert sorted(p.name for p in d.glob("*.jpg")) == sorted(f"{x}.jpg" for x in ar.FRAME_ORDER)
    assert s["our_elixir"]["samples"] == 5


def test_unfinished_match_not_archived(tmp_path):
    st = make_state(tmp_path)
    assert archive_match(st, RUN, 2) is None


def test_backfill_idempotent_and_moves_pile(tmp_path):
    st = make_state(tmp_path)
    out, incomplete = archive_all(st)
    assert len(out) == 1 and incomplete == 1 and out[0]["result"] == "unknown"
    assert (st / "matches" / "unknown" / f"{RUN}_m1").is_dir()
    archive_all(st)
    idx = [json.loads(x) for x in (st / "matches" / "index.jsonl").read_text().splitlines()]
    assert len(idx) == 1
    # a hint appears later: the match moves piles, no duplicate left behind
    ev = [json.loads(x) for x in (st / "events.jsonl").read_text().splitlines()]
    for e in ev:
        if e["type"] == "match_end":
            e["result_hint"] = "loss"
    write(st / "events.jsonl", ev)
    archive_all(st)
    assert not (st / "matches" / "unknown" / f"{RUN}_m1").exists()
    assert (st / "matches" / "loss" / f"{RUN}_m1").is_dir()
    assert len((st / "matches" / "index.jsonl").read_text().splitlines()) == 1


def test_tower_inference_win_loss_and_unknown():
    win = tl([FULL, FULL] + [gone(enemy_left=None)] * 3)
    r = decide_result({}, win, None, 90)
    assert r["result"] == "win" and r["source"] == "tower_hp_inferred"
    loss = tl([FULL, FULL] + [gone(your_right=None)] * 3)
    assert decide_result({}, loss, None, 90)["result"] == "loss"
    both = tl([FULL] * 2 + [gone(enemy_left=None, your_right=None)] * 3)
    assert decide_result({}, both, None, 90)["result"] == "unknown"      # equal crowns are never a draw
    assert decide_result({}, tl([FULL] * 5), None, 90)["result"] == "unknown"


def test_never_guess_short_or_unseen():
    win = tl([FULL, FULL] + [gone(enemy_left=None)] * 3)
    assert decide_result({}, win, None, 5)["result"] == "unknown"        # too short
    never_seen = tl([gone(enemy_left=None)] * 5)
    assert tower_crowns(never_seen)["you_lo"] == 0                       # null from the start is not a kill
    assert decide_result({}, [], None, 90)["result"] == "unknown"


def test_king_at_risk_widens_bound_and_missing_king_not_destroyed():
    risky = tl([FULL, gone(your_king=0.05)] + [gone(enemy_left=None, your_king=0.05)] * 3)
    assert decide_result({}, risky, None, 90)["result"] == "unknown"
    assert tower_crowns(tl([FULL] * 3))["you_lo"] == 0


def test_banner_lower_values_are_not_a_result():
    both = tl([FULL] * 2 + [gone(enemy_left=None, your_right=None)] * 3)
    assert decide_result({"you_crowns": 1}, both, None, 90)["result"] == "unknown"
    r = decide_result({"you_crowns": 0}, tl([FULL] * 5), 3, 90)
    assert r["result"] == "win" and r["source"] == "crown_banner_3"


def test_frame_cap(tmp_path, monkeypatch):
    st = make_state(tmp_path, {"result_hint": "win"})
    monkeypatch.setattr(ar, "MAX_FRAMES", 2)
    s = archive_match(st, RUN, 1)
    assert len(s["frames"]) == 2


def test_enemy_three_crowns_is_a_loss_only_with_score_confirmation():
    ev = {"enemy_popup": 3, "enemy_score_3": True}
    r = decide_result({"you_crowns": 0}, tl([FULL] * 3), None, 31.8, ev)
    assert r["result"] == "loss" and r["source"] == "crown_banner_enemy_3"
    assert r["crowns"]["opponent_min"] == 3
    for weak in ({"enemy_popup": 3, "enemy_score_3": False}, {"enemy_popup": 2, "enemy_score_3": True}):
        assert decide_result({"you_crowns": 0}, tl([FULL] * 3), None, 31.8, weak)["result"] == "unknown"


def test_end_screen_win_loss_symmetric_and_ties_unknown():
    assert decide_result({}, [], None, 90, {"end": (1, 0)})["result"] == "win"
    r = decide_result({}, [], None, 90, {"end": (0, 2)})
    assert r["result"] == "loss" and r["source"] == "crown_banner_end"
    assert decide_result({}, [], None, 90, {"end": (1, 1)})["result"] == "unknown"


def test_conflicting_banner_readings_stay_unknown():
    r = decide_result({}, tl([FULL] * 3), 3, 90, {"enemy_popup": 3, "enemy_score_3": True})
    assert r["result"] == "unknown" and any("conflict" in n for n in r["notes"])


def test_real_frames_filed_by_archive(tmp_path):
    import shutil
    from clash_recorder.analyze import load_config
    root = Path(__file__).resolve().parent.parent
    cfg = load_config(root / "config.json")
    fix = Path(__file__).resolve().parent / "fixtures"

    def run(frames):
        st = make_state(tmp_path / str(len(list(tmp_path.iterdir()))), {"you_crowns": 0})
        for suffix, fx in frames:
            shutil.copyfile(fix / fx, st / "ends" / f"{RUN}_m1_{suffix}.jpg")
        return archive_match(st, RUN, 1, cfg)

    loss = run([("after_first", "result_enemy_popup_score_1.jpg"), ("after_2s", "result_enemy_3_loss.jpg")])
    assert loss["result"] == "loss" and loss["result_source"] == "crown_banner_enemy_3"
    assert run([("after_first", "result_enemy_popup_score_1.jpg")])["result"] == "unknown"   # score still 1
    assert run([("after_2s", "result_enemy_popup_score_covered.jpg")])["result"] == "unknown"  # score covered
    win = run([("after_grace", "result_end_screen_1_0.jpg")])
    assert win["result"] == "win" and win["result_source"] == "crown_banner_end"
    assert win["crowns"]["you_min"] == 1 and win["crowns"]["opponent_max"] == 0
