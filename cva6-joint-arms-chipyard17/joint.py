"""Schedule fixed, operator-labelled CVA6 seed variants as joint arms."""
import argparse
import csv
import hashlib
import json
import random
import signal
import sys
import time
from collections import deque
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

ROOT = Path(__file__).resolve().parent
MATCHED = ROOT.parent / "cva6-matched-chipyard17"
sys.dont_write_bytecode = True
sys.path.insert(0, str(MATCHED))
sys.path.insert(0, str(ROOT.parent / "stateful-mabfuzz-chipyard17"))
import matched
from seed_corpus import load
from run_legacy import UpstreamBandit
from riscv_isa import inst_list_all_w_ext, nop_inst_bin_32

OPERATORS = ("bitflip_1", "bitflip_2", "bitflip_4", "arith_8", "arith_16", "random_8",
             "byte_flip", "byte_flip_16", "random_8_any", "delete", "clone", "opcode_mut")
POLICIES = ("ucb", "epsilon-greedy", "exp3", "dqn")


def arm_table(seeds):
    return [(i, op) for i in range(len(seeds)) for op in OPERATORS]


def write_child(parent, operator, variant_seed, dest):
    """Apply one legacy operator throughout the original delimited instruction region."""
    from fuzz import prog_mut
    mutation = getattr(prog_mut, operator)
    saved = random.getstate()
    history = []
    phase = 0
    try:
        random.seed(variant_seed)
        lines = parent.read_text().splitlines(keepends=True)
        for line_index, line in enumerate(lines):
            fields = line.split()
            if fields[1:] == ["00000013"] * 4:
                if phase == 2:
                    break
                phase = 1
                continue
            if phase == 0:
                continue
            phase = 2
            for i in range(1, len(fields)):
                bits = prog_mut.inst_hex_to_bin(fields[i])
                history.append(bits)
                if random.randint(0, 100) == 100 or bits == nop_inst_bin_32:
                    continue
                spec = next((data + [key[0]] for key, data in inst_list_all_w_ext.items()
                             if prog_mut.cmp_inst_fields(bits, data)), None)
                if spec is None:
                    if operator not in OPERATORS[8:]:
                        continue
                    spec = ["none", "z", "xxxxxxx", "xxx", "xxxxxxx", "none", "1", 9999, "none"]
                extra = ()
                if operator == "delete":
                    extra = (nop_inst_bin_32,)
                elif operator == "clone":
                    extra = (random.choice(history),)
                result = mutation(bits[::-1], spec, *extra)
                fields[i] = prog_mut.inst_bin_to_hex(result[::-1])
            lines[line_index] = " ".join(fields) + "\n"
        dest.write_text("".join(lines))
    finally:
        random.setstate(saved)


def coverage_count(bitmap):
    return sum(mask.bit_count() for mask in bitmap.values())


def merge(bitmap, observed):
    previous = coverage_count(bitmap)
    for metric, mask in observed.items():
        bitmap[metric] |= mask
    return coverage_count(bitmap) - previous


def schedule(name, pairs, variants, budget, seed, baseline, parents, total, measure, output,
             *, stop_requested=lambda: False):
    continuous = variants is None
    limit = np.inf if continuous else variants
    arms = len(pairs)
    if name == "dqn":
        import torch
        from agent import StatefulDQNAgent
        torch.set_num_threads(1)
        policy = StatefulDQNAgent(arms, seed=seed)
    else:
        policy = UpstreamBandit(name, arms, total, seed)
    local = [baseline.copy() for parent in parents]
    global_cov = baseline.copy()
    for parent, points in enumerate(parents):
        merge(local[parent], points)
        merge(global_cov, points)
    pulls = np.zeros(arms, dtype=int)
    streak = np.zeros(arms, dtype=int)
    ewma = np.zeros(arms)
    recent = deque(maxlen=20)

    def state(t):
        count = coverage_count(global_cov)
        shares = [coverage_count(local[s]) / max(count, 1) for s, _ in pairs]
        features = np.column_stack((pulls / (t + 1), np.minimum(streak / 10, 1),
                                    np.tanh(ewma / 5), shares, np.tanh((limit - pulls) / 50)))
        return np.asarray([*features.ravel(), np.tanh(sum(recent) / 20),
                           min(t / budget, 1.0), np.tanh(count / 1000)], dtype=np.float32)

    start = time.monotonic()
    with output.open("x", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("child_test", "tests_including_seeds", "elapsed_seconds", "policy", "joint_arm",
                         "seed_index", "operator", "variant", "local_new_cov", "global_new_cov",
                         "reward", "total_global_cov", "branch_covered", "epsilon"))
        obs = state(0)
        steps = count() if continuous else range(min(budget, variants * arms))
        for t in steps:
            if stop_requested():
                break
            arm = int(policy.select_arm(obs, pulls < limit, t, budget))
            parent, operator = pairs[arm]
            variant = int(pulls[arm])
            child = measure(arm, variant)
            local_new = merge(local[parent], child)
            global_new = merge(global_cov, child)
            reward = 0.25 * local_new + 0.75 * global_new
            recent.append(global_new)
            pulls[arm] += 1
            streak[arm] = 0 if local_new else streak[arm] + 1
            ewma[arm] = 0.7 * ewma[arm] + 0.3 * reward
            available = pulls < limit
            following = state(t + 1)
            policy.update(state=obs, arm=arm, reward=reward, next_state=following,
                          available=available, done=(not continuous and t + 1 == budget) or not available.any() or stop_requested())
            if name != "dqn" and streak[arm] == 3:
                policy.reset(arm)
                streak[arm] = 0
                following = state(t + 1)
            obs = following
            writer.writerow((t + 1, len(parents) + t + 1, round(time.monotonic() - start, 3),
                             name, arm, parent, operator, variant, local_new, global_new, reward,
                             coverage_count(global_cov), global_cov["branch"].bit_count(), policy.epsilon))
            stream.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", choices=POLICIES, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--variants", type=int, default=32, help="fixed variants per joint arm")
    parser.add_argument("--tests", type=int, help="bounded test budget or continuous DQN schedule length")
    parser.add_argument("--continuous", action="store_true", help="run until SIGINT or SIGTERM")
    parser.add_argument("--sim-timeout", type=int, default=300)
    parser.add_argument("--output", type=Path, required=True, help="new run directory")
    args = parser.parse_args()
    if args.tests is None:
        args.tests = 100_000 if args.continuous else 300
    stopping = False
    if args.continuous:
        def request_stop(signum, frame):
            nonlocal stopping
            stopping = True
        signal.signal(signal.SIGINT, request_stop)
        signal.signal(signal.SIGTERM, request_stop)
    if min(args.variants, args.tests, args.sim_timeout) < 1 or not 0 < args.seed < 2**31:
        parser.error("Expected positive budgets, timeout and a positive 31-bit seed")
    args.workers = 1
    seeds = load(MATCHED / "corpora" / f"seed-{args.seed}")
    pairs = arm_table(seeds)
    if not args.continuous and args.tests > args.variants * len(pairs):
        parser.error("Test budget exceeds the fixed suite size")
    output = args.output.resolve()
    output.mkdir()
    with TemporaryDirectory(dir=output) as tmp:
        work = Path(tmp)
        with matched.legacy_config(work, args) as (base, cfg, pt, _):
            sim = matched.setup_run(base, cfg, pt, work, output, seeds)
            def bitmap(raw):
                return {key: int(bits or "0", 2) for key, bits in raw.items()}
            seed_results = sim([str(work / "input" / s.name) for s in seeds], list(range(len(seeds))))
            initial = pt["initial_coverage"]
            parents = [bitmap(seed_results[i]) for i in range(len(seeds))]
            metadata = dict(policy=args.policy, seed=args.seed, variants=None if args.continuous else args.variants,
                            continuous=args.continuous, schedule_tests=args.tests,
                            child_budget=None if args.continuous else args.tests, operator_order=OPERATORS,
                            corpus=json.loads((seeds[0].parent / "seeds.json").read_text()),
                            universe={k: len(v) for k,v in initial.items()})
            (output / "run.json").write_text(json.dumps(metadata, indent=2) + "\n")
            def measure(arm, variant):
                parent, operator = pairs[arm]
                key = f"{args.seed}/{arm}/{variant}".encode()
                variant_seed = int.from_bytes(hashlib.sha256(key).digest(), "big")
                idx = len(seeds) + variant * len(pairs) + arm
                path = work / "child.hex"
                write_child(seeds[parent], operator, variant_seed, path)
                return bitmap(sim([str(path)], [idx])[idx])
            schedule(args.policy, pairs, None if args.continuous else args.variants, args.tests, args.seed, bitmap(initial),
                     parents, sum(map(len, initial.values())), measure, output / "trace.csv",
                     stop_requested=lambda: stopping)


if __name__ == "__main__":
    main()
