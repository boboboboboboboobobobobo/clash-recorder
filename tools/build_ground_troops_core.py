"""Shared helpers for build_ground_troops.py (data/cards_knowledge/ground_troops.json).
Placement grid: tiles.py (18x32; left lane col 3, right lane col 14, centre between 8 and 9; own half rows 17..31;
river bank row 16.5 so from_river = row - 16.5)."""
DECK_HP = dict(l.rsplit(' ', 1) for l in """Skeletons 81|Skeleton Army 81|Guards 81|Spear Goblins 133|Goblins 202|Electro Spirit 215|Fire Spirit 215|Ice Spirit 215|Heal Spirit 215|Dart Goblin 261|Princess 261|Bomber 304|Archers 304|Firecracker 304|Wall Breakers 330|Royal Recruits 547|Dark Prince 1200|Elixir Golem 1569|Hog Rider 1697|Knight 1766|Ram Rider 1766|Valkyrie 1907|Battle Healer 1920|Prince 1920|Bowler 2081|Giant Skeleton 3361|Golem 5120|Royal Giant 3164|Goblin Giant 3110|P.E.K.K.A 3760|Electro Giant 3952|Giant 3968|Mega Knight 3993|Cannon Cart 1809|Royal Hogs 837|Miner 1210|Ice Golem 1228|Executioner 1280|Lumberjack 1282|Elite Barbarians 1341|Mini P.E.K.K.A 1390|Sparky 1451|Electro Wizard 714|Barbarians 716|Musketeer 721|Wizard 755|Witch 839|Fisherman 870|Hunter 885|Three Musketeers 906|Bandit 906|Night Witch 906|Battle Ram 967|Zappies 529|Magic Archer 529|Mother Witch 529|Ice Wizard 688|Royal Ghost 1152|Spirit Empress 1121|Ronin 1779|Berserker 896|Rune Giant 2816|Goblin Demolisher 1300|Goblin Machine 2265|Suspicious Bush 81|Rascals 1940""".split('|'))

def pl(spec):
    """'bridge:L' -> placement dict. kinds: bridge(row17), mid(row20), pull(8.5,20.5), front(row23), behind(row27), corner(row27 col1/16), king(8.5,28)."""
    kind, lane = spec.split(':')
    rows = {'bridge': 17, 'mid': 20, 'pull': 20.5, 'front': 23, 'behind': 27, 'corner': 27, 'king': 28}
    r = rows[kind]
    if lane == 'C' or kind in ('pull', 'king'):
        col, ln = 8.5, 'centre'
    elif lane == 'L':
        col, ln = (1 if kind == 'corner' else 3), 'left'
    elif lane == 'R':
        col, ln = (16 if kind == 'corner' else 14), 'right'
    else:  # 'A' = either lane, mirror (shown for left; use col 17-col for right)
        col, ln = (1 if kind == 'corner' else 3), 'either (mirror col 17-col for the right lane)'
    return {"col": col, "row": r, "from_river": round(r - 16.5, 1), "lane": ln}

def P(situation, place, timing, support, elixir):
    return {"situation": situation, "placement": pl(place), "timing": timing, "support": support, "elixir_note": elixir}

def D(counter, place, why, trade):
    return {"counter_card": counter, "placement": pl(place), "why": why, "trade_elixir": trade}
