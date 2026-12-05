"""Ground-troop knowledge, part 2."""
from build_ground_troops_core import P, D
from gt_part1 import C, S

C("Giant Skeleton", 6, "epic", 8, "ground", ["tank", "bomb carrier", "beatdown"], ["death bomb about 600+ splash on your support/tower"],
  [P("Beatdown tank with support behind", "behind:A", "behind the princess tower, support follows over the bridge", "Wizard/Witch behind", "6 elixir; do not leave him alone")],
  [D("Skeleton Army", "pull:C", "kills him before the bomb matters", "+3"), D("Inferno Tower", "front:A", "melts", "+2"), D("Cannon", "front:A", "pull away from tower line", "+3")],
  ["Inferno Tower", "Skeleton Army", "Mini P.E.K.K.A"], ["Barbarians"], ["Poison", "Fireball"], ["Wizard", "Witch", "Balloon"],
  ["bomb damages own troops", "slow", "ground only"], "low", None,
  ov={"stats_note": "hp 3361 deckshop vs 3424 dataset"}, src=S)
C("Golem", 8, "epic", 10, "buildings", ["super tank", "beatdown core"], ["splits into two Golemites + death damage"],
  [P("Double-elixir beatdown: Golem at the back", "behind:A", "place on the king-side corner behind the tower", "Baby Dragon, Night Witch, Mega Minion behind", "8 elixir; needs 10 elixir and a counterpush")],
  [D("Inferno Tower", "front:A", "melts Golem", "+3"), D("Skeleton Army", "pull:C", "swarm", "+1"), D("Mini P.E.K.K.A", "mid:A", "kills pieces", "-1")],
  ["Inferno Tower", "Inferno Dragon", "Skeleton Army"], ["Mini P.E.K.K.A", "Barbarians"], ["Poison", "Lightning"], ["Night Witch", "Baby Dragon", "Lumberjack"],
  ["very slow", "expensive", "ground only", "punishable on the opposite lane"], "medium", None,
  ov={"stats_note": "hp 5120 deckshop"}, src=S)
C("Dark Prince", 4, "epic", 7, "ground", ["charge splash", "mini tank", "support"], ["splash charge, shield absorbs first hits"],
  [P("Bridge charge together with a tank", "bridge:A", "place just behind a Giant/Golem as it crosses", "Giant ahead", "4 elixir; charge splash kills swarms")],
  [D("Mini P.E.K.K.A", "mid:A", "single target kills him", "+0"), D("Skeletons", "pull:C", "reset charge", "+3"), D("Minions", "mid:A", "air bypasses shield value", "+0")],
  ["Mini P.E.K.K.A", "Skeletons", "P.E.K.K.A"], ["Knight", "Musketeer"], ["Fireball"], ["Giant", "Hog Rider"],
  ["charge reset", "low dps without charge"], "low", None, src=S)
C("Royal Giant", 6, "common", 7, "buildings", ["ranged tank", "win condition", "siege"], ["shoots tower from 5 tiles"],
  [P("Bridge push to hit tower from range", "bridge:A", "place at the bridge; he fires at the tower from outside tower range edge", "Fisherman/Lightning/Hunter", "6 elixir")],
  [D("Skeletons", "pull:C", "pull him", "+3"), D("Inferno Tower", "front:A", "melts him", "+2"), D("Mini P.E.K.K.A", "mid:A", "kills him", "even")],
  ["Inferno Tower", "Mini P.E.K.K.A", "Cannon"], ["Skeleton Army"], ["Lightning", "Fireball"], ["Hunter", "Furnace", "Lightning"],
  ["slow", "ground only"], "medium", None, ov={"stats_note": "hp 3164 deckshop vs 3072"}, src=S)
C("Three Musketeers", 9, "rare", 7, "both", ["triple ranged DPS", "pressure", "split lanes"], ["three Musketeers 906 hp total each"],
  [P("Pressure split-lane push", "bridge:A", "one Musketeer in each lane then follow", "Battle Ram or Hog", "9 elixir; most expensive card")],
  [D("Fireball", "mid:A", "damages multiple", "+0"), D("Valkyrie", "pull:C", "splash around them", "-2"), D("Arrows", "mid:A", "poor", "n/a")],
  ["Fireball", "Valkyrie", "Hog Rider"], ["Knight", "Mini P.E.K.K.A"], ["Fireball", "Poison", "Lightning"], ["Battle Ram"],
  ["9 elixir", "low hp"], "low", None, ov={"stats_note": "hp 906 for three combined? deckshop 906 per unit; dataset 720"}, src=S)
C("Princess", 3, "legendary", 11, "both", ["long-range chipper", "tower sniper"], ["9 tile range, splash arrows"],
  [P("Behind a tank or across the river", "behind:A", "behind the princess tower", "tank ahead", "3 elixir; hits tower from beyond range")],
  [D("Arrows", "mid:A", "kills", "+0"), D("Knight", "bridge:A", "walk in", "+1"), D("Fireball", "mid:A", "kills", "-1")],
  ["Arrows", "Fireball", "Knight"], ["Mini P.E.K.K.A"], ["Arrows", "Fireball"], ["Giant", "Knight"], ["low hp", "slow"], "low", None,
  ov={"stats_note": "damage unavailable in dataset (null); not guessed"}, src=S)
C("Ice Wizard", 3, "legendary", 12, "both", ["slow aura", "support", "cheap splash"], ["slows enemies"],
  [P("Support behind tank", "behind:A", "behind the tower", "Hog or Giant", "3 elixir")],
  [D("Fireball", "mid:A", "kills", "+1"), D("Knight", "pull:C", "walks in", "+1"), D("Arrows", "mid:A", "no (688 hp)", "n/a")],
  ["Fireball", "Mini P.E.K.K.A"], ["Knight"], ["Fireball", "Poison"], ["Hog Rider", "Giant"], ["low hp"], "low", None, src=S)
C("Fire Spirit", 1, "common", 4, "both", ["suicide splash", "cycle"], ["kills swarms with 207 splash"],
  [P("Chip tower", "bridge:A", "drop at bridge to clear Skeletons/Goblins", "none", "1 elixir")],
  [D("Arrows", "mid:A", "kills", "-2"), D("Skeletons", "pull:C", "absorb", "0"), D("Knight", "pull:C", "kills", "+1")],
  ["Arrows"], ["Knight"], ["Arrows"], ["Hog Rider"], ["tiny hp"], "low", None, src=S)
C("Guards", 3, "epic", 6, "ground", ["swarm", "shielded"], ["three guards with shields"],
  [P("Distraction/defense", "pull:C", "centre pull", "tower", "3 elixir")],
  [D("Fireball", "mid:A", "breaks shield + kills", "+1"), D("Valkyrie", "pull:C", "splash", "+1"), D("Arrows", "mid:A", "removes shields partly", "0")],
  ["Valkyrie", "Fireball"], ["Arrows"], ["Fireball", "Poison"], ["Giant"], ["low hp"], "low", None, src=S)
C("Miner", 3, "legendary", 11, "ground", ["win condition", "chip", "cycle"], ["spawns anywhere, 40 tower damage per hit"],
  [P("Chip a tower or distract", "front:A", "can be placed on the enemy tower (use lane)", "Wall Breakers", "3 elixir")],
  [D("Skeletons", "pull:C", "kite", "+2"), D("Knight", "pull:C", "kill", "0"), D("Cannon", "front:A", "pull", "0")],
  ["Knight", "Cannon", "Mini P.E.K.K.A"], ["Skeletons"], ["Zap", "Fireball"], ["Poison", "Balloon"], ["tower damage low"], "low", None, src=S)
C("Sparky", 6, "legendary", 11, "ground", ["charge tank-killer", "pressure"], ["1331 splash after 4 s charge"],
  [P("Behind a tank", "behind:A", "behind your tower", "Knight ahead", "6 elixir; reset with Zap")],
  [D("Zap", "mid:A", "reset charge", "+4"), D("Electro Wizard", "mid:A", "reset", "+1"), D("Mini P.E.K.K.A", "mid:A", "kills", "-1")],
  ["Zap", "Electro Wizard", "Mini P.E.K.K.A"], ["Skeletons"], ["Zap", "Fireball"], ["Giant", "Knight"], ["slow charge reset"], "low", None, src=S)
C("Ice Spirit", 1, "common", 8, "both", ["freeze", "cycle"], ["freezes 1.1s"],
  [P("Freeze support", "bridge:A", "with Hog", "Hog Rider", "1 elixir")],
  [D("Arrows", "mid:A", "kills", "-2"), D("Skeletons", "pull:C", "absorb", "0"), D("Knight", "pull:C", "kills", "+1")],
  ["Arrows"], ["Knight"], ["Arrows"], ["Hog Rider"], ["tiny hp"], "low", None, src=S)
C("Bowler", 5, "epic", 13, "ground", ["push-back splash", "support"], ["pushes troops back"],
  [P("Behind tank", "behind:A", "behind tower", "Giant ahead", "5 elixir")],
  [D("Fireball", "mid:A", "kills", "+1"), D("Mini P.E.K.K.A", "mid:A", "dive", "0"), D("Skeleton Army", "pull:C", "swarm", "+2")],
  ["Mini P.E.K.K.A", "Skeleton Army"], ["Fireball"], ["Fireball"], ["Giant", "Golem"], ["slow", "no air"], "low", None, src=S)
C("Lumberjack", 4, "legendary", 14, "ground", ["fast DPS", "rage on death"], ["drops Rage when killed"],
  [P("Bridge push", "bridge:A", "place at bridge", "Ram Rider", "4 elixir")],
  [D("Skeleton Army", "pull:C", "swarm", "+1"), D("Mini P.E.K.K.A", "mid:A", "kills", "0"), D("Valkyrie", "pull:C", "kills", "0")],
  ["Skeleton Army", "Valkyrie"], ["Knight"], ["Fireball"], ["Ram Rider", "Hog"], ["rage helps enemy push"], "low", None, src=S)
C("Ice Golem", 2, "rare", 8, "buildings", ["cheap tank", "kite"], ["slow aura on death"],
  [P("Cheap tank in front of ranged support", "front:A", "in front of tower", "Musketeer", "2 elixir")],
  [D("Knight", "pull:C", "kill", "0"), D("Mini P.E.K.K.A", "mid:A", "kill", "+1")],
  ["Mini P.E.K.K.A"], ["Knight"], ["Fireball"], ["Musketeer"], ["low damage"], "low", None, src=S)
C("Elite Barbarians", 6, "common", 10, "ground", ["fast duo", "pressure"], ["very high DPS two units"],
  [P("Bridge spam", "bridge:A", "place at bridge", "Hog", "6 elixir")],
  [D("Skeleton Army", "pull:C", "swarm", "+3"), D("Valkyrie", "pull:C", "splash", "-1"), D("Mini P.E.K.K.A", "mid:A", "kill", "-1")],
  ["Skeleton Army", "Cannon", "Mini P.E.K.K.A"], ["Valkyrie"], ["Fireball"], ["Hog"], ["expensive"], "low", None, src=S)
C("Electro Wizard", 4, "legendary", 11, "both", ["stun", "support"], ["resets charges"],
  [P("Defence vs Sparky/Inferno", "pull:C", "centre", "tower", "4 elixir")],
  [D("Fireball", "mid:A", "kills", "0"), D("Mini P.E.K.K.A", "mid:A", "kills", "0")],
  ["Fireball"], ["Knight"], ["Fireball"], ["Giant"], ["low hp"], "low", None, src=S)
C("Dart Goblin", 3, "rare", 9, "both", ["fast ranged", "tower chip"], ["fast chip"],
  [P("Cycle chip", "bridge:A", "bridge", "none", "3 elixir")],
  [D("Arrows", "mid:A", "kills", "0"), D("Knight", "bridge:A", "kills", "+1")],
  ["Arrows"], ["Knight"], ["Arrows"], ["Hog"], ["low hp"], "low", None, src=S)
C("Executioner", 5, "epic", 14, "both", ["splash axe", "support"], ["splash line"],
  [P("Behind tank", "behind:A", "behind tower", "Giant", "5 elixir")],
  [D("Fireball", "mid:A", "kills", "0"), D("Mini P.E.K.K.A", "mid:A", "kills", "0")],
  ["Fireball"], ["Knight"], ["Fireball"], ["Giant"], ["slow"], "low", None, src=S)
C("Battle Ram", 4, "rare", 3, "buildings", ["fast charge", "win condition"], ["spawns two barbarians"],
  [P("Bridge", "bridge:A", "place at bridge", "support", "4 elixir")],
  [D("Skeletons", "pull:C", "kite", "+2"), D("Cannon", "front:A", "kill", "0")],
  ["Cannon", "Skeleton Army"], ["Knight"], ["Fireball"], ["Giant"], ["pull"], "low", None, src=S)
C("Goblin Gang", 3, "common", 9, "both", ["swarm", "cycle"], ["3 goblins + 3 spear goblins"],
  [P("Bridge chip", "bridge:A", "bridge", "none", "3 elixir")],
  [D("Arrows", "mid:A", "kill", "0"), D("Valkyrie", "pull:C", "splash", "+1")],
  ["Arrows", "Valkyrie"], ["Knight"], ["Arrows"], ["Goblin Barrel"], ["low hp"], "low", None, src=S)
C("Bandit", 3, "legendary", 13, "ground", ["dash", "mini tank"], ["dash damage x2"],
  [P("Dash on a tower", "bridge:A", "bridge", "support", "3 elixir")],
  [D("Knight", "pull:C", "kill", "0"), D("Skeletons", "pull:C", "kite", "+2")],
  ["Knight"], ["Skeletons"], ["Fireball"], ["Giant"], ["dash can be avoided"], "low", None, src=S)
C("Night Witch", 4, "legendary", 14, "ground", ["spawner", "support"], ["bats"],
  [P("Behind tank", "behind:A", "behind tower", "Golem", "4 elixir")],
  [D("Fireball", "mid:A", "kills", "0")],
  ["Fireball"], ["Knight"], ["Fireball"], ["Golem"], ["low hp"], "low", None, src=S)
C("Cannon Cart", 5, "epic", 15, "ground", ["shield cart", "support"], ["breaks into cannon"],
  [P("Bridge", "bridge:A", "bridge", "support", "5 elixir")],
  [D("Mini P.E.K.K.A", "mid:A", "kill", "0")],
  ["Mini P.E.K.K.A"], ["Knight"], ["Fireball"], ["Giant"], ["pull"], "low", None, src=S)
C("Mega Knight", 7, "legendary", 11, "ground", ["jump tank", "splash"], ["landing splash"],
  [P("Defence jump", "pull:C", "centre", "tower", "7 elixir")],
  [D("Skeleton Army", "pull:C", "swarm", "+2"), D("Inferno Tower", "front:A", "melt", "+2")],
  ["Inferno Tower", "Skeleton Army"], ["Mini P.E.K.K.A"], ["Fireball"], ["Giant"], ["expensive"], "low", None, src=S)
C("Hunter", 4, "epic", 10, "both", ["shotgun", "tank killer"], ["close range burst"],
  [P("Defence", "pull:C", "centre", "tower", "4 elixir")],
  [D("Fireball", "mid:A", "kills", "0")],
  ["Fireball"], ["Knight"], ["Fireball"], ["Giant"], ["short range"], "low", None, src=S)
C("Zappies", 4, "rare", 10, "both", ["stun", "chip"], ["three stunners"],
  [P("Support", "behind:A", "behind tower", "Giant", "4 elixir")],
  [D("Arrows", "mid:A", "kills", "+1")],
  ["Arrows", "Fireball"], ["Knight"], ["Arrows"], ["Giant"], ["low hp"], "low", None, src=S)
