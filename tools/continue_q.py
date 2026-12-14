"""Continue a single decision network, including Adam state, across offline batches.

From the repo root, python tools/continue_q.py resumes the last interrupted
round or starts the next one using the previous optimizer state. Each round
records 10 seeds, then compares with the installed weights on 36 separate
seeds. Add --install to promote a verified improvement after backing up live
weights. To review an existing round, specify its --seed0 explicitly.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
from multiprocessing import Pool
import tempfile
from datetime import date

import numpy as np
import selfplay as sp
import brain_q as q
import train_tower_q as tower

ROOT = q.ROOT
LIVE = q.WEIGHTS
HISTORY = ROOT / "state/rl/continue"
PARAMS = ("W0","b0","W1","b1","W2","b2")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def as_single(net):
    """Map both sets of standardized inputs onto a common 74-input network.

    With a common normalization, stacking layer one, using a block diagonal
    middle layer and adding the two readouts implements the original function.
    Subsequent gradient steps can train the initially empty connections too.
    """
    dst = {k:v.copy() for k,v in net.items() if not k.startswith("B_")}
    if "B_W0" not in net:
        return dst
    b = {k[2:]:v for k,v in net.items() if k.startswith("B_")}
    n = len(b["mu"])
    w = (dst["sd"][:n]/b["sd"])[:,None]*b["W0"]
    origin = (dst["mu"][:n]-b["mu"])/b["sd"]
    dst["b0"] = np.r_[dst["b0"],b["b0"]+origin@b["W0"]]
    dst["W0"] = np.column_stack((dst["W0"],np.pad(w,((0,q.N_PSI-n),(0,0)))))
    a,c = dst["W1"],b["W1"]
    dst["W1"] = np.zeros(tuple(np.add(a.shape,c.shape)),np.float32)
    dst["W1"][:a.shape[0],:a.shape[1]] = a
    dst["W1"][a.shape[0]:,a.shape[1]:] = c
    dst["b1"] = np.r_[dst["b1"],b["b1"]]
    dst["W2"] = np.vstack((dst["W2"],b["W2"]))
    dst["b2"] += b["b2"]
    return dst


def advantage(x,y,reply):
    """Small policy improvement relative to this checkpoint's existing scores.

    Same board, same deployment noise. Reward saved HP and towers, account for
    resources committed, and protect counterpush damage. On static probes
    without an incoming threat, retain the deployed ranking.
    """
    waits = x[:,30]==1
    start = np.flatnonzero(waits)
    group = np.cumsum(waits)-1
    d = y-y[waits][group]
    # The reply probes run longer and have noisier late outcomes.
    early = .70 if reply else .53
    saved = -early*d[:,0] - (1-early)*d[:,5]
    # A nearly depleted tower can fall to a small amount of damage.
    # Give saving the tower a separate term, independent of HP remaining.
    defended = -.35*d[:,3] - .65*d[:,8]
    scored = .32*d[:,1]+.68*d[:,6]+.30*d[:,9]
    bank = (.65*d[:,2]+.35*d[:,7])*.1
    # Scale by the avoidable loss across alternatives, not by raw tower HP.
    spread = np.maximum.reduceat(saved,start)-np.minimum.reduceat(saved,start)
    pressure = np.minimum(1.,spread[group]/.45)
    # Use longer reactive probes to value a counterpush, without giving
    # free damage credit for an undefended enemy tower in static probes.
    if reply:
        # The opponent can answer for 19 seconds, so value material that
        # survives the first exchange and damage from the ensuing counter.
        payoff = .62*scored + .62*bank + .14*d[:,9]
        return np.clip(.55*saved+payoff,-.58,.58) + .28*defended
    return np.clip(.50*saved+pressure*(.40*scored+.42*bank),-.50,.50) + .26*defended


def batch(files, reply=False):
    x,y = tower.load(files)
    return x,advantage(x,y,reply),y


def step(net, x, target, lr):
    """One Adam step. Inputs have already been standardized."""
    h = np.maximum(0,x@net["W0"]+net["b0"])
    k = np.maximum(0,h@net["W1"]+net["b1"])
    pred = (k@net["W2"]+net["b2"])[:,0]
    err = np.clip(pred-target,-.45,.45)[:,None]/len(target)
    dk = (err@net["W2"].T)*(k>0)
    dh = (dk@net["W1"].T)*(h>0)
    grads = [x.T@dh, dh.sum(0), h.T@dk, dk.sum(0), k.T@err, err.sum(0)]
    t = int(net.get("updates",0))+1
    for key,g in zip(PARAMS,grads):
        if "adam_m_"+key not in net:
            net["adam_m_"+key] = np.zeros_like(net[key])
            net["adam_v_"+key] = np.zeros_like(net[key])
        m,v = net["adam_m_"+key], net["adam_v_"+key]
        m *= .9
        m += .1*g
        v *= .999
        v += .001*g*g
        net[key] -= lr*(m/(1-.9**t))/(np.sqrt(v/(1-.999**t))+1e-7)
    net["updates"] = np.int64(t)


def metrics(scores,x,y,bias):
    w = x[:,30]==1
    start = np.flatnonzero(w)
    group = np.cumsum(w)-1
    z = scores+w*bias
    top = np.maximum.reduceat(z,start)
    pick = np.minimum.reduceat(np.where(z==top[group],np.arange(len(z)),len(z)),start)
    return np.round([y[pick,5].mean()*1000,y[pick,6].mean()*1000,w[pick].mean()],3)


def wait_margins(net, x):
    """How much the best affordable action beats waiting before patience."""
    scores = q.forward(net,x)
    w = x[:,30]==1
    gaps = np.maximum.reduceat(np.where(w,-np.inf,scores),np.flatnonzero(w))-scores[w]
    return gaps[np.isfinite(gaps)]


def calibrate(reference, net, x, y):
    """Match the deployed pace on boards where waiting does not cost HP.

    Calibration uses training probes only. Under pressure, the network can
    learn to react earlier without an offset that cancels that improvement.
    """
    w = x[:,30]==1
    starts = np.flatnonzero(w)
    counts = np.diff(np.r_[starts,len(x)])
    quiet = (y[w,5] == 0) & (counts>1)
    eligible = np.repeat(quiet,counts)
    if not eligible.any():
        return float(net["wait_bias"])
    old = wait_margins(reference,x[eligible])
    new = wait_margins(net,x[eligible])
    rate = np.mean(old>reference["wait_bias"])
    if 0<rate<1:
        net["wait_bias"] = np.float32(np.quantile(new,1-rate))
    return float(net["wait_bias"])


def reactive_round(folder):
    return (folder/"reply-probes").exists()


def fit(folder, source, epochs, deployed=None):
    parent = q.load(source)
    if parent is None:
        raise ValueError("Missing parent checkpoint")
    net = as_single(parent)
    deployed = q.load(deployed) if deployed is not None else parent
    files = sorted((folder/"labels").glob("[0-9]*_*.npz"))
    seeds = sorted({int(f.stem.split("_")[0]) for f in files})
    if len(seeds)<5 or {f.stem for f in files}!={f"{s}_{k}" for s in seeds for k in sp.ARCHETYPES}:
        raise ValueError("Incomplete probe matches")
    if seeds[0] <= int(net.get("last_seed",-1)):
        raise ValueError("These seeds have already been used")
    held = set(seeds[int(.8*len(seeds)):])
    train = batch([f for f in files if int(f.stem.split("_")[0]) not in held], reactive_round(folder))
    xv,delta_v,yv = batch([f for f in files if int(f.stem.split("_")[0]) in held], reactive_round(folder))
    rng = np.random.default_rng(seeds[0])
    # Replay some past boards to avoid forgetting offense. The final fifth
    # of each original seed range is excluded, as are prior validation seeds.
    static = sorted((ROOT/"state/rl/tower/labels").glob("*.npz"))
    static = [f for f in static if int(f.name[:5])<54019]
    reactive = sorted((ROOT/"state/rl/offense/labels").glob("*.npz"))
    rs = sorted({int(f.stem.split("_")[0]) for f in reactive})
    reactive = [f for f in reactive if int(f.stem.split("_")[0]) not in set(rs[4::5])]
    replay = [batch(rng.choice(static,136,replace=False)),batch(rng.choice(reactive,170,replace=False),True)]
    # Retain examples from the preceding round, without touching its held-out seeds.
    previous = int(parent.get("last_seed",-1))
    if previous >= 0:
        old_folder = HISTORY/str(previous-9)/"labels"
        old = [p for p in sorted(old_folder.glob("*.npz")) if int(p.stem.split("_")[0])<previous-1]
        if old:
            replay.append(batch(old,reactive_round(old_folder.parent)))
    x = np.concatenate([train[0],*(r[0] for r in replay)])
    delta = np.concatenate([train[1],*(r[1] for r in replay)])
    print("new examples",len(train[0]),"replay",len(x)-len(train[0]),"validation",len(xv),flush=True)
    keep = q.forward(parent,xv)
    diff = np.max(np.abs(keep-q.forward(net,xv)))
    print("maximum initial score difference",diff)
    if diff>1e-4:
        raise ValueError("Network conversion changed scores")
    print("parent loss/dealt/wait",metrics(keep,xv,yv,net["wait_bias"]))
    print("starting update",int(net.get("updates",0)))
    # Apply the previous score as an anchor after augmentation. Score changes,
    # not arbitrary raw Q values, are learned on this batch.
    flip = rng.random(len(x))<.5
    x[flip] = tower.reflect(x[flip])
    mask = rng.random(len(x))<.2
    x[mask] = tower.without_air_tags(x[mask])
    # The optimizer and weights carry forward. Penalize drift from the
    # last deployed checkpoint, particularly on boards with no incoming risk.
    target = .85*q.forward(deployed,x)+.15*q.forward(parent,x)+delta
    # One shared optimizer. Rare decisions affecting tower survival deserve
    # more than their small fraction of the total number of replay rows.
    teacher = np.concatenate([train[2],*(r[2] for r in replay)])
    w_train = x[:,30]==1
    groups_train = np.cumsum(w_train)-1
    tower_change = teacher[:,8]!=teacher[w_train,8][groups_train]
    priority = np.flatnonzero(tower_change)
    keep = .85*q.forward(deployed,xv)+.15*q.forward(parent,xv)
    z = (x-net["mu"])/net["sd"]
    best = np.inf
    w = xv[:,30]==1
    groups = np.cumsum(w)-1
    for ep in range(epochs):
        order = rng.permutation(np.r_[np.arange(len(x)),priority])
        for i in range(0,len(x),512):
            ix = order[i:i+512]
            step(net,z[ix],target[ix],.000105*(.5 if ep>=epochs//2 else 1.))
        val = q.forward(net,xv)
        error = val-keep-delta_v
        loss = np.mean((error-error[w][groups])[~w]**2)
        print("epoch",ep+1,"validation mse",round(float(loss),6),"HP lost/dealt/wait",metrics(val,xv,yv,net["wait_bias"]),flush=True)
        if loss<best:
            best = loss
            chosen = {k:v.copy() for k,v in net.items()}
    if not np.isfinite(best) or not all(np.isfinite(a).all() for a in chosen.values()):
        raise ValueError("Nonfinite checkpoint")
    calibration = np.concatenate([train[0],replay[1][0]])
    outcomes = np.concatenate([train[2],replay[1][2]])
    print("calibrated patience",calibrate(deployed,chosen,calibration,outcomes))
    print("calibrated HP lost/dealt/wait",metrics(q.forward(chosen,xv),xv,yv,chosen["wait_bias"]))
    chosen.update(last_seed=np.int64(seeds[-1]),rounds=np.int64(int(net.get("rounds",0))+1))
    pending = folder/"pending.npz"
    np.savez(folder/"writing.npz",**chosen)
    os.replace(folder/"writing.npz",pending)
    print("saved update",int(chosen["updates"]),"round",int(chosen["rounds"]),flush=True)
    return pending


def checkpoint_copy(src,dst):
    """Write the complete checkpoint atomically on the destination filesystem."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dst.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(src.read_bytes())
    try:
        if digest(src)!=digest(tmp):
            raise IOError("Checkpoint copy failed")
        os.replace(tmp,dst)
    finally:
        tmp.unlink(missing_ok=True)


def evaluate_game(job):
    side,arch,seed,path = job
    errors = []
    original = sp.engine_call
    def traced(name,st,memory):
        try:
            return original(name,st,memory)
        except Exception as exc:
            errors.append(str(exc))
            raise
    sp.engine_call = traced
    try:
        r = sp.play_match(("ai@"+path,arch,seed,True,"today"))
    finally:
        sp.engine_call = original
    if errors:
        raise RuntimeError(errors[0])
    return dict(r,side=side)


def paired(folder, source, pending, seed0, workers):
    paths = [source,pending]
    key = dict(hashes=[digest(f) for f in paths],seed0=seed0,count=36,decks=sorted(sp.ARCHETYPES))
    manifest = folder/"comparison.json"
    if manifest.exists():
        if json.loads(manifest.read_text())!=key:
            raise ValueError("Comparison inputs have changed")
    else:
        manifest.write_text(json.dumps(key,indent=2))
    sp.AI_BIAS_FIXED = float("nan")
    games = folder/"games"
    games.mkdir(exist_ok=True)
    jobs = [(i,a,s,p.as_posix()) for s in range(seed0,seed0+36) for a in key["decks"] for i,p in enumerate(paths)]
    def dest(i,a,s):
        return games/f"{s}_{a}_{i}.json"
    todo = [j for j in jobs if not dest(*j[:3]).exists()]
    print("games remaining",len(todo),flush=True)
    if todo:
        with Pool(workers) as pool:
            for j,r in enumerate(pool.imap_unordered(evaluate_game,todo),1):
                path = dest(r["side"], r["arch"], r["seed"])
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(r))
                os.replace(tmp,path)
                if j%100==0:
                    print("completed",j,"of",len(todo),flush=True)
    if key["hashes"]!=[digest(f) for f in paths]:
        raise ValueError("Checkpoint changed during evaluation")
    records = [[],[]]
    for i,a,s,p in jobs:
        r = json.loads(dest(i,a,s).read_text())
        if (r["side"],r["arch"],r["seed"],r["engine"],r["honest"])!=(i,a,s,"ai@"+p,True):
            raise ValueError("Unmatched game")
        records[i].append(r)
    result = []
    for rows in records:
        metrics = dict(games=len(rows), wins=sum(x["result"]==1 for x in rows),
                       draws=sum(x["result"]==0 for x in rows),
                       lost_tower=sum(x["crowns"][1]>0 for x in rows),
                       three_crowns=sum(x["crowns"][0]==3 for x in rows),
                       crowns=sum(x["crowns"][0] for x in rows),
                       stalls=sum(x["plays"]==0 for x in rows))
        for k in ("our_tower_lost","their_tower_lost","broke","mean_elixir","leaked"):
            metrics[k]=round(float(np.mean([x[k] for x in rows])),4)
        result.append(metrics)
        print(metrics,flush=True)
    (folder/"score.json").write_text(json.dumps(result,indent=2))
    return result


def improved(before,after):
    # One extra win in 600 pairs is noise (about one equal candidate in four passes): ask for 16, roughly 1.6 standard errors.
    return (after["games"]==before["games"]>=600 and after["wins"]>=before["wins"]+16
            and after["our_tower_lost"]<before["our_tower_lost"]
            and after["lost_tower"]<=before["lost_tower"] and not after["stalls"]
            and after["their_tower_lost"] >= .97*before["their_tower_lost"])


def main():
    import tower_probes, offense_probes
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed0",type=int,help="First of 10 new training seeds. Test seeds start at seed0+10.")
    parser.add_argument("--workers",type=int,default=10)
    parser.add_argument("--install",action="store_true",help="Promote a verified step if wins and defense improved")
    args = parser.parse_args()
    os.environ.pop("AI_BIAS_FIXED",None)
    os.environ["PYTHONHASHSEED"]="0"
    os.environ["OPENBLAS_NUM_THREADS"]="1"
    os.environ["OMP_NUM_THREADS"]="1"
    if not LIVE.exists():
        parser.error("No installed checkpoint")
    prior = sorted(int(p.name) for p in HISTORY.glob("[0-9]*") if p.name.isdigit())
    seed = args.seed0
    if seed is None:
        seed = max(prior,default=64900)
        if not prior or (HISTORY/str(seed)/"score.json").exists():
            seed += 100
    folder=HISTORY/str(seed)
    folder.mkdir(parents=True,exist_ok=True)
    source = folder/"parent.npz"
    if not source.exists():
        if any(abs(seed-i)<46 for i in prior if i!=seed):
            parser.error("Overlapping seed range")
        checkpoint_copy(LIVE,source)
    pending=folder/"pending.npz"
    if pending.exists() and digest(LIVE)==digest(pending):
        print("This round has already been installed")
        return
    if digest(source)!=digest(LIVE):
        parser.error("The installed model changed since this batch began")
    # A failed promotion does not reset optimizer history: continue the
    # training trajectory while still comparing to the deployed weights.
    previous = max((i for i in prior if i<seed),default=None)
    start = source
    if previous is not None:
        prev = HISTORY/str(previous)
        start = prev/"pending.npz"
        if not (prev/"score.json").exists() or not start.exists():
            parser.error("Resume the incomplete previous batch before starting another")
        if digest(source) not in (digest(prev/"parent.npz"),digest(start)):
            parser.error("Installed checkpoint changed outside this training history")
        recorded = json.loads((prev/"comparison.json").read_text())
        if recorded["hashes"][1] != digest(start):
            parser.error("Continuation weights changed since evaluation")
    record = folder/"start.sha256"
    if record.exists() and record.read_text()!=digest(start):
        parser.error("Training parent changed during this round")
    record.write_text(digest(start))
    labels=folder/"labels"
    labels.mkdir(exist_ok=True)
    # Alternate immediate defense and opponent-response batches along one
    # training trajectory. Record the probe type for interrupted runs/replay.
    if not any(labels.glob("*.npz")) and int(q.load(start).get("rounds",0))%2:
        (folder/"reply-probes").touch()
    reply = reactive_round(folder)
    jobs=[(a,s,labels,start) for s in range(seed,seed+10) for a in sp.ARCHETYPES
          if not (labels/f"{s}_{a}.npz").exists()]
    if jobs:
        collector = offense_probes.collect if reply else tower_probes.collect
        if reply:
            jobs=[(*job, True) for job in jobs]
        with Pool(args.workers) as pool:
            for i,_ in enumerate(pool.imap_unordered(collector,jobs),1):
                if i%17==0:
                    print("collected",i,"of",len(jobs),flush=True)
    if not pending.exists():
        fit(folder,start,10,source)
    before,after=paired(folder,source,pending,seed+10,args.workers)
    if args.install and improved(before,after):
        if digest(LIVE)!=digest(source):
            raise RuntimeError("Live model changed. Nothing installed.")
        backup=ROOT/"state/backups"/date.today().strftime("%Y%m%d")/f"before_{seed}"/"q.npz"
        if not backup.exists():
            checkpoint_copy(source,backup)
        if digest(backup)!=digest(source):
            raise RuntimeError("Backup mismatch")
        checkpoint_copy(pending,LIVE)
        print("Installed",digest(LIVE))
    else:
        print("Installed weights unchanged. Paired improvement:",improved(before,after))


if __name__=="__main__":
    main()
