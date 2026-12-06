"""Candidate plays for the trained scorer: every affordable card in hand at the spots that mean something, plus holding.

    opts = brain_options.options(state, kb)        # [None (hold), {"card", "cost", "x", "y", "slot", "spot"}, ...]
    ranked = brain.rank(state, kb)                 # the same options scored and sorted (brain.py)

Spots, all from the measured grid (clash_recorder/tiles.py) and the advisor's own constants, never new coordinates:
  troops   both bridges, in front of / behind each princess tower, behind the king tower (cycling), the centre kite tile 4 tiles from
           the river, the skeleton pull tiles, the central building tile of each side (adv_place), right on the deepest enemy on our half in
           each lane, and the pocket of a fallen enemy tower
  spells   on the largest enemy clump (advise.CLUMP_PX), on the most valuable enemy unit, and on each standing enemy princess tower for a
           card that damages towers
Every troop / building tile passes adv_place.legal (our half off our towers, or the pocket); spells may go anywhere. Nothing here plays.
"""
from __future__ import annotations

import math
from typing import Optional

import adv_place as AP
import brain_feats as bf
from clash_recorder import tiles as T

try:
    import advise as _A
    CLUMP_PX = float(_A.CLUMP_PX)
    ENEMY_TOWER_XY = dict(_A.ENEMY_TOWER_XY)
except Exception:          # noqa: BLE001
    CLUMP_PX = 70.0
    ENEMY_TOWER_XY = {ln: T.tile_to_ref((T.TOWERS["enemy_" + ln][0] + T.TOWERS["enemy_" + ln][1]) / 2.0,
                                        (T.TOWERS["enemy_" + ln][2] + T.TOWERS["enemy_" + ln][3]) / 2.0) for ln in ("left", "right")}

MATCH_PX = 3 * T.ROW_PITCH         # evaluation only: a logged play "is" an option when it is the same card within 3 tiles of it
_KP = T.KEY_PLACEMENTS
_KING = T.TOWERS["own_king"]


def _xy(col: float, row: float) -> tuple:
    x, y = T.tile_to_ref(col, row)
    return round(x, 1), round(y, 1)


TROOP_SPOTS = {
    "bridge_left": (_KP["bridge_entrance_left_own_side"]["x"], _KP["bridge_entrance_left_own_side"]["y"]),
    "bridge_right": (_KP["bridge_entrance_right_own_side"]["x"], _KP["bridge_entrance_right_own_side"]["y"]),
    "front_left": (_KP["front_of_left_princess"]["x"], _KP["front_of_left_princess"]["y"]),
    "front_right": (_KP["front_of_right_princess"]["x"], _KP["front_of_right_princess"]["y"]),
    "behind_left": (_KP["behind_left_princess"]["x"], _KP["behind_left_princess"]["y"]),
    "behind_right": (_KP["behind_right_princess"]["x"], _KP["behind_right_princess"]["y"]),
    "king_left": _xy(_KING[0] + 1, AP.OWN_ROWS[1]),          # the back row behind the king tower, either side of the centre line
    "king_right": _xy(_KING[1] - 1, AP.OWN_ROWS[1]),
    "kite_centre": (_KP["centre_pull"]["x"], _KP["centre_pull"]["y"]),
    "pull_left": (_KP["skeleton_pull_left"]["x"], _KP["skeleton_pull_left"]["y"]),
    "pull_right": (_KP["skeleton_pull_right"]["x"], _KP["skeleton_pull_right"]["y"]),
    "building_left": _xy(AP.BUILDING_COL["left"], AP.BUILDING_ROW),
    "building_right": _xy(AP.BUILDING_COL["right"], AP.BUILDING_ROW),
}
POCKET_SPOTS = {ln: [_xy(T.BRIDGE_COLS[i], r) for r in AP.POCKET_ROWS] for i, ln in enumerate(("left", "right"))}


def _f(v, default=0.0) -> float:
    return bf._f(v, default)


def _legal(x: float, y: float, down, spell: bool) -> bool:
    return AP.legal(T.ref_to_tile(x, y), down, spell)


def down_lanes(frame: dict) -> set:
    tw = frame.get("towers") or {}
    return {ln for ln in ("left", "right") if isinstance(tw.get("enemy_" + ln), (int, float)) and tw["enemy_" + ln] <= 0.0}


def options_frame(frame: dict, kb: Optional[dict] = None, hand: Optional[list] = None) -> list:
    """All candidate plays on this frame (frame as brain_feats builds it; hand defaults to frame['hand']). The first entry is None (hold)."""
    el = _f(frame.get("elixir"), 0.0)
    down = down_lanes(frame)
    units = frame.get("units") or []
    foes = [u for u in units if u.get("team") == "enemy"]
    # troop / building spots: the fixed ones, the deepest enemy on our half per lane, the pocket
    spots = dict(TROOP_SPOTS)
    for ln in ("left", "right"):
        mine = [u for u in foes if bf.lane_of(u["x"]) == ln and u["y"] >= T.RIVER_BOTTOM_Y]
        if mine:
            u = max(mine, key=lambda v: v["y"])
            c, r = AP.nearest_legal(*T.ref_to_tile(u["x"], u["y"]), down)
            spots["on_enemy_" + ln] = _xy(c, r)
        if ln in down:
            for k, xy in enumerate(POCKET_SPOTS[ln]):
                spots["pocket_%s_%d" % (ln, k)] = xy
    troop_spots = [(k, x, y) for k, (x, y) in spots.items() if _legal(x, y, down, False)]
    # spell spots: the largest clump, the most valuable unit, the enemy towers
    spell_spots = []
    if foes:
        best = max(foes, key=lambda u: sum(1 for v in foes if math.hypot(v["x"] - u["x"], v["y"] - u["y"]) <= CLUMP_PX))
        near = [v for v in foes if math.hypot(v["x"] - best["x"], v["y"] - best["y"]) <= CLUMP_PX]
        spell_spots.append(("clump", round(sum(v["x"] for v in near) / len(near), 1), round(sum(v["y"] for v in near) / len(near), 1)))
        top = max(foes, key=lambda u: bf.unit_value(u.get("type"), kb) * min(max(_f(u.get("hp"), 1.0), 0.1), 1.0))
        if math.hypot(top["x"] - spell_spots[0][1], top["y"] - spell_spots[0][2]) > CLUMP_PX / 2:
            spell_spots.append(("top_unit", round(top["x"], 1), round(top["y"], 1)))
    tower_spots = [("tower_" + ln, ENEMY_TOWER_XY[ln][0], ENEMY_TOWER_XY[ln][1]) for ln in ("left", "right") if ln not in down]
    out: list = [None]
    seen = set()
    for slot, h in enumerate(hand if hand is not None else frame.get("hand") or []):
        if not isinstance(h, dict):
            continue
        card = h.get("card")
        info = bf.card_info(card, kb)
        cost = _f(h.get("cost"), _f(info["cost"], 0.0))
        if cost <= 0 or cost > el + 1e-6 or (card, cost) in seen:
            continue
        seen.add((card, cost))
        slot_i = h.get("slot", slot)
        if info["kind"] == "spell":
            spots_c = spell_spots + (tower_spots if info["tower_dmg"] > 0 else [])
        elif info["kind"] == "building":
            spots_c = [s for s in troop_spots if not s[0].startswith("pocket")]
        else:
            spots_c = troop_spots
        for name, x, y in spots_c:
            out.append({"card": card, "cost": cost, "x": x, "y": y, "slot": slot_i, "spot": name})
    return out


def options(state: dict, kb: Optional[dict] = None) -> list:
    """Candidate plays for the live recorder state (state/latest.json)."""
    hand = [dict(h, slot=h.get("slot", i)) for i, h in enumerate(state.get("hand") or [])
            if isinstance(h, dict) and h.get("state", "card") == "card"]
    return options_frame(bf.frame_from_state(state), kb, hand)


def nearest_option(opts: list, play: Optional[dict]) -> Optional[int]:
    """Index of the option that stands for a logged play (same card, within MATCH_PX), or None."""
    if play is None:
        return 0
    best, bd = None, MATCH_PX
    for i, o in enumerate(opts):
        if o is None or o.get("card") != play.get("card"):
            continue
        d = math.hypot(o["x"] - _f(play.get("x")), o["y"] - _f(play.get("y")))
        if d <= bd:
            best, bd = i, d
    return best
