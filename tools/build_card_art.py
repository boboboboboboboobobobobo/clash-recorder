"""Download the card-art library into data/card_art/ (PNG only) and write data/card_art/manifest.json.

Source: RoyaleAPI/cr-api-assets (GitHub), folder cards-150 (150x180 px card art with frame; public image repo, last commit
2026-03-05). Names/elixir: data/cards_all.json (2023) plus NEW_CARDS below (costs read 2026-11-26 from deckshop.pro card pages,
the ones marked None could not be verified and stay unknown). Evolution (-ev1), hero and super variants and the tower princess
are skipped. Ronin is missing from that repo and comes from deckshop.pro (/img/card_ed/Ronin.png).
Only image files are fetched; each download must start with the PNG signature. Re-run is idempotent (existing files are kept).

    python tools/build_card_art.py            # images + manifest
    python tools/build_card_art.py extra      # data/draft_extra.json (cards draft.json lacks)
    python tools/build_card_art.py digits     # elixir digit templates (needs the images; uses exemplars/ and draft crops)
"""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "card_art"
RAW = "https://raw.githubusercontent.com/RoyaleAPI/cr-api-assets/master/cards-150/{}.png"
TREE = "https://api.github.com/repos/RoyaleAPI/cr-api-assets/git/trees/master?recursive=1"
UA = {"User-Agent": "clash-card-art-builder"}
# slug -> (name, elixir or None, note)
NEW_CARDS = {
    "berserker": ("Berserker", 2, "deckshop.pro"), "boss-bandit": ("Boss Bandit", 6, "deckshop.pro"),
    "goblin-curse": ("Goblin Curse", 2, "deckshop.pro"), "goblin-demolisher": ("Goblin Demolisher", 4, "deckshop.pro"),
    "goblin-machine": ("Goblin Machine", 5, "deckshop.pro"), "goblinstein": ("Goblinstein", 5, "deckshop.pro"),
    "little-prince": ("Little Prince", 3, "deckshop.pro"), "rune-giant": ("Rune Giant", 4, "deckshop.pro"),
    "spirit-empress": ("Spirit Empress", 6, "deckshop.pro"), "suspicious-bush": ("Suspicious Bush", 2, "deckshop.pro"),
    "vines": ("Vines", 3, "deckshop.pro"), "void": ("Void", 5, "deckshop.pro"),
    "heal": ("Heal", None, "unverified"),
    "baby-goblins": ("Baby Goblins", None, "unverified"), "barbarian-launcher": ("Barbarian Launcher", None, "unverified"),
    "cannoneer": ("Cannoneer", None, "unverified"), "dagger-duchess": ("Dagger Duchess", None, "unverified"),
    "rocket-silo": ("Rocket Silo", None, "unverified"), "royal-chef": ("Royal Chef", None, "unverified"),
    "warmth": ("Warmth", None, "unverified"), "wizard-trio": ("Wizard Trio", None, "unverified"),
}
# Costs read off the in-game elixir drop that differ from data/cards_all.json (2023): name -> (elixir, note). Applied to the manifest.
COST_FIXES = {"Goblin Hut": (4, "read off the in-game elixir drop (4 real hand crops, 2026-12-04); data/cards_all.json (2023) says 5")}
# The game's current picture where the downloaded file shows an older one: slug -> files made by tools/build_alt_art.py from saved crops.
ALT_FILES = {"bandit": ["bandit-game2026.png"]}
# Tower troops (shield-shaped frame) are never offered in a draft; fire-spirits is byte-identical art to fire-spirit.
NOT_DRAFTABLE = {"baby-goblins", "cannoneer", "dagger-duchess", "royal-chef", "rocket-silo", "wizard-trio"}
SKIP = {"fire-spirits"}
EXTRA_URLS = {"ronin": ("Ronin", 5, "https://www.deckshop.pro/img/card_ed/Ronin.png")}


def get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read()


def build_digits() -> int:
    """Elixir digit templates data/card_art/digits/<d>.png: mean glyph of the drop digit over labelled in-game crops.
    Labels: hand-card exemplars (folder name -> library cost) and draft crops the art matcher names with score >= 0.93."""
    sys.path.insert(0, str(ROOT))
    import cv2
    import numpy as np
    from clash_recorder import cardart
    ca = cardart.CardArt()
    cost_of = {n: c for n, c in zip(ca.names, ca.costs) if c is not None}
    glyphs: dict = {}
    for d in sorted((ROOT / "exemplars").iterdir()):
        for f in d.glob("*.png"):
            if d.name in cost_of:
                img = cv2.imread(str(f))
                g = cardart.digit_glyph(img) if img is not None else None
                if g is not None:
                    glyphs.setdefault(int(cost_of[d.name]), []).append(("exemplar", g))
    for f in sorted((ROOT / "data" / "screens_draft" / "cards").glob("_*/*.png")):
        img = cv2.imread(str(f))
        if img is None:
            continue
        name, sc, _m = ca.identify(img, use_drop=False)
        g = cardart.digit_glyph(img)
        if name and sc >= 0.93 and g is not None and name in cost_of:
            glyphs.setdefault(int(cost_of[name]), []).append(("draft", g))
    dd = OUT / "digits"
    dd.mkdir(parents=True, exist_ok=True)
    for d, lst in sorted(glyphs.items()):
        m = np.mean([g for _s, g in lst], axis=0)
        cv2.imwrite(str(dd / f"{d}.png"), np.clip(m, 0, 255).astype(np.uint8))
        print(f"digit {d}: {len(lst)} samples ({sorted({s for s, _ in lst})})")
    return 0


# Champions (excluded from Triple Draft like the champions in cards_all) that cards_all.json predates.
NEW_CHAMPIONS = {"Boss Bandit", "Goblinstein", "Little Prince", "Spirit Empress"}


def build_extra() -> int:
    """data/draft_extra.json: neutral draft entries for library cards that data/draft.json has no record for, plus cost fixes
    (costs read in game from the elixir drop win over draft.json's assumed ones). draftflow.load_draft_extra() merges it."""
    sys.path.insert(0, str(ROOT))
    from clash_recorder import draft
    doc = draft.load()
    man = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))["cards"]
    out: dict = {}
    nocost = []
    for c in man:
        if not c.get("draftable", True):
            continue
        n = draft._n(c["name"])
        rec = {}
        if c["elixir"] is not None:
            rec["elixir"] = int(c["elixir"])
        else:
            nocost.append(c["name"])
        if c["name"] in NEW_CHAMPIONS:
            rec["excluded"] = True
        if n in doc["_cards"]:
            have = doc["_extra"].get(n)
            if have and c["elixir"] is not None and have.get("elixir") != c["elixir"]:
                rec["note"] = f"cost fix: draft.json extra_cards says {have.get('elixir')}"
                out[c["name"]] = rec
            continue
        rec.update({"tier": doc["defaults"]["tier"], "roles": [], "note": "no role data in draft.json: neutral default tier, no roles"})
        out[c["name"]] = rec
    (ROOT / "data" / "draft_extra.json").write_text(json.dumps(
        {"_note": "Generated by tools/build_card_art.py extra; draft.json is untouched. Only elixir/excluded are read by "
                  "draftflow.load_draft_extra().", "cards": out, "no_cost_known": nocost}, indent=1), encoding="utf-8")
    print(len(out), "entries;", len(nocost), "without a cost:", nocost)
    return 0


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "digits":
        return build_digits()
    if len(sys.argv) > 1 and sys.argv[1] == "extra":
        return build_extra()
    OUT.mkdir(parents=True, exist_ok=True)
    tree = json.loads(get(TREE))["tree"]
    slugs = sorted(e["path"][10:-4] for e in tree if e["path"].startswith("cards-150/") and e["path"].endswith(".png"))
    slugs = [s for s in slugs if not re.search(r"-ev1$|-hero$|-hero-ev1$|^super-", s) and s != "tower-princess" and s not in SKIP]
    known = {c["key"]: c for c in json.loads((ROOT / "data" / "cards_all.json").read_text(encoding="utf-8"))["cards"]}
    cards = []
    jobs = [(s, RAW.format(s)) for s in slugs] + [(s, v[2]) for s, v in EXTRA_URLS.items()]
    for slug, url in jobs:
        if slug in known:
            name, cost, note = known[slug]["name"], known[slug]["elixir"], "data/cards_all.json"
        elif slug in NEW_CARDS:
            name, cost, note = NEW_CARDS[slug]
        else:
            name, cost, note = EXTRA_URLS[slug][0], EXTRA_URLS[slug][1], "deckshop.pro"
        f = OUT / f"{slug}.png"
        if not f.exists():
            data = get(url)
            if data[:8] != b"\x89PNG\r\n\x1a\n":
                print("skip (not a PNG):", url)
                continue
            f.write_bytes(data)
        if name in COST_FIXES:
            cost, note = COST_FIXES[name]
        cards.append({"slug": slug, "name": name, "elixir": cost, "cost_source": note, "draftable": slug not in NOT_DRAFTABLE, "file": f.name, "source_url": url,
                      "bytes": f.stat().st_size})
        alts = [a for a in ALT_FILES.get(slug, []) if (OUT / a).exists()]
        if alts:
            cards[-1]["alt_files"] = alts
    doc = {"note": "Card art for data/draft cards; see tools/build_card_art.py", "count": len(cards),
           "total_bytes": sum(c["bytes"] for c in cards), "cards": cards}
    (OUT / "manifest.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
    print(len(cards), "cards,", doc["total_bytes"], "bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
