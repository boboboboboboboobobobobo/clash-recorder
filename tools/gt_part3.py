"""Ground-troop knowledge, part 3 (newer cards; several are thin, marked low)."""
from build_ground_troops_core import P, D
from gt_part1 import C, S

C("Royal Ghost", 3, "legendary", 12, "ground", ["invisible bruiser", "bridge pressure"], ["invisible when not attacking"],
  [P("Bridge push", "bridge:A", "bridge", "support", "3 elixir")],
  [D("Knight", "pull:C", "kills", "0"), D("Valkyrie", "pull:C", "splash", "0")],
  ["Valkyrie", "Knight"], ["Skeletons"], ["Fireball"], ["Hog"], ["splash"], "low", None, src=S)
C("Magic Archer", 4, "legendary", 13, "both", ["piercing shots", "tower chip"], ["shoots through troops at the tower"],
  [P("Behind a tank", "behind:A", "behind tower", "Giant", "4 elixir; 7 tile range")],
  [D("Fireball", "mid:A", "kills", "0")],
  ["Fireball"], ["Knight"], ["Fireball"], ["Giant"], ["low hp"], "low", None, src=S)
C("Rascals", 5, "common", 13, "both", ["tank plus ranged", "pressure"], ["boy tank, two girls ranged"],
  [P("Bridge", "bridge:A", "bridge", "none", "5 elixir")],
  [D("Fireball", "mid:A", "kills the girls", "+1")],
  ["Fireball"], ["Knight"], ["Fireball"], ["Giant"], ["girls fragile"], "low", None, src=S)
C("Royal Hogs", 5, "rare", 7, "buildings", ["four fast hogs", "river jump"], ["jump river"],
  [P("Bridge", "bridge:A", "bridge", "none", "5 elixir")],
  [D("Skeleton Army", "pull:C", "swarm", "+1"), D("Valkyrie", "pull:C", "splash", "+1")],
  ["Valkyrie", "Cannon", "Arrows"], ["Knight"], ["Arrows"], ["Hog"], ["low hp"], "low", None, src=S)
C("Royal Recruits", 7, "common", 7, "ground", ["eight shield troops", "lane push"], ["split lanes"],
  [P("Both lanes", "bridge:A", "bridge", "none", "7 elixir")],
  [D("Fireball", "mid:A", "kills", "0")],
  ["Fireball"], ["Knight"], ["Fireball"], ["Hog"], ["expensive"], "low", None, src=S)
C("Goblin Giant", 6, "epic", 9, "buildings", ["tank", "spear goblin carrier"], ["spear goblins on back"],
  [P("Beatdown", "behind:A", "behind tower", "Wizard", "6 elixir")],
  [D("Inferno Tower", "front:A", "melt", "+1")],
  ["Inferno Tower"], ["Mini P.E.K.K.A"], ["Fireball"], ["Wizard"], ["expensive"], "low", None, src=S)
C("Ram Rider", 5, "legendary", 11, "buildings", ["charge", "snare"], ["snare on rider"],
  [P("Bridge", "bridge:A", "bridge", "support", "5 elixir")],
  [D("Skeleton Army", "pull:C", "swarm", "+1")],
  ["Skeleton Army", "Cannon"], ["Knight"], ["Fireball"], ["Lumberjack"], ["pull"], "low", None, src=S)
C("Wall Breakers", 2, "epic", 12, "buildings", ["suicide", "tower"], ["two kamikaze units"],
  [P("Tower chip", "bridge:A", "bridge", "none", "2 elixir")],
  [D("Skeletons", "pull:C", "kills", "+1"), D("Arrows", "mid:A", "kills", "+1")],
  ["Arrows", "Skeletons"], ["Knight"], ["Arrows"], ["Hog"], ["low hp"], "low", None, src=S)
C("Fisherman", 3, "legendary", 15, "ground", ["hook", "tank pull"], ["pulls enemies"],
  [P("Support", "behind:A", "behind tower", "tank", "3 elixir")],
  [D("Fireball", "mid:A", "kills", "0")],
  ["Fireball"], ["Knight"], ["Fireball"], ["Giant"], ["low hp"], "low", None, src=S)
C("Elixir Golem", 3, "rare", 14, "buildings", ["cheap tank", "elixir gain"], ["splits into elixir blobs"],
  [P("Early push", "bridge:A", "bridge", "none", "3 elixir")],
  [D("Knight", "pull:C", "kill", "+1")],
  ["Knight"], ["Valkyrie"], ["Fireball"], ["Hog"], ["gives elixir"], "low", None, src=S)
C("Battle Healer", 4, "rare", 8, "ground", ["support healer", "tank"], ["heals nearby"],
  [P("Support", "behind:A", "behind tower", "Giant", "4 elixir")],
  [D("Mini P.E.K.K.A", "mid:A", "kills", "0")],
  ["Mini P.E.K.K.A"], ["Knight"], ["Fireball"], ["Giant"], ["low damage"], "low", None, src=S)
C("Firecracker", 3, "common", 12, "both", ["ranged splash", "knockback"], ["fireworks"],
  [P("Support", "behind:A", "behind tower", "tank", "3 elixir")],
  [D("Arrows", "mid:A", "kills", "0")],
  ["Arrows"], ["Knight"], ["Arrows"], ["Giant"], ["low hp"], "low", None, ov={"stats_note": "dataset damage null; not guessed"}, src=S)
C("Heal Spirit", 1, "rare", 13, "both", ["heal", "cycle"], ["heals troops"],
  [P("Cycle", "bridge:A", "bridge", "none", "1 elixir")],
  [D("Arrows", "mid:A", "kills", "0")],
  ["Arrows"], ["Knight"], ["Arrows"], ["Giant"], ["low hp"], "low", None, ov={"stats_note": "no unit stats in dataset"}, src=S)
C("Electro Spirit", 1, "common", 4, "both", ["stun", "cycle"], ["stuns on contact"],
  [P("Stun support", "bridge:A", "bridge", "Hog", "1 elixir")],
  [D("Arrows", "mid:A", "kills", "0")],
  ["Arrows"], ["Knight"], ["Arrows"], ["Hog"], ["low hp"], "low", None, src=S)
C("Electro Giant", 7, "epic", 13, "buildings", ["reflecting tank", "beatdown"], ["zaps attackers"],
  [P("Beatdown", "behind:A", "behind tower", "support", "7 elixir")],
  [D("Inferno Tower", "front:A", "melt", "+1")],
  ["Inferno Tower", "Skeleton Army"], ["Mini P.E.K.K.A"], ["Poison"], ["Witch"], ["expensive"], "low", None, src=S)
C("Mother Witch", 4, "legendary", 15, "both", ["curse", "support"], ["turns enemies to hogs"],
  [P("Support", "behind:A", "behind tower", "tank", "4 elixir")],
  [D("Fireball", "mid:A", "kills", "0")],
  ["Fireball"], ["Knight"], ["Fireball"], ["Giant"], ["low hp"], "low", None, src=S)
C("Goblin Demolisher", 4, "rare", 12, "buildings", ["ranged splash", "kamikaze below half"], ["splash towers"],
  [P("Bridge", "bridge:A", "bridge", "none", "4 elixir")],
  [D("Fireball", "mid:A", "kills", "0")],
  ["Fireball"], ["Knight"], ["Fireball"], ["Giant"], ["low hp"], "low", None,
  ov={"hp_l11": 1300, "stats_note": "hp from deckshop; damage not in any source read; nerf/buff history: nerfed Jul+Oct 2024, buffed Jan+Jun+Dec 2025 (deckshop)"}, src=["S_DECK", "S_DEMO", "S_K"])
C("Goblin Machine", 5, "legendary", 15, "both", ["tank", "dual attack"], ["fist + rocket"],
  [P("Bridge", "bridge:A", "bridge", "none", "5 elixir")],
  [D("Mini P.E.K.K.A", "mid:A", "kills", "0")],
  ["Mini P.E.K.K.A"], ["Knight"], ["Fireball"], ["Giant"], ["pull"], "low", None, ov={"hp_l11": 2265, "stats_note": "hp from deckshop only"}, src=["S_DECK", "S_ALV", "S_K"])
C("Suspicious Bush", 2, "rare", 13, "buildings", ["sneaky tower chip", "cheap"], ["spawns 2 bush goblins on death"],
  [P("Tower chip", "bridge:A", "bridge", "none", "2 elixir")],
  [D("Arrows", "mid:A", "kills", "0")],
  ["Arrows"], ["Knight"], ["Arrows"], ["Hog"], ["low hp"], "low", None,
  ov={"hp_l11": 81, "stats_note": "bush hp 81 (deckshop); death spawn 2 Bush Goblins hp 304, dmg 227, hit 1.4 s (Sportskeeda search snippet)"}, src=["S_DECK", "S_SKD", "S_K"])
C("Rune Giant", 4, "epic", 9, "buildings", ["tank", "buff"], ["buffs allies"],
  [P("Support", "behind:A", "behind tower", "support", "4 elixir")],
  [D("Mini P.E.K.K.A", "mid:A", "kills", "0")],
  ["Mini P.E.K.K.A"], ["Knight"], ["Fireball"], ["Giant"], ["pull"], "low", None,
  ov={"hp_l11": 2816, "dmg_l11": 120, "stats_note": "hp deckshop current; dmg 120 from a pre-release Sportskeeda preview, may be stale"}, src=["S_DECK", "S_SKD", "S_K"])
C("Berserker", 2, "common", 9, "ground", ["fast cheap DPS", "support"], ["0.6 s attacks"],
  [P("Behind a tank", "behind:A", "behind tower", "tank", "2 elixir")],
  [D("Valkyrie", "pull:C", "kills", "+2"), D("Arrows", "mid:A", "no, 896 hp", "n/a")],
  ["Valkyrie", "Skeleton Army"], ["Knight"], ["Fireball"], ["Giant"], ["swarms"], "low", None,
  ov={"hp_l11": 896, "dmg_l11": 102, "hit_speed_s": 0.6, "range_tiles": 0.8, "stats_note": "hp deckshop; dmg 102, hit 0.6 from Sportskeeda search snippet (older hp listed 832); range unverified"}, src=["S_DECK", "S_SKD", "S_K"])
C("Spirit Empress", 3, "legendary", 15, "ground", ["spirit summoner", "variable cost"], ["cost 3 or 6 per alviran"],
  [P("Bridge", "bridge:A", "bridge", "none", "3 or 6 elixir")],
  [D("Fireball", "mid:A", "kills", "0")],
  ["Fireball"], ["Knight"], ["Fireball"], ["Giant"], ["unknown"], "low", None,
  ov={"hp_l11": 1121, "stats_note": "only hp (deckshop); cost 3 or 6 (alviran); no ability read"}, src=["S_DECK", "S_ALV"])
C("Ronin", 5, "legendary", 14, "ground", ["melee duelist", "defence", "counter-push"],
  ["parries one melee hit per 3.5 s"],
  [P("Defend first: hold Ronin for melee threats (P.E.K.K.A, Mega Knight, Prince), then counter-push", "pull:C",
     "place so that the first melee hit lands on him (starts charged), parry reflects 2x damage", "Ram Rider or Hog behind", "5 elixir")],
  [D("P.E.K.K.A", "mid:A", "high damage beats parry", "even"), D("Mini P.E.K.K.A", "mid:A", "dps", "+1"), D("Musketeer", "pull:C", "ranged ignores parry", "+1")],
  ["P.E.K.K.A", "Mega Knight", "Mini P.E.K.K.A", "Prince"], ["Valkyrie", "Knight"], ["Fireball", "Poison", "Rocket", "Lightning"],
  ["Ram Rider", "Golem", "Ice Wizard"], ["swarms", "ranged troops", "air"], "medium", None,
  ov={"hp_l11": 1779, "dmg_l11": 337, "hit_speed_s": 1.4, "stats_note": "ldshop guide: 337 dmg, 1.4 s, fast speed, 3.5 s parry cooldown (another source says 371 dmg); range short melee"}, src=["S_DECK", "S_LDS", "S_K"])
