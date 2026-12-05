"""What a Triple Draft told us before the battle: our drafted deck and the cards the opponent could pick (perception round 2026-11-27).

The draft runner (draftflow.DraftRunner) logs every pick screen to state/draft_log.jsonl: our three offers, the opponent's three offers ("Opponent
Chooses From", `opponent_offered`) and, at the end, `draft_complete` with our deck. The opponent takes one card of each of its eight rows, so its deck
lies inside the union of those rows (<= 24 cards). In today's draft matches (112603_m1, 115906_m1, 120013_m1) only 15-17 % of the enemy units got a
type: the troop model chose among ~120 cards. The pool is a strong prior for typing them, and the deck limits what our hand can hold.

The draft log is read, never written. Reads are best-effort: a missing or broken log gives an empty context. The draft reader itself can misread a
card (120013_m1: a Witch in the deck strip, 'Fireball' twice in the log), so both sets are used as PRIORS, never as hard limits.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

MAX_AGE_S = 480.0          # a draft binds to a battle that starts at most this long after it completed (advise.DRAFT_DECK_MAX_AGE_S)
TAIL_BYTES = 400_000


def _tail_lines(path: Path, n_bytes: int = TAIL_BYTES) -> list[str]:
    try:
        with path.open("rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - n_bytes))
            data = f.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    lines = data.splitlines()
    return lines[1:] if size > n_bytes else lines


def load_draft_context(log_path: Path, battle_wall: float, max_age_s: float = MAX_AGE_S) -> dict[str, Any]:
    """{"deck": [..], "offers": [..], "opp_pool": [..], "opp_rows": n, "wall": t} for the draft that completed at most `max_age_s` before
    `battle_wall`; {} when there is none."""
    recs = []
    for line in _tail_lines(log_path):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and isinstance(r.get("wall"), (int, float)):
            recs.append(r)
    done_i = None
    for i in range(len(recs) - 1, -1, -1):
        r = recs[i]
        if r.get("event") == "draft_complete" and r["wall"] <= battle_wall + 5.0:
            done_i = i
            break
    if done_i is None:
        return {}
    done = recs[done_i]
    if battle_wall - done["wall"] > max_age_s:
        return {}
    # the opponent rows of THIS draft: picks after the previous draft's end
    start_i = 0
    for j in range(done_i - 1, -1, -1):
        if recs[j].get("event") in ("end", "draft_complete", "start"):
            start_i = j + 1
            break
    rows = []
    for r in recs[start_i:done_i]:
        row = [c for c in (r.get("opponent_offered") or []) if isinstance(c, str) and c]
        if row and (not rows or rows[-1] != row):
            rows.append(row)
    pool = sorted({c for row in rows for c in row})
    deck = [c for c in (done.get("deck") or []) if isinstance(c, str) and c and not c.startswith("unknown_")]
    offers = sorted({c for row in (done.get("offers") or []) for c in (row or []) if isinstance(c, str) and c})
    return {"deck": deck, "offers": offers, "opp_pool": pool, "opp_rows": len(rows), "rows": rows, "wall": done["wall"]}


def hand_prior(ctx: dict[str, Any]) -> Optional[set]:
    """Names our hand can plausibly hold in this draft battle (deck plus every card we were offered), or None without a draft."""
    if not ctx or len(ctx.get("deck") or []) < 4:
        return None
    return set(ctx.get("deck") or []) | set(ctx.get("offers") or [])


def opp_boost(ctx: dict[str, Any], seen: Optional[set] = None) -> dict[str, float]:
    """Log prior boosts for the troop typer: the opponent's draft pool (strong when most of its rows were read) and the cards it was
    already seen playing this match (ladder and draft)."""
    out: dict[str, float] = {}
    pool = ctx.get("opp_pool") if ctx else None
    if pool:
        b = POOL_BOOST_FULL if (ctx.get("opp_rows") or 0) >= 6 else POOL_BOOST_PART
        for c in pool:
            out[c] = b
    for c in seen or ():
        out[c] = max(out.get(c, 0.0), SEEN_BOOST)
    return out


class OppPool:
    """The opponent's draft as a typing prior that sharpens during the battle. It took ONE card of each of its rows, so a card seen with
    confidence (ROW_SEEN_P, on ROW_SEEN_TRACKS different tracks) settles its row: that card is boosted further and the row's other cards are
    pushed down (they went unpicked), unless they also sit in a row that is still open. Ladder battles (no pool) only get the seen-card boost."""

    def __init__(self, ctx: Optional[dict] = None) -> None:
        self.rows = [list(r) for r in ((ctx or {}).get("rows") or [])]
        self.full = len(self.rows) >= 6
        self.seen_tracks: dict = {}             # card -> set of track ids that showed it confidently
        self.settled: dict = {}                 # row index -> card
        self.version = 0

    def observe(self, card: Optional[str], p: float, track_id) -> bool:
        """Feed one confident enemy type; True when the boosts changed."""
        if not card or p < ROW_SEEN_P:
            return False
        ids = self.seen_tracks.setdefault(card, set())
        if track_id in ids:
            return False
        ids.add(track_id)
        changed = len(ids) == ROW_SEEN_TRACKS
        if changed:
            for i, row in enumerate(self.rows):
                if i not in self.settled and card in row:
                    self.settled[i] = card
                    break
            self.version += 1
        return changed

    def seen(self) -> set:
        return {c for c, ids in self.seen_tracks.items() if len(ids) >= ROW_SEEN_TRACKS}

    def boost(self) -> dict:
        out: dict = {}
        if self.rows:
            b = POOL_BOOST_FULL if self.full else POOL_BOOST_PART
            open_cards = {c for i, r in enumerate(self.rows) if i not in self.settled for c in r}
            for i, r in enumerate(self.rows):
                for c in r:
                    if i in self.settled:
                        v = b + ROW_PICKED_EXTRA if c == self.settled[i] else (b if c in open_cards else ROW_UNPICKED)
                    else:
                        v = b
                    out[c] = max(out.get(c, -1e9), v) if c in out else v
        for c in self.seen():
            out[c] = max(out.get(c, 0.0), SEEN_BOOST if not self.rows else out.get(c, 0.0))
        return out


ROW_SEEN_P, ROW_SEEN_TRACKS = 0.8, 2
ROW_PICKED_EXTRA, ROW_UNPICKED = 1.0, -1.0
POOL_BOOST_FULL = 4.0      # e^4 = 55x prior weight per pool card (22-24 of ~120): ~92 pct of the prior mass on the pool (offline typed 7 -> 19 pct at 3.0, 37 pct at 5.0)
POOL_BOOST_PART = 2.0
SEEN_BOOST = 1.5
