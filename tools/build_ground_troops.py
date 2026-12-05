"""Build data/cards_knowledge/ground_troops.json and notes/cards_ground_troops.md. Run from the project root:
python -I tools/build_ground_troops.py   (needs tools/ on sys.path; it adds it)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import gt_part1, gt_part2, gt_part3  # noqa: E402,F401
from gt_part1 import CARDS  # noqa: E402
from build_ground_troops_core import DECK_HP  # noqa: E402

SOURCES = {
    "S_DECK": {"name": "Deckshop hitpoints table, friendly level 11", "url": "https://www.deckshop.pro/card/hitpoints", "date": "fetched 2026-11-26", "type": "stats page"},
    "S_API": {"name": "RoyaleAPI cr-api-data (data/cards_all.json)", "url": "https://github.com/RoyaleAPI/cr-api-data", "date": "upstream 2023-10-18 (STALE: damage/speed/range may have changed)", "type": "dataset"},
    "S_ALV": {"name": "Alviran Clash Royale cards release order (cost, rarity, arena, 127 cards)", "url": "https://alviran.net/blog/clash-royale-cards-release-order-every-card-2026/", "date": "table as of 2026-11-07, fetched 2026-11-26", "type": "article"},
    "S_LDS": {"name": "LDShop Ronin deck guide (Season 85): stats, parry, counters, synergies", "url": "https://www.ldshop.gg/blog/clash-royale-gp/best-ronin-deck-guide.html", "date": "2026, fetched 2026-11-26", "type": "article"},
    "S_SKD": {"name": "Sportskeeda Berserker / Suspicious Bush / Rune Giant stat snippets (via web search, pages not opened)", "url": "https://www.sportskeeda.com/esports/suspicious-bush-clash-royale-ability-stats", "date": "2024-2025, snippet read 2026-11-26", "type": "search snippet"},
    "S_DEMO": {"name": "Deckshop Goblin Demolisher page (balance history only)", "url": "https://www.deckshop.pro/card/detail/goblin-demolisher", "date": "fetched 2026-11-26", "type": "stats page"},
    "S_SUP": {"name": "Supercell March 2026 release notes: troops no longer switch lanes when a princess tower falls", "url": "https://supercell.com/en/games/clashroyale/blog/release-notes/march-update-2026/", "date": "2026-03, fetched 2026-11-26", "type": "patch notes"},
    "S_PB": {"name": "Existing project playbooks (TrophyCoach Giant guide etc.)", "url": "data/card_playbooks.json", "date": "2026-11-26", "type": "project file"},
    "S_K": {"name": "Claude knowledge / arithmetic (no source read); low-to-medium confidence", "url": "", "date": "2026-11-26", "type": "knowledge"},
}

d = json.load(open(ROOT / "data" / "cards_all.json", encoding="utf-8"))
api = {c["name"]: c for c in d["cards"]}


def stats(name, spec):
    ov = spec["ov"]
    c = api.get(name)
    units = (c or {}).get("units") or []
    u = units[0] if units else {}
    cnt = sum(x["count"] for x in units) if units else None
    spd = u.get("speed")
    dmg = (u.get("damage") or {}).get("11")
    hp_api = (u.get("hp") or {}).get("11")
    hp = ov.get("hp_l11") or (int(DECK_HP[name]) if name in DECK_HP else hp_api)
    return {
        "speed_tiles_s": ov.get("speed_tiles_s", round(spd / 60.0, 2) if spd else None),
        "hit_speed_s": ov.get("hit_speed_s", u.get("hit_speed_s")),
        "range_tiles": ov.get("range_tiles", u.get("range_tiles")),
        "hp_l11": hp,
        "dmg_l11": ov.get("dmg_l11", dmg),
        "dmg_level": 11,
        "count": ov.get("count", cnt),
        "stats_note": ov.get("stats_note", "hp = deckshop L11 (current); damage, speed, range, hit speed = 2023 RoyaleAPI dataset (stale); speed tiles/s = raw/60 convention"),
    }


out = {"meta": {"schema_version": 1, "generated": "2026-11-26", "owner": "ground troops agent",
                "card_list_note": "Card list from alviran table dated 2026-11-07 (127 cards). Ground, walking, non-champion troop cards. Excluded: air (Minions, Minion Horde, Mega Minion, Baby Dragon, Balloon, Bats, Skeleton Dragons, Phoenix, Inferno/Electro Dragon, Lava Hound, Flying Machine, Skeleton Barrel, Minion Giant), champions, buildings, spells, tower troops. Little Prince etc. are champions.",
                "placement_note": "tiles.py grid: left lane col 3, right lane col 14, centre col 8.5; own half rows 17..31; from_river = row - 16.5. Placements are interpretations, not measured in a match. lane 'either' = mirror the column to 17-col for the right lane.",
                "arena_note": "arena_unlock copied from the alviran table (0 = starter arena); other sites number arenas differently.",
                "validated_in_live_match": False,
                "confidence_key": "medium = cost/rarity/HP sourced and mechanics stable and well known; low = thin, mostly Claude knowledge, or new/uncertain. No entry is high: gameplay advice was not verified against transcripts or matches.",
                "trade_elixir_note": "trade_elixir is a rough estimate of the net elixir for the defender (+ = defender gains).",
                "not_done": "No YouTube transcript was read (time); fandom, royaleapi, noff.gg, statsroyale returned 402/403. Many entries from #27 onward are thin templates."},
       "sources": SOURCES, "cards": {}}
for name, s in CARDS.items():
    st = stats(name, s)
    out["cards"][name] = {
        "cost": s["cost"], "rarity": s["rar"], "arena_unlock": s["arena"], "type": "troop", "targets": s["tg"],
        **{k: st[k] for k in ("speed_tiles_s", "hit_speed_s", "range_tiles", "hp_l11", "dmg_l11", "dmg_level", "count", "stats_note")},
        "role": s["role"], "threats": s["threats"], "how_to_play_it": s["play"], "how_to_defend_it": s["defend"],
        "hard_counters": s["hard"], "soft_counters": s["soft"], "countered_by_spells": s["spells"], "synergies": s["syn"],
        "weaknesses": s["weak"], "bot_arena_note": s["bot"], "source": s["src"], "confidence": s["conf"],
    }
(ROOT / "data" / "cards_knowledge").mkdir(parents=True, exist_ok=True)
json.dump(out, open(ROOT / "data" / "cards_knowledge" / "ground_troops.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)

# validation
for n, c in out["cards"].items():
    assert c["how_to_play_it"] and c["how_to_defend_it"], n
    for sid in c["source"]:
        assert sid in SOURCES, (n, sid)
    # dataset flag check for targets
    a = api.get(n)
    if a and a["units"]:
        air = any(u["air"] for u in a["units"]); gnd = any(u["ground"] for u in a["units"]); bo = any(u["buildings_only"] for u in a["units"])
        exp = "buildings" if bo else "both" if air and gnd else "ground"
        if exp != c["targets"]:
            print("TARGET MISMATCH", n, c["targets"], "dataset:", exp)

lines = ["# Ground troop cards (generated 2026-11-26)", "",
         f"Data: `data/cards_knowledge/ground_troops.json` ({len(out['cards'])} cards). Built by `tools/build_ground_troops.py`.",
         "Card list: alviran table of 2026-11-07 (127 cards). HP is deckshop level 11 (current); damage/speed/range are the 2023 RoyaleAPI dataset (stale). "
         "Gameplay text is mostly Claude knowledge: confidence is medium at best, low for thin entries. Nothing verified in a live match.", ""]
for n, c in out["cards"].items():
    p = c["how_to_play_it"][0]
    df = c["how_to_defend_it"][0]
    lines.append(f"## {n} ({c['cost']} elixir, {c['rarity']}, confidence {c['confidence']})")
    lines.append(f"Targets {c['targets']}; hp L11 {c['hp_l11']}, damage L11 {c['dmg_l11']}, hit speed {c['hit_speed_s']} s, range {c['range_tiles']}, speed {c['speed_tiles_s']} tiles/s, count {c['count']}. "
                 f"Roles: {', '.join(c['role'])}. Play it: {p['situation']} ({p['placement']['lane']} lane, row {p['placement']['row']}, {p['placement']['from_river']} tiles from river; {p['timing']}). "
                 f"Defend with {df['counter_card']}: {df['why']} (trade {df['trade_elixir']}). Hard counters: {', '.join(c['hard_counters'])}. Spells that answer it: {', '.join(c['countered_by_spells'])}. "
                 f"Weaknesses: {', '.join(c['weaknesses'])}." + (f" Bots: {c['bot_arena_note']}" if c['bot_arena_note'] else ""))
    lines.append("")
(ROOT / "notes" / "cards_ground_troops.md").write_text("\n".join(lines), encoding="utf-8")
print(len(out["cards"]), "cards")
from collections import Counter
print(Counter(c["confidence"] for c in out["cards"].values()))
