"""Run DQN or upstream bandit policies against a fixed Chipyard 1.7.1 suite."""
import argparse
import copy
import runpy
from pathlib import Path

from legacy import LegacyCVA6Suite

import numpy as np
from experiment import BASELINES, Baseline, run

UPSTREAM = {"epsilon-greedy": "EpsilonGreedy", "ucb": "UCB", "exp3": "EXP3"}


class UpstreamBandit:
    """Expose the original bandit over the arms that still have fixed tests."""

    gamma = None

    def __init__(self, name, arms, points, seed, reset_window=3, upstream=None):
        upstream = upstream or Path(__file__).resolve().parents[1] / "hwfuzzing-mab"
        definitions = runpy.run_path(str(upstream / "mabfuzz/MABAlgos.py"))
        self.policy = definitions["create_mab_object"](UPSTREAM[name], [arms, reset_window])
        self.base_reset = definitions["MABalgos"].reset_arm
        self.policy.tot_cov_points = points
        self.name = name
        self.epsilon = getattr(self.policy, "epsilon", 0.0)
        self.reset_window = reset_window
        self.random_state = np.random.RandomState(seed).get_state()

    def select_arm(self, state, available, tests, max_tests):
        eligible = np.flatnonzero(available)
        selected_policy = copy.copy(self.policy)
        selected_policy.n_arms = len(eligible)
        selected_policy.values = self.policy.values[eligible]
        selected_policy.counts = self.policy.counts[eligible]
        if self.name == "exp3":
            selected_policy.weights = self.policy.weights[eligible]
        previous = np.random.get_state()
        try:
            np.random.set_state(self.random_state)
            selected = int(selected_policy.select_arm())
            self.random_state = np.random.get_state()
        finally:
            np.random.set_state(previous)

        if self.name == "ucb":
            self.policy.time = selected_policy.time
        if self.name == "exp3":
            self.policy.counts[eligible] = selected_policy.counts
            self.policy.probabilities = np.zeros(self.policy.n_arms)
            self.policy.probabilities[eligible] = selected_policy.probabilities
        return int(eligible[selected])

    def update(self, *, arm, reward, **transition):
        self.policy.update(arm, reward)

    def reset(self, arm):
        if self.name == "exp3" and self.policy.n_arms == 1:
            self.base_reset(self.policy, arm)
            self.policy.weights[arm] = 1
        else:
            self.policy.reset_arm(arm)


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=root / "thehuzz-baseline/fuzzing-lab")
    parser.add_argument("--upstream", type=Path, default=root / "hwfuzzing-mab")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--agent", choices=("dqn", *BASELINES), default="ucb")
    parser.add_argument("--gamma", type=float, default=0.0)
    parser.add_argument("--train-freq", type=int, default=1)
    parser.add_argument("--reset-window", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-tests", type=int, default=300)
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--sim-timeout", type=float, default=300)
    args = parser.parse_args()
    if min(args.max_tests, args.batch_size, args.sim_timeout, args.train_freq) <= 0:
        parser.error("Test and batch sizes, timeout, and training frequency must be positive")
    if not 0 <= args.gamma <= 1 or args.reset_window < 0 or not 0 <= args.seed < 2**32:
        parser.error("Expected gamma in [0, 1], a nonnegative reset window, and a 32-bit seed")
    output = args.output.resolve()
    if any(output.is_relative_to(checkout.resolve()) for checkout in (args.checkout, args.upstream)):
        parser.error("Place results outside both original checkouts")
    if output.exists() or not output.parent.is_dir():
        parser.error("Choose a new output file in an existing directory")
    if args.agent == "dqn":
        import torch
        from agent import StatefulDQNAgent

        torch.set_num_threads(1)

    with LegacyCVA6Suite(args.checkout.resolve(), args.manifest.resolve(),
                         args.seed, args.sim_timeout, output.parent) as suite:
        arms = len(suite.remaining)
        if args.agent == "dqn":
            policy = StatefulDQNAgent(arms, gamma=args.gamma,
                                      train_freq=args.train_freq, seed=args.seed)
        elif args.agent in UPSTREAM:
            policy = UpstreamBandit(args.agent, arms, suite.total_points,
                                    args.seed, args.reset_window, args.upstream)
        else:
            policy = Baseline(args.agent, arms, suite.total_points, args.seed)
        result = run(suite, policy, output, args.max_tests, args.batch_size)
    print(f"{result.tests} tests completed, {result.covered} coverage points. CSV: {output}")


if __name__ == "__main__":
    main()
