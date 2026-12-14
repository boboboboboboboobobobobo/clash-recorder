"""Train Q corrections from paired, simulated alternatives. Exports ordinary brain_q .npz files.

Example: python tools/train_tower_q.py --folder state/rl/tower/labels --out state/rl/tower/models
Only rollout labels use simulator truth. The inference inputs are exactly brain_q.psi.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from train_place2 import MLP
import brain_q as q
import selfplay as sp


def load(files):
    xs, ys = [], []
    for path in files:
        with np.load(path, allow_pickle=False) as data:
            x, y, t = data["x"], data["y"], data["t"]
        if x.shape != (len(t), q.N_PSI) or y.shape != (len(t),10) or not np.all(np.isfinite(x)) or not np.all(np.isfinite(y)):
            raise ValueError(f"Invalid probe {path}")
        if not np.array_equal(x[:,30], np.r_[True, t[1:]!=t[:-1]]):
            raise ValueError(f"Unmatched WAIT {path}")
        # The long probes do not play out sudden death or a regulation cutoff.
        # Discard all groups that could cross either boundary, including overtime.
        eligible = t <= sp.REGULATION_S - 13
        xs.append(x[eligible])
        ys.append(y[eligible])
    return np.concatenate(xs), np.concatenate(ys)


def targets(x, y):
    # Differences within a board remove damage already inevitable when choosing.
    wait = x[:,30] == 1
    base = y[wait][np.cumsum(wait)-1]
    change = y - base
    saved = -.45*change[:,0] - .55*change[:,5]
    damage = .35*change[:,1] + .65*change[:,6]
    bank = .50*change[:,2] + .50*change[:,7]
    return np.stack([saved, damage, bank/10, -change[:,8]], axis=1)


def reflect(x):
    # All action lane fields use "same" and "opposite", so only state pairs swap.
    out = x.copy()
    for i in (3,5,7,9,11,14,17,56,58):
        out[:,i:i+2] = x[:,i:i+2][:,::-1]
    return out


def without_air_tags(x):
    # Simulated coarse flight flags are much more complete than archived readings.
    # Preserve hand capabilities and the enemy types already observed.
    out = x.copy()
    out[:, [7,8,48,56,57,69,70]] = 0
    return out


def fit(train, valid, seed, epochs, validation_weights=(1., .2, .15, .25)):
    x, y = train
    xv, yv = valid
    rng = np.random.default_rng(seed)
    missing = rng.random(len(x)) < .27
    x = x.copy()
    x[missing] = without_air_tags(x[missing])
    x = np.concatenate([x, reflect(x)])
    y = np.tile(y, (2,1))
    mu = x.mean(0,dtype=np.float64).astype(np.float32)
    sd = x.std(0,dtype=np.float64).astype(np.float32)
    constant = sd < 1e-6
    sd = sd.clip(.035)
    x, xv = (x-mu)/sd, (xv-mu)/sd
    x[:,constant] = 0
    rng = np.random.default_rng(seed)
    net = MLP(x.shape[1],[64,32],rng)
    net.W[0][constant] = 0
    # Shared hidden units, independent regression heads. MLP.step is scalar only.
    net.W[-1] = rng.normal(0, .035, (32,4)).astype(np.float32)
    net.b[-1] = np.zeros(4,np.float32)
    params = net.W+net.b
    m, v = [[np.zeros_like(w) for w in params] for _ in range(2)]
    step, best = 0, float("inf")
    def forward(a):
        b = np.maximum(a @ net.W[0]+net.b[0],0)
        c = np.maximum(b @ net.W[1]+net.b[1],0)
        return b,c,c @ net.W[2]+net.b[2]
    for ep in range(epochs):
        order = rng.permutation(len(x))
        lr = .0015*(.35 if ep >= epochs*.6 else 1.)
        for start in range(0,len(x),256):
            idx = order[start:start+256]
            a = x[idx]
            b,c,z = forward(a)
            d = np.clip(z-y[idx],-.9,.9)/len(idx)
            dc = (d @ net.W[2].T)*(c>0)
            db = (dc @ net.W[1].T)*(b>0)
            grads = [a.T@db, b.T@dc, c.T@d, db.sum(0), dc.sum(0), d.sum(0)]
            step += 1
            for j,(p,g) in enumerate(zip(params,grads)):
                if j<3:
                    g += .000035*p
                m[j] = .9*m[j]+.1*g
                v[j] = .999*v[j]+.001*g*g
                p -= lr*(m[j]/(1-.9**step))/(np.sqrt(v[j]/(1-.999**step))+1e-8)
        pred = forward(xv)[2]
        err = pred-yv
        # Validate the difference from WAIT, which is what changes a decision.
        waits = valid[0][:,30] == 1
        err -= err[waits][np.cumsum(waits)-1]
        mse = (err[~waits]**2).mean(0)
        loss = mse @ validation_weights
        if loss < best:
            best = loss
            keep = ([p.copy() for p in params],ep+1,mse)
    params,epoch,mse = keep
    print("seed",seed,"epoch",epoch,"skill vs zero change",1-mse/np.mean(yv[~waits]**2,axis=0))
    return params,mu,sd


def export(models, base, mix, patience):
    # Fold the ensemble and head coefficients into a single correction network.
    params = [p[0] for p in models]
    n = len(params)
    # Each member was fitted with its own input normalization: express every first layer in the first member's.
    mu0, sd0 = models[0][1], models[0][2]
    params = [[(sd0/sd)[:,None]*p[0], p[1], p[2], p[3]+((mu0-mu)/sd)@p[0], p[4], p[5]] for p,mu,sd in models]
    w0 = np.concatenate([p[0] for p in params],axis=1)
    w1 = np.zeros((n*64,n*32),np.float32)
    for i,p in enumerate(params):
        w1[i*64:(i+1)*64,i*32:(i+1)*32] = p[1]
    c = np.asarray(mix,np.float32).reshape((-1,1))/n
    out = dict(mu=models[0][1],sd=models[0][2],W0=w0,W1=w1,
               W2=np.concatenate([p[2]@c for p in params]),
               b0=np.concatenate([p[3] for p in params]),b1=np.concatenate([p[4] for p in params]),
               b2=sum(p[5]@c for p in params),wait_bias=np.float32(patience))
    out.update({"B_"+k:v for k,v in base.items() if k!="wait_bias"})
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--folder",type=Path,default=Path("state/rl/tower/labels"))
    p.add_argument("--out",type=Path,default=Path("state/rl/tower/models"))
    p.add_argument("--epochs",type=int,default=28)
    p.add_argument("--base", type=Path, default=q.ROOT / "data/brain/q_n5.npz",
                   help="Uncorrected Q weights. The previous wait bonus is replaced.")
    p.add_argument("--base-wait", type=float, default=.50, help="Deployed wait bonus for baseline diagnostics")
    args = p.parse_args()
    files = sorted(args.folder.glob("[0-9]*_*.npz"))
    files = [f for f in files if not f.name.endswith(".tmp.npz")]
    seeds = sorted({int(f.stem.split("_")[0]) for f in files})
    if len(seeds)<5:
        p.error("Use at least five complete seeds")
    if {f.stem for f in files} != {f"{s}_{k}" for s in seeds for k in sp.ARCHETYPES}:
        p.error("Each training and validation seed must cover every deck")
    cut = seeds[int(.8*len(seeds))]
    splits = []
    for part in (True,False):
        fs = [f for f in files if (int(f.stem.split("_")[0]) < cut)==part]
        x,y = load(fs)
        print("matches",len(fs),"boards",int(x[:,30].sum()),"rows",len(x))
        splits.append((x,targets(x,y)))
    models = [fit(*splits,i,args.epochs) for i in (15,61)]
    with np.load(args.base,allow_pickle=False) as f:
        base = dict(f)
    base["wait_bias"] = np.float32(args.base_wait)
    if "B_W0" in base:
        raise ValueError("The teacher must be the original single Q model")
    args.out.mkdir(exist_ok=True,parents=True)
    recipes = {
        "shield": ([.70,0.,0.,.12],.51),
        "balanced": ([1.25,.12,.36,.23],.50),
        "pressure": ([1.75,.20,.20,.35],.52),
        "protect": ([2.4,0.,0.,.40],.56),
    }
    for patience in (40,54,57,60,70):
        recipes[f"balanced{patience}"] = (recipes["balanced"][0],patience/100)
    for name,(mix,bias) in recipes.items():
        net = export(models,base,mix,bias)
        path = args.out/(name+".npz")
        np.savez(path,**net)
        pred = q.forward(q.load(path),x)
        ref = q.forward(base,x)
        delta = pred-ref
        delta -= delta[x[:,30]==1][np.cumsum(x[:,30].astype(int))-1]
        print(name,"delta quantiles",np.percentile(delta[x[:,30]==0],[10,50,90,99]))
        for degraded in (False,True):
            x_eval = without_air_tags(x) if degraded else x
            wait = x[:,30] == 1
            idx = np.flatnonzero(wait)
            groups = np.cumsum(wait)-1
            for agent in (base,net):
                score = q.forward(agent,x_eval)+wait*float(agent["wait_bias"])
                maxima = np.maximum.reduceat(score,idx)
                best = np.minimum.reduceat(np.where(score==maxima[groups],np.arange(len(x)),len(x)),idx)
                print("masked" if degraded else "normal","n5" if agent is base else name,
                      "wait",round(wait[best].mean(),3),"13s loss/dealt",np.round(y[best,5:7].mean(0)*1000,2))
    (args.out/"recipes.json").write_text(json.dumps({"train": [seeds[0],cut-1],"valid":[cut,seeds[-1]],"recipes":recipes},indent=2))


if __name__ == "__main__":
    main()
