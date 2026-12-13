"""What the logged matches say about single cards, for the draft picker (2026-12-07 night; standard library only, read-only on state/).

build() reads every labelled match under state/matches/{win,loss}/*/ (summary.json 'cards_played', events.jsonl 'enemy_deploy') and
state/draft_log.jsonl, and returns
    own[card]  : matches in which the BOT played the card, wins, and 'adj' = GAIN * (shrunk win rate - base rate), clipped to +-CAP
    opp[card]  : matches in which the OPPONENT was seen playing the card (>= OPP_MIN_SEEN named deploys), our wins, and 'threat' =
                 GAIN * (base rate - shrunk win rate of ours), clipped: positive = this bot loses more often against the card
    drafts     : the completed drafts bound to a match (first match starting within DRAFT_BIND_S after draft_complete) and its result
save() writes data/draft_learned.json; draftscore reads it through table() (missing / broken file = neutral zeros).

Honest limits: almost all matches are ladder matches with one of a few decks, so 'own' covers ~18 cards and mixes card effect with deck and
arena; 'opp' depends on the troop typer naming the card. Cards with fewer than MIN_N matches get adj 0. The number of DRAFT matches with a
result is far too small (see drafts.n) to fit the deck-checklist weights: those stay hand-set.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
MATCHES_DIR = ROOT / "state" / "matches"
DRAFT_LOG = ROOT / "state" / "draft_log.jsonl"
OUT_PATH = ROOT / "data" / "draft_learned.json"
PRIOR_N = 20.0          # pseudo-matches at the base rate (shrinkage)
GAIN = 6.0              # checklist points per unit of win rate above / below the base rate
CAP = 1.0
MIN_N = 8               # fewer matches than this: adj 0 (kept in the table with its counts)
MIN_PLAYS = 4           # a match counts only when the bot played at least this many cards
OPP_MIN_SEEN = 2        # named enemy deploys of a card before it counts as 'the opponent had it'
DRAFT_BIND_S = 300.0
MIN_DRAFTS_TO_FIT = 40  # below this many draft results nothing is fitted to draft outcomes
_C: dict = {}


def _adj(wins: float, n: float, base: float, sign: float = 1.0) -> float:
    if n < MIN_N:
        return 0.0
    wr = (wins + PRIOR_N * base) / (n + PRIOR_N)
    return round(max(-CAP, min(CAP, sign * GAIN * (wr - base))), 3)


def _opp_seen(match_dir: Path) -> dict:
    seen: dict = {}
    try:
        with (match_dir / "events.jsonl").open(encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"enemy_deploy"' not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                c = e.get("card")
                if isinstance(c, str) and c:
                    seen[c] = seen.get(c, 0) + 1
    except OSError:
        pass
    return seen


def _drafts(log_path: Path, matches: list) -> dict:
    rows = []
    try:
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict) or r.get("event") != "draft_complete" or r.get("partial") or not isinstance(r.get("wall"), (int, float)):
            continue
        c = [m for m in matches if -5.0 <= m["wall_start"] - r["wall"] <= DRAFT_BIND_S]
        if not c:
            continue
        m = min(c, key=lambda x: x["wall_start"])
        rows.append({"deck": r.get("deck"), "match": m["name"], "result": m["result"]})
    known = [x for x in rows if x["result"] in ("win", "loss")]
    return {"n": len(known), "wins": sum(x["result"] == "win" for x in known), "losses": sum(x["result"] == "loss" for x in known),
            "enough_to_fit": len(known) >= MIN_DRAFTS_TO_FIT, "rows": rows}


def build(matches_dir: Path = MATCHES_DIR, draft_log: Path = DRAFT_LOG) -> dict:
    own: dict = {}
    opp: dict = {}
    n = wins = on = owins = 0
    matches = []
    for pile, w in (("win", 1), ("loss", 0)):
        d = Path(matches_dir) / pile
        try:
            dirs = sorted(p for p in d.iterdir() if p.is_dir())
        except OSError:
            dirs = []
        for md in dirs:
            try:
                s = json.loads((md / "summary.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(s.get("wall_start"), (int, float)):
                matches.append({"name": s.get("name") or md.name, "wall_start": s["wall_start"], "result": pile})
            cp = {k: v for k, v in (s.get("cards_played") or {}).items() if isinstance(v, (int, float)) and k and k != "unknown"}
            if sum(cp.values()) < MIN_PLAYS:
                continue
            n += 1
            wins += w
            for c in cp:
                r = own.setdefault(c, [0, 0])
                r[0] += 1
                r[1] += w
            seen = {c for c, k in _opp_seen(md).items() if k >= OPP_MIN_SEEN}
            if seen:
                on += 1
                owins += w
                for c in seen:
                    r = opp.setdefault(c, [0, 0])
                    r[0] += 1
                    r[1] += w
    base = wins / n if n else 0.5
    obase = owins / on if on else 0.5
    return {
        "_note": "Built by clash_recorder/draftlearn.py from state/matches (read by draftscore). own.adj / opp.threat are checklist points; "
                 "see the module docstring for the limits.",
        "built": time.strftime("%Y-%m-%d %H:%M:%S"), "matches_used": n, "base_win_rate": round(base, 3),
        "matches_with_named_opponent_cards": on, "base_win_rate_named": round(obase, 3),
        "params": {"PRIOR_N": PRIOR_N, "GAIN": GAIN, "CAP": CAP, "MIN_N": MIN_N, "OPP_MIN_SEEN": OPP_MIN_SEEN},
        "own": {c: {"n": a, "wins": b, "adj": _adj(b, a, base)} for c, (a, b) in sorted(own.items())},
        "opp": {c: {"n": a, "our_wins": b, "threat": _adj(b, a, obase, -1.0)} for c, (a, b) in sorted(opp.items())},
        "drafts": _drafts(Path(draft_log), matches),
    }


def save(doc: dict, path: Path = OUT_PATH) -> Path:
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    _C.clear()
    return path


def _norm(s) -> str:
    return "".join(ch for ch in str(s).lower() if ch.isalnum())


def table(path: Optional[Path] = None) -> dict:
    """{"own": {norm card: adj}, "opp": {norm card: threat}, "drafts_n": n}; zeros when the file is missing or broken."""
    p = Path(path) if path else OUT_PATH
    key = str(p)
    if key in _C:
        return _C[key]
    out = {"own": {}, "opp": {}, "drafts_n": 0}
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
        out["own"] = {_norm(c): float(v.get("adj") or 0.0) for c, v in (doc.get("own") or {}).items() if isinstance(v, dict)}
        out["opp"] = {_norm(c): float(v.get("threat") or 0.0) for c, v in (doc.get("opp") or {}).items() if isinstance(v, dict)}
        out["drafts_n"] = int((doc.get("drafts") or {}).get("n") or 0)
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    _C[key] = out
    return out


def main(argv=None) -> int:
    doc = build()
    p = save(doc)
    d = doc["drafts"]
    print("wrote", p)
    print("matches used: %d (base win rate %.3f); with named opponent cards: %d" % (doc["matches_used"], doc["base_win_rate"],
                                                                                  doc["matches_with_named_opponent_cards"]))
    print("own cards with an adjustment:", {c: v["adj"] for c, v in doc["own"].items() if v["adj"]})
    print("opponent cards with a threat value:", {c: v["threat"] for c, v in doc["opp"].items() if v["threat"]})
    print("draft matches with a result: %d (%d wins, %d losses): %s" % (
        d["n"], d["wins"], d["losses"], "enough to fit" if d["enough_to_fit"] else "too few to fit the checklist weights"))
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
