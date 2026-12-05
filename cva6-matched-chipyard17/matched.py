"""Coverage-only TheHuzz, MABFuzz and stateful DQN on Chipyard 1.7.1."""
import argparse
import csv
import json
import os
import random
import re
import runpy
import shutil
import signal
import sys
from collections import deque
from contextlib import contextmanager
from pathlib import Path
from string import Template
from tempfile import TemporaryDirectory

from seed_corpus import load, seal

ROOT = Path(__file__).resolve().parent
MAB_POLICIES = {"ucb": "UCB", "epsilon-greedy": "EpsilonGreedy", "exp3": "EXP3"}
LEGACY = ROOT / "legacy"
PROJECTS = ROOT.parent
TEMPLATE = Path(os.environ.get("VCS_TEMPLATE", PROJECTS / "build/vcs-template")).expanduser().resolve()
sys.dont_write_bytecode = True
sys.path[:0] = [str(path) for path in (
    ROOT / "deps", LEGACY, LEGACY / "thehuzz", LEGACY / "utils", LEGACY / "benchmarks",
    PROJECTS / "stateful-mabfuzz",
)]
os.environ["THEHUZZ_ROOT"] = str(LEGACY)


def generate(base, cfg, paths, optimizer_args, count):
    _, first, opcodes = optimizer_args
    base.gen_progs(
        cfg.no_threads, paths["gen_progs_dir"], count, cfg.num_inst_in_prog,
        opcodes, paths["sw_run_dir"], base.inst_list_all_w_ext, cfg.num_nops_at_start,
        cfg.num_nops_at_end, first, paths["trash_run_dir"], cfg.debug_print,
    )
    files = base.TU.get_files_in_dir(paths["gen_progs_dir"], paths["hex_file_re"])
    if len(files) != count:
        raise RuntimeError(f"TheHuzz compiler produced {len(files)} of {count} requested programs")
    return [Path(path) for path in files]


@contextmanager
def legacy_config(work, args):
    os.environ["TMP_THEHUZZ_ROOT"] = str(work)
    os.environ["MATCHED_SIM_SEED"] = str(args.seed)
    os.environ["MATCHED_SIM_TIMEOUT"] = str(getattr(args, "sim_timeout", 300))
    random.seed(args.seed)
    import fuzz as base

    argv = sys.argv
    try:
        sys.argv = [argv[0], "-co", "cva6", "-j", str(args.workers), "-db", "0",
                    "-sfe", "0", "-sft", "0", "-sfc", "0"]
        cfg = base.getCONFIG(base.config, configType="file")
    finally:
        sys.argv = argv
    base.CONFIG = cfg
    paths = cfg.pt
    paths.update(
        gen_progs_dir=str(work / "gen"), trash_run_dir=str(work / "trash"),
        all_progs_dir=str(work / "programs"), sim_store_dir=str(work / "sim-out"),
    )
    for name in ("gen_progs_dir", "trash_run_dir", "all_progs_dir", "sim_store_dir"):
        Path(paths[name]).mkdir()
    optimizer_args = base.get_thehuzz_parameters("cva6", paths["opt_sol_file"])
    yield base, cfg, paths, optimizer_args


def run_original(base, cfg, pt, optimizer_args, clock, args, size):
    optimizer, first, opcodes = optimizer_args
    max_seconds = float("inf") if args.continuous else args.seconds
    max_tests = float("inf") if args.continuous else args.tests
    target_coverage = float("inf") if args.continuous else 100
    base.run_thehuzz(
        clock, pt, cfg.CORE.pt, "cva6", cfg.core_instance_list, max_seconds,
        max_tests, target_coverage, size, optimizer, first, opcodes, cfg.num_inst_in_prog,
        base.inst_list_all_w_ext, cfg.num_nops_at_start, cfg.num_nops_at_end,
        False, cfg.no_threads, cfg.CORE.tot_sim_time, True, cfg.cov_types,
        cfg.vdb_cov_files, False, False, False, cfg.num_times_to_mut,
        base.nop_inst_bin_32, cfg.feedback_cov_types, False,
    )


def simulator(base, cfg, pt):
    def run(programs, ids):
        return base.sim_testcases(
            programs, ids, cfg.CORE.pt, pt, False, False, False, cfg.no_threads,
            "cva6", cfg.CORE.tot_sim_time, True, cfg.cov_types, cfg.vdb_cov_files,
            cfg.core_instance_list,
        )
    return run


def setup_run(base, cfg, pt, work, result, seeds):
    os.environ["MATCHED_RESULT_DIR"] = str(result)
    for i in range(cfg.no_threads):
        shutil.copytree(TEMPLATE, work / "sim/sim_chipyard" / f"vcs_{i}")
    for name in ("cov_log_file", "inputs_log_file", "merged_cov_file", "fuzz_log_file"):
        pt[name] = str(result / Path(pt[name]).name)
    pt["input_seeds_dir"] = str(work / "input")
    (work / "input").mkdir()
    for seed in seeds:
        shutil.copyfile(seed, work / "input" / seed.name)
    nop = work / "nop.hex"
    nop.write_text("".join(f"@{i:08X}" + " 00000013" * 4 + "\n" for i in range(256)))
    sim = simulator(base, cfg, pt)
    pt["initial_coverage"] = sim([str(nop)], [0])[0]
    pt["initial_coverage_counts"] = {k: v.count("1") for k, v in pt["initial_coverage"].items()}
    return sim


def run_bandit(base, cfg, pt, optimizer_args, clock, args, seeds, sim, result):
    import numpy as np

    k = len(seeds)
    optimizer = optimizer_args[0]
    baseline = dict(pt["initial_coverage"])
    global_cov = dict(baseline)
    local = [None] * k
    total_points = sum(map(len, baseline.values()))
    pulls = np.zeros(k)
    streak = np.zeros(k, dtype=int)
    ewma = np.zeros(k)
    recent = deque(maxlen=20)
    use_dqn = args.mode == "stateful"
    max_tests = float("inf") if args.continuous else args.tests

    def keep_running(completed):
        return not clock.stop_requested and (
            args.continuous or (completed < max_tests and clock.get_time(False) < args.seconds)
        )

    if use_dqn:
        import torch
        from agent import StatefulDQNAgent

        torch.set_num_threads(1)
        policy = StatefulDQNAgent(k, gamma=args.gamma, seed=args.seed)
    else:
        upstream = runpy.run_path(str(PROJECTS / "hwfuzzing-mab/mabfuzz/MABAlgos.py"))
        if args.mab_policy != "ucb":
            np.random.seed(args.seed)
        policy = upstream["create_mab_object"](MAB_POLICIES[args.mab_policy], [k, 3])

    def queue(index):
        from tempfile import mkdtemp
        path = mkdtemp(prefix=f"arm-{index}-", dir=pt["all_progs_dir"])
        return base.TU.DATABASE(path, Template("inst_file_$fno.hex"))

    def mutate(db, tests):
        base.run_muts(db.allocate_testcases_to_mut(tests), optimizer,
                      base.nop_inst_bin_32, base.inst_list_all_w_ext)

    def candidate(index, source):
        db = queue(index)
        db.add_testcases([str(source)])
        return db

    def replenish(index):
        source, = generate(base, cfg, pt, optimizer_args, 1)
        return candidate(index, source)

    def seed_arm(index):
        queues[index] = replenish(index)
        root, = queues[index].new_testcases
        root["mut_times"] = k - 1
        mutate(queues[index], [root])

    def count_covered(coverage):
        return sum(bits.count("1") for bits in coverage.values())

    # Use coverage counts directly so DQN does not have to materialize sets of
    # hundreds of thousands of bit positions at every decision.
    def observation(done_tests):
        pieces = []
        global_count = count_covered(global_cov)
        for i in range(k):
            size = queues[i].num_new_testcases() if queues[i] is not None else 0
            pieces.extend((pulls[i] / (pulls.sum() + 1), min(streak[i] / 10, 1),
                           np.tanh(ewma[i] / 5), count_covered(local[i] or {}) / max(global_count, 1),
                           np.tanh(size / 50)))
        pieces.extend((np.tanh(sum(recent) / 20), min(done_tests / args.tests, 1),
                       np.tanh(global_count / 1000)))
        return np.asarray(pieces, dtype=np.float32)

    queues = [candidate(i, Path(pt["input_seeds_dir"]) / seed.name)
              for i, seed in enumerate(seeds)]
    merge = base.parse_cov.merge_cov_dicts
    with open(pt["cov_log_file"], "x") as covlog, (result / "policy.csv").open("x", newline="") as policies:
        writer = csv.writer(policies)
        writer.writerow(("tests_completed", "arm", "local_new_cov", "global_new_cov",
                         "reward", "reset_reason", "elapsed_seconds"))
        initial = [db.get_testcases_to_sim(1)[0] for db in queues]
        data = sim([test["hex_file"] for test in initial], list(range(k)))
        _, increments = merge(clock.get_time(False), data, global_cov)
        for increment in increments.values():
            covlog.write(json.dumps(increment) + "\n")
        covlog.flush()
        for i, test in enumerate(initial):
            local[i], _ = merge(clock.get_time(False), {i: data[i]}, dict(baseline))
            test["mut_times"] = k - 1
            mutate(queues[i], [test])
        completed = k

        while keep_running(completed):
            for index, db in enumerate(queues):
                if db is None:
                    seed_arm(index)

            state = observation(completed) if use_dqn else None
            available = np.ones(k, dtype=bool)
            arm = int(policy.select_arm(state, available, completed, args.tests)
                      if use_dqn else policy.select_arm())
            db = queues[arm]
            size = min(k, db.num_new_testcases(), max_tests - completed)
            tests = db.get_testcases_to_sim(size)
            ids = list(range(completed, completed + size))
            data = sim([test["hex_file"] for test in tests], ids)
            now = clock.get_time(False)
            _, global_increments = merge(now, data, global_cov)
            for increment in global_increments.values():
                covlog.write(json.dumps(increment) + "\n")
            covlog.flush()
            local_data = {test["id"]: data[i] for test, i in zip(tests, ids)}
            local[arm], local_increments = merge(
                now, local_data, local[arm] if local[arm] is not None else dict(baseline),
            )
            local_new = sum(sum(row["incr"].values()) for row in local_increments.values())
            global_new = sum(sum(row["incr"].values()) for row in global_increments.values())
            reward = 0.25 * local_new + 0.75 * global_new
            parents, _, _ = base.feedback_based_selection(
                db.num_new_testcases(), tests, local_increments,
                cfg.num_times_to_mut, cfg.feedback_cov_types,
            )
            mutate(db, parents)
            completed += size
            recent.append(global_new)
            pulls[arm] += 1
            streak[arm] = 0 if local_new else streak[arm] + 1
            ewma[arm] = 0.7 * ewma[arm] + 0.3 * reward
            if use_dqn:
                reset = [] if db.num_new_testcases() else [[arm, "RC2"]]
            else:
                policy.update_arm(arm, global_new, local[arm], local_new, total_points)
                reset = policy.check_reset(arm, db.num_new_testcases() > 0)
            if reset:
                queues[arm], local[arm] = None, None
                streak[arm], ewma[arm] = 0, 0.0
            if use_dqn:
                done = not keep_running(completed)
                if reset and not done:
                    seed_arm(arm)
                policy.update(state=state, arm=arm, reward=reward,
                              next_state=observation(completed), available=available, done=done)
            writer.writerow((completed, arm, local_new, global_new, reward,
                             "+".join(item[1] for item in reset), now))
            policies.flush()
            print(f"{completed} tests, {count_covered(global_cov)}/{total_points} coverage points", flush=True)
    Path(pt["merged_cov_file"]).write_text(json.dumps(global_cov))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare", help="Generate one ordered TheHuzz seed corpus")
    run = commands.add_parser("run", help="Run one coverage-only campaign")
    for command in (prepare, run):
        command.add_argument("--seed", type=int, required=True)
        command.add_argument("--workers", type=int, default=1)
    prepare.add_argument("--count", type=int, default=4)
    run.add_argument("--mode", choices=("thehuzz", "mabfuzz", "stateful"), required=True)
    run.add_argument("--mab-policy", choices=MAB_POLICIES, help="MABFuzz selection policy (default: ucb)")
    run.add_argument("--seconds", type=int, default=21600)
    run.add_argument("--tests", type=int, default=100000)
    run.add_argument("--continuous", action="store_true", help="Finish the current batch on Ctrl+C")
    run.add_argument("--sim-timeout", type=int, default=300)
    run.add_argument("--gamma", type=float, default=0.0)
    run.add_argument("--id", default="main")
    args = parser.parse_args()
    if args.command == "run":
        label = args.mode
        if args.mode == "mabfuzz":
            args.mab_policy = args.mab_policy or "ucb"
            if args.mab_policy != "ucb":
                label = f"mabfuzz-{args.mab_policy}"
        elif args.mab_policy is not None:
            parser.error("--mab-policy requires --mode mabfuzz")

    if not 0 < args.seed < 2**31 or args.workers < 1:
        parser.error("Expected a positive 31-bit seed and a positive worker count")
    corpora = ROOT / "corpora"
    corpora.mkdir(exist_ok=True)
    corpus = corpora / f"seed-{args.seed}"
    if args.command == "prepare" and args.count < 2:
        parser.error("Use at least two starting programs")
    if args.command == "run" and (
        min(args.seconds, args.tests, args.sim_timeout) < 1
        or not 0 <= args.gamma <= 1
        or not re.fullmatch(r"[A-Za-z0-9_-]+", args.id)
    ):
        parser.error("Invalid run budget, gamma, or run ID")
    scratch = ROOT / "work"
    scratch.mkdir(exist_ok=True)
    if args.command == "prepare" and corpus.exists():
        if len(load(corpus)) != args.count:
            parser.error("This seed already has a corpus with a different program count")
        print(f"Verified existing corpus: {corpus}")
        return

    clock = None
    stop_requested = False
    if args.command == "run" and args.continuous:
        def stop(_signal, _frame):
            nonlocal stop_requested
            stop_requested = True
            if clock is not None:
                clock.stop_requested = True

        signal.signal(signal.SIGINT, stop)
        signal.signal(signal.SIGTERM, stop)

    with TemporaryDirectory(prefix="cva6-", dir=scratch) as workspace:
        work = Path(workspace)
        with legacy_config(work, args) as (base, cfg, pt, optimizer_args):
            if args.command == "prepare":
                sources = generate(base, cfg, pt, optimizer_args, args.count)
                staging = work / "corpus"
                seal(staging, sources)
                staging.rename(corpus)
                print(f"Prepared {len(load(corpus))} seeds: {corpus}")
                return

            seeds = load(corpus)
            if (not args.continuous and args.tests < len(seeds)) or args.workers > len(seeds):
                parser.error("Test budget must cover all seeds and workers cannot exceed batch size")
            results = ROOT / "results"
            results.mkdir(exist_ok=True)
            result = results / f"{label}-seed{args.seed}-{args.id}"
            result.mkdir()
            shutil.copyfile(corpus / "seeds.json", result / "seeds.json")
            print(f"Results: {result}", flush=True)
            sim = setup_run(base, cfg, pt, work, result, seeds)
            metadata = vars(args) | {
                "batch_size": len(seeds), "nop_points": pt["initial_coverage_counts"],
                "total_points": sum(len(bits) for bits in pt["initial_coverage"].values()),
            }
            if args.continuous:
                metadata.update(seconds=None, tests=None, dqn_schedule_tests=args.tests)
            (result / "run.json").write_text(json.dumps(metadata, indent=2) + "\n")
            clock = base.TU.Mytime()
            clock.stop_requested = stop_requested
            if clock.stop_requested:
                Path(pt["merged_cov_file"]).write_text(json.dumps(pt["initial_coverage"]))
                print("Stopped after setup.")
                return
            if args.mode == "thehuzz":
                run_original(base, cfg, pt, optimizer_args, clock, args, len(seeds))
            else:
                run_bandit(base, cfg, pt, optimizer_args, clock, args, seeds, sim, result)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Stopped during campaign setup.", file=sys.stderr)
        sys.exit(130)
