"""Ground-troop knowledge, part 1 (classic cards). Gameplay text is Claude knowledge unless a source id is cited;
numbers come from deckshop (hp, current) and the 2023 RoyaleAPI dataset (damage, speed, range)."""
from build_ground_troops_core import P, D

CARDS = {}


def C(name, cost, rar, arena, tg, role, threats, play, defend, hard, soft, spells, syn, weak, conf,
      bot=None, ov=None, src=()):
    CARDS[name] = dict(cost=cost, rar=rar, arena=arena, tg=tg, role=role, threats=threats, play=play,
                       defend=defend, hard=hard, soft=soft, spells=spells, syn=syn, weak=weak, conf=conf,
                       bot=bot, ov=ov or {}, src=list(src))


S = ["S_DECK", "S_API", "S_K"]

C("Knight", 3, "common", 0, "ground", ["mini-tank", "cheap defender", "cycle"],
  ["chips a tower for ~200 per hit", "soaks damage for ranged support"],
  [P("After defending a push, keep the Knight alive and walk him over", "pull:C",
     "place at the centre pull on defence, let him follow the enemy back over the bridge", "Musketeer or Archers behind him",
     "3 elixir; profit only if he survives to hit the tower"),
   P("Tank for a ranged card when you have no Giant", "front:A", "drop in front of your princess tower in the same lane as the support",
     "Musketeer/Archers one tile behind", "dies fast to Mini P.E.K.K.A or Valkyrie")],
  [D("Knight", "pull:C", "melee mirror; the tower decides the fight", "even"),
   D("Skeletons", "pull:C", "kite him so the tower hits for free", "+2 for you"),
   D("Mini P.E.K.K.A", "mid:A", "Mini out-damages him (720 vs ~200 per hit)", "about even")],
  ["Mini P.E.K.K.A", "Valkyrie", "Skeleton Army"], ["Musketeer", "Wizard"], ["Fireball only with other damage"],
  ["Archers", "Musketeer", "Giant"], ["low DPS", "no air targeting", "dies to Mini P.E.K.K.A and Valkyrie"], "medium",
  "Very common in arena 1-3 bots; targets the nearest building, easy to kite with Skeletons.", src=S)
C("Archers", 3, "common", 0, "both", ["ranged DPS", "support", "anti-air"], ["kills Minions/Bats", "chips towers from 5 tiles"],
  [P("Support behind a Giant or Knight push", "behind:A", "place so they come into range when the tank crosses the river", "Giant or Knight ahead",
     "3 elixir for 2 units"),
   P("Defence versus air or low-HP ground", "pull:C", "centre pull, a tile behind your tower", "tower fires too", "even vs 3-elixir cards")],
  [D("Arrows", "mid:A", "kills both (304 hp each)", "even, usually +"),
   D("Valkyrie", "pull:C", "surrounds and splashes both", "about +1"),
   D("Knight", "bridge:A", "walks into them; the tower helps", "even")],
  ["Arrows", "Fireball", "Valkyrie"], ["Knight", "Mini P.E.K.K.A"], ["Arrows", "Fireball", "Zap (stun only)"],
  ["Giant", "Knight", "Valkyrie"], ["fragile 304 hp", "any splash kills them", "low damage"], "medium",
  "Common in arena 1-3 bots; Arrows or Valkyrie.", ov={"range_tiles": 5.0}, src=S)
C("Goblins", 2, "common", 1, "ground", ["cheap swarm", "cycle", "tower chipper"], ["fast chip damage (3 goblins)"],
  [P("Cheap punish when the opponent is tapped out", "bridge:A", "drop at the bridge in the lane where their push just died",
     "none needed", "2 elixir for 3 very fast daggers")],
  [D("Arrows", "mid:A", "kills all three", "+0 to +1 for you"), D("Valkyrie", "pull:C", "splash kills the group", "+2"),
   D("Skeleton Army", "pull:C", "out-count them", "-1")],
  ["Arrows", "Valkyrie", "Wizard", "Fireball"], ["Knight", "Mini P.E.K.K.A"], ["Arrows", "Zap", "Fireball"],
  ["Goblin Barrel", "Spear Goblins", "Goblin Gang"], ["very low HP", "any splash"], "medium",
  "Arena 1-3 bots drop 3-goblin groups; Valkyrie or Arrows clears them.",
  ov={"dmg_l11": 120, "hit_speed_s": 1.1, "speed_tiles_s": 2.0,
      "stats_note": "dataset has no damage for Goblins; values copied from the Goblin Gang goblin entry (same unit), assumption"}, src=S)
C("Spear Goblins", 2, "common", 1, "both", ["cheap ranged", "air defence", "cycle"], ["chip from 5.5 range", "distract tanks"],
  [P("Cycle card to chip the tower", "bridge:A", "drop at the bridge after their elixir is spent", "none", "2 elixir")],
  [D("Arrows", "mid:A", "kills all three", "+1"), D("Knight", "pull:C", "kills them one by one", "+1"),
   D("Valkyrie", "pull:C", "splash", "+2")],
  ["Arrows", "Valkyrie", "Wizard"], ["Knight"], ["Arrows", "Zap", "Fireball"], ["Goblin Barrel", "Goblins", "Giant"],
  ["tiny HP", "any splash"], "medium", "Arena 1-3 bots love them; they also shoot your air units.", src=S)
C("Giant", 5, "rare", 0, "buildings", ["tank", "win condition", "beatdown core"],
  ["walks to the tower ignoring troops", "absorbs damage for support"],
  [P("Elixir lead (8+) and opponent just spent in the other lane: back-line Giant", "behind:A",
     "place behind the princess tower so support arrives together", "Musketeer/Mini P.E.K.K.A behind, Knight in front",
     "5 elixir; commit support only after he crosses the river"),
   P("Opposite-lane punish when they overspend in one lane", "bridge:A", "drop at the bridge, add support about 3 s later",
     "Archers behind", "wasted if answered by Mini P.E.K.K.A")],
  [D("Mini P.E.K.K.A", "mid:A", "high single-target DPS", "+1 for you"), D("Knight", "pull:C", "tower plus Knight", "+2"),
   D("Skeletons", "pull:C", "pull him to the centre so the tower hits", "+4")],
  ["Mini P.E.K.K.A", "P.E.K.K.A", "Inferno Tower"], ["Knight", "Barbarians"], ["Fireball with support", "Poison"],
  ["Musketeer", "Mini P.E.K.K.A", "Witch", "Wizard"], ["slow", "ignores troops", "alone he dies to Mini P.E.K.K.A"], "medium",
  "Arena 1-3 bots play him often; pull to the middle with Skeletons then kill with Mini P.E.K.K.A.",
  ov={"stats_note": "dataset hp L11 4091 vs deckshop 3968 current; damage may have shifted"}, src=S + ["S_PB"])
C("Mini P.E.K.K.A", 4, "rare", 0, "ground", ["tank killer", "high DPS", "defence"], ["kills tanks in 4-5 hits", "chips towers ~720 per hit"],
  [P("Counter-push after killing a tank", "pull:C", "keep him alive after defending and walk him over", "Musketeer behind",
     "4 elixir; each tower hit ~720")],
  [D("Mini P.E.K.K.A", "mid:A", "mirror; the later drop gets the first hit", "even"), D("Skeletons", "pull:C", "1-elixir kite", "+3"),
   D("Valkyrie", "pull:C", "tank plus splash with tower", "even")],
  ["Skeleton Army", "Skeletons", "Cannon", "Inferno Tower", "P.E.K.K.A"], ["Valkyrie", "Knight", "Barbarians"],
  ["Fireball", "Rocket"], ["Musketeer", "Archers", "Knight"], ["swarms", "slow swing (1.6 s)", "no air"], "medium",
  "Arena 1-3 bots drop him at the bridge; Skeletons or Knight in the middle.", ov={"stats_note": "hp 1390 deckshop vs 1361 dataset"}, src=S)
C("Musketeer", 4, "rare", 0, "both", ["ranged DPS", "anti-air", "support"], ["kills air", "chips towers from 6 range"],
  [P("Support behind a tank", "behind:A", "place behind the princess tower, step forward when the tank crosses", "Giant/Knight ahead",
     "4 elixir; 721 hp"),
   P("Anti-air defence", "pull:C", "1-2 tiles behind the tower on the attacked side", "tower", "trades well vs Minions/Balloon")],
  [D("Fireball", "mid:A", "688 damage leaves her at ~33 hp; pair with Zap/Arrows", "+0 to +1"),
   D("Mini P.E.K.K.A", "mid:A", "dives and kills", "even"), D("Knight", "bridge:A", "tank for a Musketeer", "even")],
  ["Fireball", "Mini P.E.K.K.A", "Hog Rider"], ["Valkyrie", "Prince", "Knight"], ["Fireball", "Poison", "Lightning"],
  ["Giant", "Knight", "Valkyrie"], ["721 hp", "single target"], "medium", "Frequent in arena 1-3 bots.", src=S)
C("Bomber", 2, "common", 2, "ground", ["splash support", "anti-swarm", "cheap"], ["splash kills Skeletons/Goblins/Spear Goblins"],
  [P("Behind a Knight to clear swarms", "behind:A", "behind the tower; he throws over a tank", "tank ahead", "2 elixir")],
  [D("Arrows", "mid:A", "kills him", "even"), D("Knight", "pull:C", "tower plus Knight", "+1"), D("Musketeer", "pull:C", "outranges", "+1")],
  ["Musketeer", "Arrows", "Mini P.E.K.K.A"], ["Knight"], ["Arrows", "Zap", "Fireball"], ["Giant", "Knight"],
  ["304 hp", "no air", "slow throw 1.8 s"], "medium", "Arena 1-3 bots drop it behind tanks.", src=S)
C("Skeletons", 1, "common", 2, "ground", ["cycle", "kite", "distract"], ["3 units, 81 hp each", "distract Giant/Mini P.E.K.K.A"],
  [P("Kite a tank to the centre", "pull:C", "drop when the tank is 2-3 tiles past the river", "none", "1 elixir, up to +4 versus Giant")],
  [D("Arrows", "mid:A", "kills all", "-2 for you"), D("Knight", "pull:C", "kills slowly", "even")],
  ["Arrows", "Valkyrie", "Bomber", "Fireball"], ["Knight"], ["Arrows", "Zap", "Fireball"], ["Skeleton Army", "Ice Spirit", "Hog Rider"],
  ["tiny HP", "any splash"], "medium", "Rarely alone in arena 1-3.", src=S)
C("Valkyrie", 4, "rare", 2, "ground", ["melee splash", "mini-tank", "swarm counter"], ["splash wipes Skeleton Army/Goblins/Barbarians"],
  [P("Defend and counter-push with the tower", "front:A", "place in the lane facing the push", "Musketeer behind", "4 elixir")],
  [D("Mini P.E.K.K.A", "mid:A", "single-target DPS", "even"), D("Musketeer", "pull:C", "ranged", "+1"), D("Cannon", "front:A", "building", "+1")],
  ["Mini P.E.K.K.A", "P.E.K.K.A", "Inferno Tower"], ["Musketeer", "Archers", "Minions"], ["Fireball", "Poison"],
  ["Musketeer", "Archers", "Giant"], ["no air", "high-DPS single target"], "medium", "Bots use it for lane defence.", src=S)
C("Barbarians", 5, "common", 3, "ground", ["5-unit DPS", "swarm", "pressure"], ["~960 combined DPS"],
  [P("Defence into offence at the bridge", "pull:C", "place at the centre pull then walk over", "Archers behind", "5 elixir; good vs Knight, bad vs Valkyrie")],
  [D("Valkyrie", "pull:C", "splash kills the group", "+1"), D("Fireball", "mid:A", "hits most", "+1"), D("Skeleton Army", "pull:C", "swarm", "+1")],
  ["Valkyrie", "Wizard", "Fireball"], ["Arrows", "Knight"], ["Fireball", "Poison", "Arrows"], ["Archers", "Wizard"],
  ["no air", "splash"], "medium", "Arena 1-3 bots drop Barbarians; Valkyrie or Fireball.", ov={"stats_note": "hp 716 deckshop vs 670 dataset"}, src=S)
C("Wizard", 5, "rare", 4, "both", ["splash ranged", "support", "anti-swarm"], ["splash vs groups"],
  [P("Behind a tank", "behind:A", "behind the princess tower and step up", "Giant/Knight ahead", "5 elixir; 755 hp")],
  [D("Fireball", "mid:A", "688 plus any chip kills him", "+1"), D("Mini P.E.K.K.A", "mid:A", "dives", "+1"), D("Knight", "bridge:A", "tank", "even")],
  ["Fireball", "Mini P.E.K.K.A", "Hog Rider"], ["Knight"], ["Fireball", "Lightning", "Poison"], ["Giant", "Knight", "Valkyrie"],
  ["low HP", "expensive"], "medium", "Bots use it behind Giant.", ov={"stats_note": "hp 755 deckshop vs 720 dataset"}, src=S)
C("Hog Rider", 4, "rare", 5, "buildings", ["win condition", "fast", "cycle"], ["fast 2-3 tower hits per push"],
  [P("Cycle at the bridge when their counters are not in hand", "bridge:A", "drop when they spend on defence", "Ice Spirit or Skeletons", "4 elixir")],
  [D("Skeletons", "pull:C", "distract", "+3"), D("Cannon", "front:A", "pulls and kills", "+1"), D("Mini P.E.K.K.A", "mid:A", "kills fast", "even")],
  ["Cannon", "Tesla", "Mini P.E.K.K.A", "Inferno Tower"], ["Skeletons", "Knight"], ["Zap (stun)", "Fireball with support"],
  ["Ice Spirit", "Fireball", "Musketeer"], ["building pull", "no tower control"], "medium", "Bots drop it at the bridge.", src=S)
C("P.E.K.K.A", 7, "epic", 6, "ground", ["heavy tank killer", "beatdown", "expensive defence"], ["816 per hit"],
  [P("Back-line P.E.K.K.A when ahead in elixir", "behind:A", "behind the princess tower", "Bandit/Battle Ram", "7 elixir; wants 10 elixir")],
  [D("Skeleton Army", "pull:C", "swarm", "+3"), D("Inferno Tower", "front:A", "burns hp", "+3"), D("Cannon", "front:A", "pull", "+3")],
  ["Skeleton Army", "Inferno Tower", "Cannon", "Barbarians"], ["Mini P.E.K.K.A"], ["Poison", "Fireball"], ["Bandit", "Battle Ram", "Wizard"],
  ["slow", "swarms", "no air"], "medium", "Rare in arena 1-3.", src=S)
C("Skeleton Army", 3, "epic", 6, "ground", ["swarm", "tank killer", "high DPS"], ["15 skeletons, 81 hp each"],
  [P("Defence versus a tank", "pull:C", "put them 5-6 tiles from the tower in the middle", "tower", "3 elixir, +3 versus tank")],
  [D("Arrows", "mid:A", "kills all", "0"), D("Valkyrie", "pull:C", "splash", "+1"), D("Wizard", "front:A", "splash", "+2")],
  ["Arrows", "Valkyrie", "Wizard", "Fireball", "Bomber"], ["Knight"], ["Arrows", "Zap", "Fireball"], ["Goblin Barrel", "Bomber"],
  ["any splash"], "medium", "Arena 1-3 bots may use it versus your Giant.",
  ov={"dmg_l11": 81, "stats_note": "15 x skeleton 81 hp (deckshop Skeletons); 2023 dataset lists 51 hp, treat as stale"}, src=S)
C("Witch", 5, "epic", 6, "both", ["splash support", "spawner", "pressure"], ["spawns skeletons, splash"],
  [P("Behind a tank", "behind:A", "behind princess", "tank ahead", "5 elixir; kill her first")],
  [D("Fireball", "mid:A", "damages Witch plus skeletons", "+1"), D("Valkyrie", "pull:C", "splash", "+1"), D("Mini P.E.K.K.A", "mid:A", "dives", "+1")],
  ["Fireball", "Valkyrie", "Mini P.E.K.K.A"], ["Arrows"], ["Fireball", "Poison", "Lightning"], ["Giant", "Golem", "Knight"],
  ["low HP", "slow"], "medium", None, src=S)
C("Prince", 5, "epic", 7, "ground", ["charge tank", "win condition", "heavy hitter"], ["charge hit about 392"],
  [P("Bridge charge", "bridge:A", "place at the bridge", "support", "5 elixir")],
  [D("Skeletons", "pull:C", "reset the charge", "+4"), D("Mini P.E.K.K.A", "mid:A", "kills him", "+1"), D("Cannon", "front:A", "pull", "+2")],
  ["Skeleton Army", "Mini P.E.K.K.A", "Cannon", "Inferno Tower"], ["Knight", "Valkyrie"], ["Fireball", "Poison"],
  ["Dark Prince", "Musketeer"], ["distraction resets charge"], "medium", None, src=S)
