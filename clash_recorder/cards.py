"""Card knowledge: costs, roles and what answers what. Pure data access, no I/O beyond loading the file."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "cards.json"


def load(path: Path = DEFAULT_PATH) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def cost(kb: dict[str, Any], name: Optional[str]) -> Optional[int]:
    card = kb["cards"].get(name or "")
    return None if card is None else card["cost"]


def answers_in_hand(kb: dict[str, Any], enemy: str, hand: list[Optional[str]], elixir: float) -> list[str]:
    """Cards in `hand` that are listed answers to `enemy` and affordable now, cheapest first."""
    card = kb["cards"].get(enemy)
    if card is None:
        return []
    ok = [h for h in hand if h and h in card["answered_by"] and (cost(kb, h) or 99) <= elixir]
    return sorted(ok, key=lambda h: cost(kb, h) or 99)


def regen_seconds_per_elixir(kb: dict[str, Any], match_s: float) -> float:
    """Seconds per elixir at game time `match_s`, from the phase table (later phases are unverified)."""
    rate = kb["elixir"]["phases"][0]["s_per_elixir"]
    for ph in kb["elixir"]["phases"]:
        if match_s >= ph["from_s"]:
            rate = ph["s_per_elixir"]
    return rate
