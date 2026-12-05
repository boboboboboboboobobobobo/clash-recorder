"""Re-type the enemy units of the saved bot matches with the probabilistic troop model, from the crops the recorder saved.

    python tools/retype_matches.py [--md notes/opponent_deck_retyped.md]

What is possible: `state/unit_crops/<run>_m<match>_t<t*10>_<k>.png` holds crops of enemy units (one per 30 px cell and 4 s, at most 300 per run),
and `state/matches/*/*/units.jsonl` holds the unit positions at the same instants. The recorder saved a crop for the j-th enemy unit of a log
row when its cell was new; replaying that rule over the rows (same order, same counter) says which unit each crop shows. The prediction is
checked against the file names (a crop whose predicted name does not exist is a mismatch and is reported). Units are linked into tracks
(UnitTrackBuilder, the live recipe); a track with crops is typed by `classify_track` (crops + speed + river crossing + group size, no
elixir context). Tracks without a crop stay untyped: a re-type needs crops and most matches have none (cap of 300 per run).
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from clash_recorder.summary import read_jsonl  # noqa: E402
from clash_recorder.unit_types import UnitTrackBuilder, UnitTyper  # noqa: E402

MIN_POINTS = 3          # a track shorter than this is a flicker, not counted


def runs_of(state: Path) -> dict[str, list[tuple[int, Path]]]:
    """run id -> [(match number, match dir)], one dir per (run, match)."""
    out: dict[str, dict[int, Path]] = collections.defaultdict(dict)
    for pile in ("loss", "unknown", "win"):
        for d in sorted((state / "matches" / pile).glob("*")):
            if not (d / "units.jsonl").exists():
                continue
            run, _, m = d.name.rpartition("_m")
            if m.isdigit():
                out[run].setdefault(int(m), d)
    return {r: sorted(v.items()) for r, v in out.items()}


def attribute(run: str, matches, crops_dir: Path, cap: int = 300):
    """Replay the recorder's crop-saving rule. Returns {match_no: {(row_index, unit_index): crop_path}} and (hits, misses)."""
    seen: set = set()
    saved = 0
    hits = misses = 0
    out: dict[int, dict] = {}
    for m, d in matches:
        rows = read_jsonl(d / "units.jsonl")
        got: dict = {}
        for ri, r in enumerate(rows):
            t = float(r["t"])
            for ui, u in enumerate(r["units"]):
                if u["team"] != "enemy":
                    continue
                cell = (int(u["x"] // 30), int(u["y"] // 30), int(t // 4))
                if cell in seen or saved >= cap:
                    continue
                seen.add(cell)
                saved += 1
                p = crops_dir / f"{run}_m{m}_t{int(t * 10):05d}_{saved}.png"
                if p.exists():
                    got[(ri, ui)] = p
                    hits += 1
                else:
                    misses += 1
        out[m] = got
    return out, (hits, misses)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", type=Path, default=ROOT / "state")
    ap.add_argument("--md", type=Path, default=None)
    a = ap.parse_args()
    typer = UnitTyper(ROOT / "exemplars_units")
    assert typer.model is not None
    per_match = {}
    old_tr = collections.Counter()
    for run, matches in sorted(runs_of(a.state).items()):
        att, (hits, misses) = attribute(run, matches, a.state / "unit_crops")
        if not hits:
            continue
        for m, d in matches:
            rows = read_jsonl(d / "units.jsonl")
            if not att.get(m):
                continue
            tb = UnitTrackBuilder()
            who: dict = {}                        # (row, unit index) -> track id
            old_votes: dict = collections.defaultdict(collections.Counter)
            for ri, r in enumerate(rows):
                us = [dict(u) for u in r["units"]]
                fresh = [u for u in us if u["team"] == "enemy" and not u.get("stale")]
                tb.update(float(r["t"]), fresh)
                for ui, u in enumerate(us):
                    if "track_id" in u:
                        who[(ri, ui)] = u["track_id"]
                        if u.get("type"):
                            old_votes[u["track_id"]][u["type"]] += 1
            for (ri, ui), p in att[m].items():
                tid = who.get((ri, ui))
                img = cv2.imread(str(p))
                if tid is not None and img is not None:
                    tb.add_crop(tid, img, None)
            res = {}
            for tid, tr in tb.tracks.items():
                if len(tr["points"]) < MIN_POINTS:
                    continue
                if tr["crops"]:
                    g = typer.classify_track(tr)
                    res[tid] = {"type": g["type"], "type_p": g["type_p"], "top": g["top1"], "n_crops": len(tr["crops"]),
                                "old": old_votes[tid].most_common(1)[0][0] if old_votes[tid] else None,
                                "not_unit": g["p_not_unit"] > 0.5}
                else:
                    res[tid] = None
            per_match[f"{run}_m{m}"] = (res, hits, misses)
            for v in res.values():
                if v:
                    old_tr[v["old"]] += 1
    new_tr = collections.Counter()
    match_cards: dict = collections.defaultdict(set)
    n_tracks = n_typed = n_abstain = n_nocrop = n_notunit = 0
    confusion = collections.Counter()
    for name, (res, hits, misses) in per_match.items():
        for v in res.values():
            n_tracks += 1
            if v is None:
                n_nocrop += 1
            elif v["not_unit"]:
                n_notunit += 1
            elif v["type"] is None:
                n_abstain += 1
            else:
                n_typed += 1
                new_tr[v["type"]] += 1
                match_cards[v["type"]].add(name)
                confusion[(v["old"], v["type"])] += 1
    hits = sum(h for _, h, _ in per_match.values())
    misses = sum(x for _, _, x in per_match.values())
    lines = ["# Opponent deck re-typed from saved crops", "",
             "Generated by `python tools/retype_matches.py` (probabilistic model, `classify_track`: crops + speed + river crossing + group size; "
             "no elixir context). Enemy tracks of at least 3 samples in the matches that still have saved crops.", "",
             f"* matches with crops: {len(per_match)} of the 44 saved match folders (25 bot matches in tools/opp_validate.py): "
             f"the recorder keeps at most 300 crops per run, so later matches of a run have none and cannot be re-typed",
             f"* crop to unit attribution: {hits} crops matched to a unit by replaying the recorder's saving rule, {misses} predicted names not on disk",
             f"* enemy tracks: {n_tracks}; typed {n_typed}; abstained (p < 0.5): {n_abstain}; judged not a unit (tower art): {n_notunit}; "
             f"no saved crop (not re-typable): {n_nocrop}", "",
             "| card (new typer) | tracks | matches | old colour typer called these tracks |", "|---|---|---|---|"]
    for c, n in new_tr.most_common():
        olds = collections.Counter({o: k for (o, nn), k in confusion.items() if nn == c})
        lines.append(f"| {c} | {n} | {len(match_cards[c])} | " + ", ".join(f"{o or 'unnamed'} {k}" for o, k in olds.most_common(4)) + " |")
    lines += ["", "Old colour typer, majority label of the same tracks: " + ", ".join(f"{o or 'unnamed'} {k}" for o, k in old_tr.most_common()), "",
              "Tracks the old typer called Tombstone: " + ", ".join(f"{c} {k}" for (o, c), k in confusion.most_common() if o == "Tombstone") or "none", ""]
    text = "\n".join(lines) + "\n"
    print(text)
    if a.md:
        a.md.write_text(text, encoding="utf-8")
    json.dumps({k: len(v[0]) for k, v in per_match.items()})
    return 0


if __name__ == "__main__":
    sys.exit(main())
