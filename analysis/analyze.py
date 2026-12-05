"""Rebuild descriptive tables and the PDF from the copied campaign results (Python 3.11)."""
import csv
import hashlib
import json
import os
import subprocess
from bisect import bisect_right
from collections import Counter
from itertools import combinations
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
def records(path):
    with path.open() as f:
        return list(csv.DictReader(f))

def save(name, columns, rows):
    with (Path("tables") / (name + ".csv")).open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(columns.split())
        writer.writerows(rows)

for file in records(Path("manifest.csv")):
    assert hashlib.sha256(Path(file["archived_path"]).read_bytes()).hexdigest() == file["sha256"]

studies = {"seed": ["thehuzz", "ucb", "epsilon-greedy", "exp3", "dqn"],
           "joint": ["ucb", "epsilon-greedy", "exp3", "dqn"]}
total = 398450
pct = lambda count: count * 100 / total
inventory, checkpoints, endpoints, contrasts, curves, ops, timed = [], [], [], [], [], [], []
late, behavior = [], []
for study, modes in studies.items():
    series = {}
    for mode in modes:
        for seed in range(42,47):
            directory = Path("raw") / study / mode / f"seed-{seed}"
            meta = json.loads((directory / "run.json").read_text())
            assert meta["seed"] == seed
            if study == "seed":
                with (directory / "cov_log.jsonl").open() as f:
                    log = [json.loads(line) for line in f]
                rows = [(i,r["time"],sum(r["tot"].values()),r["tot"]["branch"]) for i,r in enumerate(log,1)]
                corpus = json.loads((directory / "seeds.json").read_text())
                assert meta["total_points"] == total
            else:
                log = records(directory / "trace.csv")
                rows = [(int(r["tests_including_seeds"]),float(r["elapsed_seconds"]),int(r["total_global_cov"]),int(r["branch_covered"])) for r in log]
                counts = Counter(r["operator"] for r in log if int(r["tests_including_seeds"]) <= 406)
                for op in meta["operator_order"]:
                    ops.append((mode,seed,op,counts[op],counts[op]/402))
                behavior.append((mode,seed,max(counts.values())/402,
                                 float(log[401]["epsilon"]) if mode=="dqn" else "",
                                 float(log[-1]["epsilon"]) if mode=="dqn" else ""))
                corpus = meta["corpus"]
                assert sum(meta["universe"].values()) == total
            ref = Path("raw/corpora") / f"seed-{seed}"
            assert corpus == json.loads((ref/"seeds.json").read_text())
            assert all(hashlib.sha256((ref/e["name"]).read_bytes()).hexdigest()==e["sha256"] for e in corpus)
            assert all(a[0]+1==b[0] and all(a[i]<=b[i] for i in (1,2,3)) for a,b in zip(rows,rows[1:]))
            series[mode,seed] = rows
            n,t,v,b = rows[-1]
            inventory.append((study,mode,seed,n,t,pct(v),b,t>=11.9*3600))
    horizon = min(r[-1][0] for r in series.values())
    first = max(r[0][0] for r in series.values())
    time_limit = min(r[-1][1] for r in series.values())
    ticks = sorted(set([100,250,horizon]+([500,1000,2000] if study=="seed" else [])))
    final = {}
    for mode in modes:
        runs = [series[mode,s] for s in range(42,47)]
        for n in range(first,horizon+1):
            points = [run[n-first] for run in runs]
            curves.append((study,mode,n,median(pct(p[2]) for p in points),median(p[3] for p in points)))
            if n in ticks:
                for seed,p in zip(range(42,47),points):
                    checkpoints.append((study,mode,seed,n,pct(p[2]),p[3]))
        tests = [run[horizon-first] for run in runs]
        final[mode] = [pct(p[2]) for p in tests]
        auc = [sum(pct(p[2]) for p in run[:horizon-first+1])/(horizon-first+1) for run in runs]
        endpoints.append((study,mode,horizon,median(final[mode]),min(final[mode]),max(final[mode]),
                          median(p[3] for p in tests),median(auc)))
        for seconds in ([3600,21600,36000,time_limit] if study=="seed" else [3600,5400,time_limit]):
            points = [run[bisect_right([r[1] for r in run],seconds)-1] for run in runs]
            assert all(r[1]<=seconds for r in points)
            timed.append((study,mode,seconds,median(pct(p[2]) for p in points),median(p[0] for p in points)))
    if study == "joint":
        paired_late = [s for s in range(42,47) if all(series[m,s][-1][0]>=2500 for m in modes)]
        for mode in modes:
            for seed in paired_late:
                row = series[mode,seed][2500-first]
                assert row[0]==2500
                late.append((mode,seed,row[0],pct(row[2]),row[3]))
    for a,b in combinations(modes,2):
        diffs=[x-y for x,y in zip(final[a],final[b])]
        contrasts.append((study,horizon,a,b,median(diffs),sum(x>0 for x in diffs),sum(x==0 for x in diffs),sum(x<0 for x in diffs),*diffs))
save('runs','study policy seed last_program elapsed_s final_pct branch_points reached_11p9_hours',inventory)
save('per_seed','study policy seed programs coverage_pct branch_points',checkpoints)
save('matched_endpoints','study policy programs median_pct min_pct max_pct median_branch median_mean_coverage_pct',endpoints)
save('paired','study programs policy_a policy_b median_paired_pp wins ties losses delta42 delta43 delta44 delta45 delta46',contrasts)
save('curves','study policy programs median_pct median_branch',curves)
save('matched_time','study policy seconds median_pct median_programs',timed)
save('operator_pulls','policy seed operator pulls_through_program406 fraction',ops)
save('joint_late','policy seed programs coverage_pct branch_points',late)
save('joint_behavior','policy seed top_operator_share_at406 dqn_epsilon_at406 dqn_epsilon_last',behavior)
subprocess.run(['gnuplot','analysis/plot.gp'],check=True)
