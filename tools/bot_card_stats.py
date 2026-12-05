"""How well THIS bot plays each card, measured from the logged matches (state/matches/*): writes data/bot_card_outcomes.json.

    python tools/bot_card_stats.py            # rebuild data/bot_card_outcomes.json
    python tools/bot_card_stats.py --print    # also print the table

Per card, over every archived match (state/matches/index.jsonl) in which the recorder named it in the hand:
  matches   matches it was seen in hand,
  plays     card_played events,
  hand_s    seconds it sat in a hand slot (card_drawn / card_replaced -> card_played / next draw in that slot / match end),
  per_min   plays per minute in hand (used only with >= MIN_HAND_S of named hand time) (a card the bot holds and never plays has a low rate: Goblin Giant, Lightning in 210146_m1),
  wins / losses of those matches (index result; 'unknown' results are not counted),
  adj       the draft-score adjustment draft.py adds (term 'bot_outcome'):
            confidence * (WR_GAIN * (shrunk win rate - 0.5) + RATE_GAIN * clamp(log2(per_min / median per_min), -2, 1)),
            shrunk win rate = (wins + PRIOR_N / 2) / (wins + losses + PRIOR_N), confidence = matches / (matches + CONF_N), clamped to [ADJ_MIN, ADJ_MAX].
Small samples barely move the score (a card seen in one match gets about a sixth of the full weight). The recorder's hand names are not perfect
(draft cards were misread as legacy cards in 203539_m1), so these are hints, not measurements of card strength.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "bot_card_outcomes.json"
PRIOR_N = 10.0
CONF_N = 5.0
WR_GAIN = 3.0
RATE_GAIN = 0.5
ADJ_MIN, ADJ_MAX = -1.5, 1.0
MIN_HAND_S = 60.0     # the rate term needs this much named hand time (the recorder often names a card only when it is played)


def _read_jsonl(p: Path) -> list:
    out = []
    try:
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    except OSError:
        pass
    return out


def match_card_stats(events: list) -> dict:
    """{card: {'plays': n, 'hand_s': s}} for one match's events."""
    evs = sorted((e for e in events if isinstance(e.get("t"), (int, float))), key=lambda e: e["t"])
    end_t = max((e["t"] for e in evs), default=0.0)
    for e in events:
        if e.get("type") == "match_end" and isinstance(e.get("duration_s"), (int, float)):
            end_t = max(end_t, float(e["duration_s"]))
    slot: dict = {}
    out: dict = defaultdict(lambda: {"plays": 0, "hand_s": 0.0})

    def close(s, t):
        cur = slot.pop(s, None)
        if cur and cur[0]:
            out[cur[0]]["hand_s"] += max(0.0, t - cur[1])

    for e in evs:
        typ, s = e.get("type"), e.get("slot")
        if typ in ("card_drawn", "card_replaced"):
            close(s, e["t"])
            slot[s] = (e.get("card"), e["t"])
        elif typ == "card_played":
            c = e.get("card")
            cur = slot.get(s)
            if c and not (cur and cur[0] == c):
                out[c]["hand_s"] += 0.0           # named only at the play: counts the play, no hand time
            if c:
                out[c]["plays"] += 1
            close(s, e["t"])
    for s in list(slot):
        close(s, end_t)
    return dict(out)


def build(state_dir: Path = ROOT / "state") -> dict:
    idx = _read_jsonl(state_dir / "matches" / "index.jsonl")
    agg: dict = defaultdict(lambda: {"matches": 0, "plays": 0, "hand_s": 0.0, "wins": 0, "losses": 0})
    used = 0
    for r in idx:
        d = state_dir / "matches" / str(r.get("path") or "")
        ev = _read_jsonl(d / "events.jsonl")
        if not ev:
            continue
        used += 1
        for c, st in match_card_stats(ev).items():
            a = agg[c]
            a["matches"] += 1
            a["plays"] += st["plays"]
            a["hand_s"] += st["hand_s"]
            if r.get("result") == "win":
                a["wins"] += 1
            elif r.get("result") == "loss":
                a["losses"] += 1
    rates = sorted(a["plays"] / (a["hand_s"] / 60.0) for a in agg.values() if a["hand_s"] >= MIN_HAND_S)
    med = rates[len(rates) // 2] if rates else 1.0
    cards = {}
    for c, a in sorted(agg.items()):
        per_min = a["plays"] / (a["hand_s"] / 60.0) if a["hand_s"] > 0 else None
        wr = (a["wins"] + PRIOR_N / 2.0) / (a["wins"] + a["losses"] + PRIOR_N)
        conf = a["matches"] / (a["matches"] + CONF_N)
        rate_term = 0.0
        if per_min is not None and med > 0 and a["hand_s"] >= MIN_HAND_S:
            rate_term = max(-2.0, min(1.0, math.log2(max(per_min, 1e-3) / med)))
        adj = max(ADJ_MIN, min(ADJ_MAX, conf * (WR_GAIN * (wr - 0.5) + RATE_GAIN * rate_term)))
        cards[c] = {"matches": a["matches"], "plays": a["plays"], "hand_s": round(a["hand_s"], 1),
                    "per_min": None if per_min is None else round(per_min, 2), "wins": a["wins"], "losses": a["losses"],
                    "win_rate_shrunk": round(wr, 3), "confidence": round(conf, 2), "adj": round(adj, 2)}
    return {"_note": __doc__.strip().splitlines()[0] + " Built by tools/bot_card_stats.py; read by clash_recorder/draft.py (term bot_outcome).",
            "built": time.strftime("%Y-%m-%d %H:%M:%S"), "matches_used": used, "median_per_min": round(med, 2),
            "params": {"PRIOR_N": PRIOR_N, "CONF_N": CONF_N, "WR_GAIN": WR_GAIN, "RATE_GAIN": RATE_GAIN, "ADJ_MIN": ADJ_MIN, "ADJ_MAX": ADJ_MAX},
            "cards": cards}


def write_atomic(path: Path, doc: dict) -> None:
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--print", action="store_true")
    ap.add_argument("--state", type=Path, default=ROOT / "state")
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args(argv)
    doc = build(a.state)
    write_atomic(a.out, doc)
    if a.print:
        for c, r in sorted(doc["cards"].items(), key=lambda kv: -kv[1]["matches"]):
            print(f"{c:18s} matches {r['matches']:3d} plays {r['plays']:4d} per_min {r['per_min']} W {r['wins']} L {r['losses']} adj {r['adj']:+.2f}")
    print("wrote", a.out, "from", doc["matches_used"], "matches")
    return 0


if __name__ == "__main__":
    sys.exit(main())
