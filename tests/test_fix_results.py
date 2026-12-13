import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("fix_results", ROOT / "tools" / "fix_results.py")
fr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fr)


def tl(n, yk=1.0, ek=1.0, yl=1.0, yr=1.0, el=1.0, er=1.0, gt=100.0):
    rows = []
    for i in range(n):
        rows.append({"t": i, "game_t": gt - n + i,
                     "towers": {"your_left": yl, "your_right": yr, "enemy_left": el, "enemy_right": er,
                                "your_king": yk, "enemy_king": ek}})
    return rows


S = {"duration_s": 120.0}


def test_our_king_nearly_dead_is_a_loss():
    p = fr.propose(S, tl(10, yk=0.02, ek=0.8), {})
    assert (p["result"], p["confidence"], p["rule"]) == ("loss", "medium", "king")


def test_enemy_king_nearly_dead_is_a_win():
    p = fr.propose(S, tl(10, yk=0.9, ek=0.0), {})
    assert (p["result"], p["rule"]) == ("win", "king")


def test_king_at_old_risk_limit_is_not_a_loss():
    # 0.13 was "three crowns not ruled out" before; 0.13 > KING_RISK so the king rule stays quiet
    p = fr.propose(S, tl(10, yk=0.13, ek=0.8), {})
    assert p["result"] == "unknown"


def test_both_kings_low_stays_unknown():
    p = fr.propose(S, tl(10, yk=0.01, ek=0.02), {})
    assert p["result"] == "unknown" and any("both kings" in n for n in p["notes"])


def test_king_rule_not_used_when_we_hold_two_crowns():
    rows = tl(10, yk=0.02, ek=0.8, el=None, er=None)
    rows[0]["towers"].update(enemy_left=0.5, enemy_right=0.5)      # seen, then gone for the last samples
    p = fr.propose(S, rows, {})
    assert p["result"] == "unknown"


def test_short_or_empty_matches_never_decided():
    assert fr.propose({"duration_s": 5.0}, tl(10, yk=0.0, ek=0.9), {})["result"] == "unknown"
    assert fr.propose(S, [], {})["result"] == "unknown"


def test_hint_wins_over_everything_and_is_high():
    p = fr.propose(S, tl(10, yk=0.0, ek=0.9), {"result_hint": "win"})
    assert (p["result"], p["confidence"], p["rule"]) == ("win", "high", "banner")


def test_tower_rule_uses_tighter_king_limit():
    # two enemy princess towers destroyed, our king at 0.13: archive said unknown (king risk 0.15), now a win
    rows = tl(10, yk=0.13, ek=0.9, el=None, er=None)
    rows[0]["towers"].update(enemy_left=0.5, enemy_right=0.5)
    p = fr.propose(S, rows, {})
    assert (p["result"], p["rule"]) == ("win", "tower")
    assert fr.archive.KING_RISK_HP == 0.15                         # the module constant is restored


def test_report_apply_moves_only_confident_and_backs_up(tmp_path):
    st = tmp_path / "state"
    for name in ("a_m1", "b_m1"):
        d = st / "matches" / "unknown" / name
        d.mkdir(parents=True)
        (d / "summary.json").write_text(json.dumps({"name": name, "result": "unknown", "pile": "unknown",
                                                    "result_source": None, "result_confidence": None,
                                                    "result_notes": [], "wall_start": 1, "duration_s": 100,
                                                    "crowns": {}, "cards_played_total": 0}), encoding="utf-8")
    rows = [{"name": "a_m1", "proposal": "loss", "confidence": "medium", "rule": "king", "evidence": ["x"], "notes": []},
            {"name": "b_m1", "proposal": "win", "confidence": "low", "rule": "clock", "evidence": ["y"], "notes": []}]
    moved = fr.apply(rows, st / "matches", st, "medium")
    assert moved == ["a_m1"]
    s = json.loads((st / "matches" / "loss" / "a_m1" / "summary.json").read_text(encoding="utf-8"))
    assert s["result"] == "loss" and s["result_source"] == "fix_results:king" and s["result_before"]["result"] == "unknown"
    assert (st / "matches" / "unknown" / "b_m1").exists()
    assert list((st / "backups").glob("*-fix_results/a_m1_summary.json"))


def test_main_without_apply_changes_nothing(tmp_path):
    st = tmp_path / "state"
    d = st / "matches" / "unknown" / "c_m1"
    d.mkdir(parents=True)
    (d / "summary.json").write_text(json.dumps({"name": "c_m1", "duration_s": 100}), encoding="utf-8")
    (d / "timeline.jsonl").write_text("\n".join(json.dumps(r) for r in tl(10, yk=0.0, ek=0.9)), encoding="utf-8")
    assert fr.main(["--state", str(st), "--no-frames"]) == 0
    assert (d / "summary.json").exists() and not (st / "matches" / "loss").exists()
    rep = json.loads((st / "fix_results_report.json").read_text(encoding="utf-8"))
    assert rep["rows"][0]["proposal"] == "loss"
