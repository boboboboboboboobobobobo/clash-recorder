"""Learn a Q adjustment for getting through an opponent's response.

Uses the original 74 observation features. An option is the same as in
brain_q.decide, including the second placement step. No live rule switches.
"""
import argparse
import json
from pathlib import Path
import numpy as np
import train_tower_q as tq
import brain_q as q

ROOT = Path("state/rl/offense")


def targets(x, y):
    """Action value relative to waiting when the opponent continues to respond."""
    wait = x[:, 30] == 1
    diff = y - y[wait][np.cumsum(wait)-1]
    # Deal damage early enough to connect even if the attack gets stopped later.
    # Distinguish taking a tower from distributing damage over both lanes.
    dealt = .32 * diff[:, 1] + .68 * diff[:, 6]
    crowns = .30 * diff[:, 4] + .70 * diff[:, 9]
    material = (.65 * diff[:, 2] + .35 * diff[:, 7]) / 10
    saved = -.60 * diff[:, 0] - .40 * diff[:, 5]
    return np.stack([dealt, crowns, material, saved], axis=1)


def merge(base, models, mix, patience, defense=1.):
    """Fold each branch's own normalization into its weights before combining."""
    coeff = np.asarray(mix, dtype=np.float32).reshape(4,1) / len(models)
    parts = [[base[k] for k in ("W0","W1","W2","b0","b1","b2")]]
    parts[0][2] = defense * parts[0][2]
    parts[0][5] = defense * parts[0][5]
    for p, mu, sd in models:
        w0, w1, w2, b0, b1, b2 = p
        # raw = standardized * base.sd + base.mu
        adjusted = (base["sd"]/sd)[:,None] * w0
        offset = b0 + ((base["mu"]-mu)/sd) @ w0
        parts.append([adjusted, w1, w2@coeff, offset, b1, b2@coeff])
    h1,h2 = np.sum([p[1].shape for p in parts],axis=0)
    block = np.zeros((h1,h2),np.float32)
    a = b = 0
    for p in parts:
        n,m = p[1].shape
        block[a:a+n,b:b+m] = p[1]
        a,b = a+n,b+m
    return dict(base, W0=np.hstack([p[0] for p in parts]), W1=block,
                W2=np.vstack([p[2] for p in parts]), b0=np.concatenate([p[3] for p in parts]),
                b1=np.concatenate([p[4] for p in parts]), b2=sum(p[5] for p in parts),
                wait_bias=np.float32(patience))


def stats(net,x,y):
    w = x[:,30]==1
    start = np.flatnonzero(w)
    scores = q.forward(net,x) + w*float(net["wait_bias"])
    top = np.maximum.reduceat(scores,start)
    best = np.minimum.reduceat(np.where(scores==top[np.cumsum(w)-1],np.arange(len(x)),len(x)),start)
    return np.round([w[best].mean(), y[best,6].mean()*1000, y[best,5].mean()*1000, y[best,9].mean()],3)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--folder",type=Path,default=ROOT/"labels")
    p.add_argument("--out",type=Path,default=ROOT/"models")
    p.add_argument("--base",type=Path,default=Path("state/backups/20261213/offense/q.npz"))
    p.add_argument("--epochs",type=int,default=24)
    args=p.parse_args()
    files = sorted(f for f in args.folder.glob("*.npz") if not f.name.endswith(".tmp.npz"))
    seeds = sorted({int(f.stem.split("_")[0]) for f in files})
    if len(seeds)<5 or {f.stem for f in files}!={f"{s}_{k}" for s in seeds for k in tq.sp.ARCHETYPES}:
        p.error("Use at least five complete seeds covering every deck")
    # Keep separate match seeds for validation, across every sampling pass.
    held = set(seeds[4::5])
    splits = []
    for val in (False,True):
        selected = [f for f in files if (int(f.stem.split("_")[0]) in held)==val]
        x,y = tq.load(selected)
        print("validation" if val else "train",len(selected),"matches",int(x[:,30].sum()),"boards",len(x),"rows")
        splits.append((x,targets(x,y)))
    models = [tq.fit(*splits,i,args.epochs,validation_weights=(1.,.45,.12,.12)) for i in (24,92)]
    base = q.load(args.base)
    if not base or "B_W0" not in base:
        p.error("Expected the installed defensive model with a base network")
    # Each recipe weights learned damage, crowns, material, and self damage prevented.
    recipes = {
        "tempo": ([.50,.13,.24,.03],.65,1.),
        "push": ([1.10,.30,.35,.04],.71,1.),
        "finish": ([.76,1.20,.38,.05],.72,1.),
        "support": ([.85,.22,.80,.08],.68,1.),
        "trade": ([.70,.24,.36,.10],.66,.80),
        "burst": ([1.65,.20,.50,.05],.80,1.),
        "finish76": ([.76,1.20,.38,.05],.76,1.),
        # Counterattack ablations. Preserve more weight on the original
        # defense branch, and on damage prevented when opponents can reply.
        "cover": ([.80,1.15,.36,.48],.76,1.22),
        "exchange": ([.68,.65,.44,.90],.74,1.05),
        "convert": ([.46,1.35,.25,.15],.69,1.18)
    }
    args.out.mkdir(exist_ok=True,parents=True)
    print("wait fraction, enemy damage, own damage, crowns at 19 s")
    print("base",stats(base,x,y))
    for name,(mix,bias,defense) in recipes.items():
        net = merge(base, models, mix, bias, defense)
        path = args.out/(name+".npz")
        np.savez(path,**net)
        print(name,stats(q.load(path),x,y))
    (args.out/"recipes.json").write_text(json.dumps({"seeds":seeds,"held":sorted(held),"recipes":recipes},indent=2))


if __name__=="__main__":
    main()
