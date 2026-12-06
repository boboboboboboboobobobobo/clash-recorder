"""Per-match table and aggregate win rate from the archived matches (read-only).

    python tools/match_report.py --since 20261205            # runs whose name is >= 20261205
    python tools/match_report.py --since 20261205-185706 --until 20261206
    python tools/match_report.py --since 20261204 --no-table  # aggregates only
    python tools/match_report.py --since 20261204 --csv out.csv

Reads state/matches/{win,loss,draw,unknown}/<run>_m<n>/ (summary.json, events.jsonl, timeline.jsonl) and, unless
--no-exec is given, state/exec_log.jsonl for the reason of each play. Writes nothing except the optional --csv.

What the columns mean
---------------------
result   archive result; a trailing * means it was "unknown" in the archive and inferred here (see infer_result).
flag     ok     full match, usable for comparisons
         late   the recording started with a tower already damaged or gone (the bot missed the start)
         frag   shorter than 60 s (tail of a match the recorder joined late)
         stop   the executor was stopped during the match and made no play afterwards
         nobot  the executor made no play at all
         unk    result could not be decided
gend     game clock (s) at the last sample; 180 = end of regulation, later = overtime
cr       crowns us-them (tower bars and banners; a 3 for them when our king tower died)
spent    elixir of the cards the recorder saw us play (cards.json cost; 3.5 for an unnamed card)
leak     elixir lost at the cap (seconds at >= 9.7 elixir divided by the regeneration period of that phase)
wc       win-condition cards played (WIN_CONDITIONS); wc/m per minute
att/def  elixir played for attack / for defence, from the executor's reasons (needs the exec log)
lost1    game clock when our first princess tower fell, and its lane
dealt, took   princess-tower hit points removed, left/right lane
took60   hit points our princess towers had lost at game clock 60 s

Aggregates use the "ok" matches only, unless --all is given.
"""
from __future__ import annotations

import argparse
import bisect
import csv
import json
import statistics as st
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PILES = ("win", "loss", "draw", "unknown")
OUR = ("your_left", "your_right")
THEIR = ("enemy_left", "enemy_right")
WIN_CONDITIONS = {"Battle Ram", "Giant", "Hog Rider", "Royal Giant", "Balloon", "Goblin Barrel", "Miner",
                  "Royal Hogs", "Ram Rider", "Golem", "Wall Breakers", "Graveyard"}
CAP_ELIXIR = 9.7
DEFAULT_MAX = {"enemy": 2184, "your": 2030}
# reason fragments (advise.py wording) that mark a play as an attack or as a spend-at-the-cap play
ATTACK_WORDS = ("starvation", "tempo", "support: our", "counter-push", "surviving unit is at the bridge",
                "fallback: slot", "pocket", "OVERRIDE: enemy", "tower is at", "push spell", "punish",
                "behind on crowns", "finish", "open lane", "round 28", "cardlogic offence")
CAP_WORDS = ("at the cap", "would leak", "play-everything")


def read_jsonl(path: Path):
    if not path.exists():
        return
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                yield json.loads(line)
            except ValueError:
                continue


def load_costs() -> dict:
    try:
        cards = json.load(open(ROOT / "cards.json", encoding="utf-8")).get("cards", {})
    except (OSError, ValueError):
        return {}
    out = {}
    for name, rec in cards.items():
        if isinstance(rec, dict):
            for key in ("cost", "elixir"):
                if isinstance(rec.get(key), (int, float)):
                    out[name] = rec[key]
                    break
    return out


def regen_period(game_t: float) -> float:
    """Seconds per elixir: single until 2:00, double until 1:00 of overtime, triple after (assumed)."""
    return 2.8 if game_t < 120 else (1.4 if game_t < 240 else 0.93)


def play_category(why: str) -> str:
    head = why.split("(was")[0]
    if any(w in head for w in CAP_WORDS):
        return "cap"
    if any(w in head for w in ATTACK_WORDS):
        return "att"
    return "def"


def load_exec(state: Path, wall_min: float) -> list[dict]:
    """Executor batches (real plays) and stop events at or after wall_min, in time order."""
    out = []
    for rec in read_jsonl(state / "exec_log.jsonl"):
        if rec.get("wall", 0) < wall_min:
            continue
        ev = rec.get("event")
        if ev == "stop" or (ev == "batch" and not rec.get("dry_run")):
            out.append(rec)
    out.sort(key=lambda r: r["wall"])
    return out


def tower_tracks(timeline: list[dict]) -> dict:
    """Per princess tower: max, time it was destroyed (None if alive), cleaned hit-point series [(t, hp)]."""
    res = {}
    ts = [r["t"] for r in timeline]
    first = timeline[0].get("towers_abs") or {}
    king_seen_at_start = first.get("your_king") is not None
    for key in OUR + THEIR:
        side = key.split("_")[0]
        raw = [(r.get("towers_abs") or {}).get(key) for r in timeline]
        mx = None
        for r in timeline:
            mx = (r.get("towers_max") or {}).get(side + "_princess")
            if mx:
                break
        mx = mx or DEFAULT_MAX[side]
        # destroyed = a trailing run of None/0 holding at least three zeros
        i, zeros = len(raw) - 1, 0
        while i >= 0 and (raw[i] is None or raw[i] == 0):
            zeros += raw[i] == 0
            i -= 1
        dead_t = ts[i + 1] if zeros >= 3 and i + 1 < len(ts) else None
        if side == "your" and raw[0] is None and king_seen_at_start:
            dead_t = 0.0            # gone before the recording began
        series, cur = [], mx
        for j, t in enumerate(ts):
            if dead_t is not None and t >= dead_t:
                cur = 0
            else:
                window = [x for x in raw[max(0, j - 2):j + 3] if x]
                if window:
                    cur = min(cur, min(st.median(window), mx))
            series.append((t, cur))
        res[key] = {"max": mx, "dead_t": dead_t, "series": series, "final": series[-1][1],
                    "start": raw[0]}
    return res


def hp_at(track: dict, t: float) -> float:
    hp = track["max"]
    for tt, v in track["series"]:
        if tt > t:
            break
        hp = v
    return hp


def infer_result(pile: str, crowns: dict, us: int, them: int, game_end: float, towers: dict) -> tuple[str, bool]:
    """Archive result, or for an 'unknown' one a result inferred from banners and final tower state.
    Rules, in order: the enemy pop-up showed 3 crowns -> loss; our banner showed 3 -> win; the match reached the
    end of regulation with unequal crowns -> the side with more; equal crowns at the end of overtime -> the side
    whose weakest standing princess tower has more hit points (tiebreak). Otherwise it stays unknown."""
    if pile != "unknown":
        return pile, False
    you_b, opp_b = crowns.get("you_banner") or 0, crowns.get("opponent_banner") or 0
    if opp_b == 3:
        return "loss", True
    if you_b == 3:
        return "win", True
    if us != them and game_end >= 170:
        return ("win" if us > them else "loss"), True
    if us == them and game_end >= 295:
        theirs = [towers[k]["final"] for k in THEIR if towers[k]["dead_t"] is None] or [0]
        ours = [towers[k]["final"] for k in OUR if towers[k]["dead_t"] is None] or [0]
        if min(theirs) != min(ours):
            return ("win" if min(theirs) < min(ours) else "loss"), True
    return "unknown", False


def analyse(match_dir: Path, pile: str, costs: dict, execs: list[dict] | None, exec_walls: list[float]) -> dict | None:
    try:
        summary = json.load(open(match_dir / "summary.json", encoding="utf-8"))
    except (OSError, ValueError):
        return None
    timeline = [r for r in read_jsonl(match_dir / "timeline.jsonl") if isinstance(r.get("t"), (int, float))]
    if not timeline:
        return None
    events = list(read_jsonl(match_dir / "events.jsonl"))
    dur = summary.get("duration_s") or timeline[-1]["t"]
    offset = (timeline[0].get("game_t") or 9.8) - timeline[0]["t"]     # game clock = t + offset
    game_end = timeline[-1]["t"] + offset
    towers = tower_tracks(timeline)

    # crowns
    crowns = summary.get("crowns") or {}
    us = sum(towers[k]["dead_t"] is not None for k in THEIR)
    them = sum(towers[k]["dead_t"] is not None for k in OUR)
    you_b, opp_b = crowns.get("you_banner") or 0, crowns.get("opponent_banner") or 0
    us, them = max(us, you_b if you_b <= 3 else 0), max(them, opp_b if opp_b <= 3 else 0)
    result, inferred = infer_result(pile, crowns, us, them, game_end, towers)
    if result == "loss" and game_end < 170:
        them = 3
    if result == "win" and game_end < 170 and pile == "win":
        us = 3

    # elixir
    cap_s = leak = 0.0
    samples = []
    for a, b in zip(timeline, timeline[1:]):
        dt = min(b["t"] - a["t"], 1.5)
        e = a.get("elixir")
        if not isinstance(e, (int, float)):
            continue
        samples.append(e)
        if e >= CAP_ELIXIR:
            cap_s += dt
            leak += dt / regen_period(a["t"] + offset)
    played = [e for e in events if e.get("type") == "card_played"]
    spent = sum(costs.get(e.get("card"), 3.5) for e in played)
    wc = sum(e.get("card") in WIN_CONDITIONS for e in played)

    # executor plays
    att = dfn = None
    stopped = no_bot = False
    if execs is not None:
        w0, w1 = summary.get("wall_start"), summary.get("wall_end")
        if w0 and w1:
            mine = execs[bisect.bisect_left(exec_walls, w0 - 1):bisect.bisect_right(exec_walls, w1 + 1)]
            batches = [r for r in mine if r.get("event") == "batch"]
            stops = [r["wall"] - w0 for r in mine if r.get("event") == "stop"]
            last_play = max((r["wall"] - w0 for r in batches), default=None)
            no_bot = not batches
            stopped = bool(stops) and max(stops) < dur - 15 and (last_play is None or last_play <= max(stops) + 1)
            att = dfn = 0.0
            for r in batches:
                for p in r.get("plays", []):
                    c = costs.get(p.get("card"), 3.5)
                    if play_category(p.get("why", "")) == "att":
                        att += c
                    else:
                        dfn += c

    late = any(towers[k]["dead_t"] == 0.0 for k in OUR) or any(
        isinstance(towers[k]["start"], (int, float)) and towers[k]["start"] < 0.97 * towers[k]["max"] for k in OUR + THEIR)
    if result not in ("win", "loss"):
        flag = "unk"
    elif late:
        flag = "late"
    elif dur < 60:
        flag = "frag"
    elif stopped:
        flag = "stop"
    elif no_bot:
        flag = "nobot"
    else:
        flag = "ok"

    lost = sorted((towers[k]["dead_t"], k[5:]) for k in OUR if towers[k]["dead_t"] is not None)
    taken = sorted(towers[k]["dead_t"] for k in THEIR if towers[k]["dead_t"] is not None)

    def crowns_at(game_t: float) -> tuple[int, int]:
        t = game_t - offset
        return (sum(1 for x in taken if x <= t), sum(1 for x, _ in lost if x <= t))

    if result == "loss":
        kind = "3-crowned" if (them >= 3 or game_end < 170) else "at 3:00" if game_end < 195 else "overtime"
    elif result == "win":
        kind = "3-crown" if (us >= 3 and game_end < 170) else "at 3:00" if game_end < 195 else "overtime"
    else:
        kind = "-"
    minutes = max(dur, 1.0) / 60.0
    return {
        "name": summary.get("name", match_dir.name), "run": summary.get("run", ""), "match": summary.get("match", 0),
        "start": time.strftime("%m-%d %H:%M", time.localtime(summary["wall_start"])) if summary.get("wall_start") else "",
        "result": result, "inferred": inferred, "flag": flag, "kind": kind,
        "dur": round(dur), "game_end": round(game_end), "cr_us": us, "cr_them": them,
        "plays": len(played), "spent": round(spent, 1), "spent_pm": round(spent / minutes, 1),
        "elx_mean": round(st.mean(samples), 2) if samples else None,
        "broke_pct": round(100 * sum(e < 2 for e in samples) / len(samples)) if samples else None,
        "cap_s": round(cap_s, 1), "leak": round(leak, 1),
        "wc": wc, "wc_pm": round(wc / minutes, 2),
        "att": None if att is None else round(att, 1), "def": None if dfn is None else round(dfn, 1),
        "lost1_t": round(lost[0][0] + offset) if lost else None, "lost1_lane": lost[0][1] if lost else "",
        "dealt_l": round(towers["enemy_left"]["max"] - towers["enemy_left"]["final"]),
        "dealt_r": round(towers["enemy_right"]["max"] - towers["enemy_right"]["final"]),
        "took_l": round(towers["your_left"]["max"] - towers["your_left"]["final"]),
        "took_r": round(towers["your_right"]["max"] - towers["your_right"]["final"]),
        "took60": round(sum(towers[k]["max"] - hp_at(towers[k], 60 - offset) for k in OUR)),
        "state120": crowns_at(120) if game_end >= 120 else None,
        "enemy_tower_max": towers["enemy_left"]["max"], "our_tower_max": towers["your_left"]["max"],
    }


def collect(state: Path, since: str, until: str | None, use_exec: bool) -> list[dict]:
    dirs = []
    for pile in PILES:
        base = state / "matches" / pile
        if not base.is_dir():
            continue
        for d in base.iterdir():
            if d.is_dir() and d.name[:1].isdigit() and d.name >= since and (until is None or d.name < until):
                dirs.append((d, pile))
    costs = load_costs()
    execs, walls = None, []
    if use_exec and dirs:
        wall_min = None
        for d, _ in dirs:
            try:
                w = json.load(open(d / "summary.json", encoding="utf-8")).get("wall_start")
            except (OSError, ValueError):
                w = None
            if w and (wall_min is None or w < wall_min):
                wall_min = w
        if wall_min is not None and (state / "exec_log.jsonl").exists():
            execs = load_exec(state, wall_min - 5)
            walls = [r["wall"] for r in execs]
    rows = [r for r in (analyse(d, pile, costs, execs, walls) for d, pile in dirs) if r]
    rows.sort(key=lambda r: (r["run"], r["match"]))
    return rows


def fmt(v, width: int) -> str:
    return f"{'-' if v is None else v!s:>{width}}"


def print_table(rows: list[dict]) -> None:
    head = (f"{'match':<21}{'start':<12}{'result':<8}{'flag':<6}{'dur':>4}{'gend':>5} {'cr':<4}{'plays':>5}{'spent':>7}"
            f"{'leak':>5}{'cap_s':>6}{'wc':>3}{'wc/m':>5}{'att':>6}{'def':>6}{'lost1':>6} {'lane':<6}"
            f"{'dealtL':>6}{'dealtR':>7}{'tookL':>6}{'tookR':>6}{'took60':>7}")
    print(head)
    for r in rows:
        res = r["result"] + ("*" if r["inferred"] else "")
        print(f"{r['name']:<21}{r['start']:<12}{res:<8}{r['flag']:<6}{r['dur']:>4}{r['game_end']:>5} "
              f"{str(r['cr_us']) + '-' + str(r['cr_them']):<4}{r['plays']:>5}{r['spent']:>7}{r['leak']:>5}{r['cap_s']:>6}"
              f"{r['wc']:>3}{r['wc_pm']:>5}{fmt(r['att'], 6)}{fmt(r['def'], 6)}{fmt(r['lost1_t'], 6)} {r['lost1_lane']:<6}"
              f"{r['dealt_l']:>6}{r['dealt_r']:>7}{r['took_l']:>6}{r['took_r']:>6}{r['took60']:>7}")


def mean(rows: list[dict], key: str):
    vals = [r[key] for r in rows if r.get(key) is not None]
    return round(st.mean(vals), 2) if vals else None


def rate(rows: list[dict]) -> str:
    w = sum(r["result"] == "win" for r in rows)
    l = sum(r["result"] == "loss" for r in rows)
    return f"{w} W / {l} L" + (f" = {100 * w / (w + l):.0f} %" if w + l else "") + f" (n {w + l})"


def print_aggregate(rows: list[dict], use_all: bool) -> None:
    print(f"\n{len(rows)} matches; flags: " + ", ".join(f"{k} {v}" for k, v in Counter(r["flag"] for r in rows).most_common()))
    known = [r for r in rows if r["result"] in ("win", "loss")]
    ok = [r for r in rows if r["flag"] == "ok"]
    print(f"win rate, every match with a result (inferred ones included): {rate(known)}")
    print(f"win rate, 'ok' matches only:                                  {rate(ok)}")
    print(f"results inferred here from an archive 'unknown': {sum(r['inferred'] for r in rows)}; "
          f"still unknown: {sum(r['result'] not in ('win', 'loss') for r in rows)}")
    base = known if use_all else ok
    if not base:
        return
    label = "all matches with a result" if use_all else "'ok' matches"
    print(f"\n-- by run ({label})")
    for run in sorted({r["run"] for r in base}):
        print(f"  {run:<18}{rate([r for r in base if r['run'] == run])}")
    wins = [r for r in base if r["result"] == "win"]
    losses = [r for r in base if r["result"] == "loss"]
    print(f"\n-- how matches ended ({label})")
    print("  wins:   " + ", ".join(f"{k} {v}" for k, v in Counter(r["kind"] for r in wins).most_common()))
    print("  losses: " + ", ".join(f"{k} {v}" for k, v in Counter(r["kind"] for r in losses).most_common()))
    print(f"\n-- means, wins (n {len(wins)}) vs losses (n {len(losses)})")
    for key, text in (("dur", "duration s"), ("spent_pm", "elixir spent / min"), ("elx_mean", "mean elixir in bank"),
                      ("broke_pct", "% of samples under 2 elixir"), ("leak", "elixir leaked at the cap"),
                      ("cap_s", "seconds at the cap"), ("wc", "win-condition plays"), ("wc_pm", "win-condition plays / min"),
                      ("att", "attack elixir (exec log)"), ("def", "defence elixir (exec log)"),
                      ("took60", "tower hp lost by 1:00"), ("lost1_t", "first own tower lost at (game s)")):
        print(f"  {text:<34}{fmt(mean(wins, key), 9)}{fmt(mean(losses, key), 9)}")
    for text, f in (("princess-tower hp dealt", lambda r: r["dealt_l"] + r["dealt_r"]),
                    ("princess-tower hp taken", lambda r: r["took_l"] + r["took_r"])):
        a = round(st.mean(f(r) for r in wins)) if wins else None
        b = round(st.mean(f(r) for r in losses)) if losses else None
        print(f"  {text:<34}{fmt(a, 9)}{fmt(b, 9)}")
    print("\n-- win rate by win-condition plays per minute")
    for lo, hi in ((0, 0.4), (0.4, 0.7), (0.7, 1.0), (1.0, 99)):
        print(f"  [{lo}, {hi}): {rate([r for r in base if lo <= r['wc_pm'] < hi])}")
    print("\n-- win rate by crown state at 2:00")
    for text, test in (("ahead", lambda s: s[0] > s[1]), ("level", lambda s: s[0] == s[1]), ("behind", lambda s: s[0] < s[1])):
        print(f"  {text:<7}{rate([r for r in base if r['state120'] and test(r['state120'])])}")
    print("\n-- win rate by first own tower lost (game clock)")
    for lo, hi in ((0, 75), (75, 120), (120, 180), (180, 999)):
        print(f"  [{lo}, {hi}): {rate([r for r in base if r['lost1_t'] is not None and lo <= r['lost1_t'] < hi])}")
    print(f"  never:    {rate([r for r in base if r['lost1_t'] is None])}")
    print("\n-- win rate by opponent princess-tower level (max hp theirs / ours)")
    for key, n in Counter((r["enemy_tower_max"], r["our_tower_max"]) for r in base).most_common(5):
        print(f"  {key[0]} / {key[1]}: {rate([r for r in base if (r['enemy_tower_max'], r['our_tower_max']) == key])}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Per-match table and aggregate win rate from state/matches (read-only).")
    ap.add_argument("--since", required=True, help="first run to include: YYYYMMDD or YYYYMMDD-HHMMSS (run-name prefix)")
    ap.add_argument("--until", default=None, help="first run NOT to include (same format)")
    ap.add_argument("--state", default=str(ROOT / "state"))
    ap.add_argument("--no-exec", action="store_true", help="skip state/exec_log.jsonl (no att/def columns, no stop/nobot flags)")
    ap.add_argument("--no-table", action="store_true", help="aggregates only")
    ap.add_argument("--all", action="store_true", help="aggregate over every match with a result, not only the 'ok' ones")
    ap.add_argument("--csv", default=None, help="also write the per-match rows to this file")
    args = ap.parse_args(argv)
    rows = collect(Path(args.state), args.since, args.until, not args.no_exec)
    if not rows:
        print("no archived matches in that range")
        return 1
    if not args.no_table:
        print_table(rows)
    print_aggregate(rows, args.all)
    if args.csv:
        keys = [k for k in rows[0] if k != "state120"]
        with open(args.csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=keys, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        print(f"\nwrote {len(rows)} rows to {args.csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
