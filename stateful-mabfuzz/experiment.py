"""Run coverage-only scheduling experiments on finite, predeclared test suites."""
import csv
from collections import deque
from dataclasses import dataclass

import numpy as np

FIELDS = (
    "step", "agent", "gamma", "selected_arm", "reward", "local_new_cov",
    "global_new_cov", "total_global_cov", "arm_zero_streak", "epsilon",
    "tests_completed",
)
BASELINES = ("epsilon-greedy", "ucb", "exp3", "random", "fifo")


@dataclass(frozen=True)
class Result:
    tests: int
    covered: int


class Baseline:
    """Bandit controls for finite queues, with optional three-pull policy reset."""

    gamma = None

    def __init__(self, name, arms, total_points, seed, reset_window=3):
        if name not in BASELINES or arms < 1 or total_points < 1 or reset_window < 0:
            raise ValueError("Invalid baseline, arm count, coverage universe, or reset window")
        self.name = name
        self.epsilon = {"epsilon-greedy": 0.2, "random": 1.0}.get(name, 0.0)
        self.rng = np.random.default_rng(seed)
        self.counts = np.zeros(arms, dtype=int)
        self.values = np.zeros(arms)
        self.log_weights = np.zeros(arms)
        self.decisions = 0
        self.total_points = total_points
        self.reset_window = reset_window if name in ("epsilon-greedy", "ucb", "exp3") else 0

    def select_arm(self, state, available, tests, max_tests):
        self.decisions += 1
        eligible = np.flatnonzero(available)
        if self.name == "exp3":
            weights = self.log_weights[eligible]
            weights = np.exp(weights - weights.max())
            self.probability = 0.9 * weights / weights.sum() + 0.1 / len(eligible)
            index = int(self.rng.choice(len(eligible), p=self.probability))
            self.selected_probability = self.probability[index]
            return int(eligible[index])
        if self.name == "fifo":
            return int(eligible[0])
        if self.epsilon and self.rng.random() < self.epsilon:
            return int(self.rng.choice(eligible))
        scores = self.values[eligible]
        if self.name == "ucb":
            scores = scores + np.sqrt(
                2 * np.log(self.decisions) / (self.counts[eligible] + 1e-6)
            )
        return int(eligible[scores.argmax()])

    def update(self, *, arm, reward, **transition):
        self.counts[arm] += 1
        self.values[arm] += (reward - self.values[arm]) / self.counts[arm]
        if self.name == "exp3":
            self.log_weights[arm] += (
                0.1 * reward / (len(self.counts) * self.total_points * self.selected_probability)
            )

    def reset(self, arm):
        self.counts[arm] = 0
        self.values[arm] = 0
        if self.name == "exp3" and len(self.counts) > 1:
            peers = np.delete(self.log_weights, arm)
            self.log_weights[arm] = np.logaddexp.reduce(peers) - np.log(len(peers))


class MockSuite:
    """Deterministic suite with shared points, arm-specific points, and saturation."""

    def __init__(self, arms, tests_per_arm, seed):
        self.total_points = 320 + 80 * arms
        self.remaining = [tests_per_arm] * arms
        self.rngs = [np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(arms)]
        self.initial_size = tests_per_arm
        self.initial_coverage = set()

    def run_batch(self, arm, size):
        size = min(size, self.remaining[arm])
        covered = set()
        rng = self.rngs[arm]
        for _ in range(size):
            draws = max(1, 9 - (self.initial_size - self.remaining[arm]) // 8)
            covered.update(map(int, rng.integers(0, 320, size=draws)))
            covered.update(map(int, rng.integers(320 + arm * 80, 400 + arm * 80, size=draws)))
            self.remaining[arm] -= 1
        return size, covered


def state_vector(pulls, streak, ewma, local, global_cov, remaining, recent, tests, max_tests):
    per_arm = np.column_stack((
        pulls / (pulls.sum() + 1.0),
        np.minimum(streak / 10.0, 1.0),
        np.tanh(ewma / 5.0),
        [len(points) / max(len(global_cov), 1) for points in local],
        np.tanh(np.asarray(remaining) / 50.0),
    ))
    return np.concatenate((
        per_arm.ravel(),
        [
            np.tanh(sum(recent) / 20.0),
            min(tests / max_tests, 1.0),
            np.tanh(len(global_cov) / 1000.0),
        ],
    )).astype(np.float32)


def run(suite, policy, output, max_tests, batch_size, *, alpha=0.25):
    if max_tests < 1 or batch_size < 1 or not 0 <= alpha <= 1:
        raise ValueError("Expected positive test budget and batch size, and alpha in [0, 1]")
    arms = len(suite.remaining)
    pulls = np.zeros(arms, dtype=int)
    streak = np.zeros(arms, dtype=int)
    ewma = np.zeros(arms)
    global_cov = set(suite.initial_coverage)
    local = [set(suite.initial_coverage) for _ in range(arms)]
    recent = deque(maxlen=20)
    reset_window = getattr(policy, "reset_window", 0)
    tests = step = 0

    with output.open("x", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(FIELDS)
        while tests < max_tests and any(suite.remaining):
            state = state_vector(pulls, streak, ewma, local, global_cov,
                                 suite.remaining, recent, tests, max_tests)
            arm = policy.select_arm(state, np.asarray(suite.remaining) > 0, tests, max_tests)
            epsilon = policy.epsilon
            completed, covered = suite.run_batch(arm, min(batch_size, max_tests - tests))
            tests += completed
            step += 1
            local_new = len(covered - local[arm])
            global_new = len(covered - global_cov)
            local[arm].update(covered)
            global_cov.update(covered)
            recent.append(global_new)
            reward = alpha * local_new + (1 - alpha) * global_new
            pulls[arm] += 1
            streak[arm] = 0 if local_new else streak[arm] + 1
            ewma[arm] = 0.7 * ewma[arm] + 0.3 * reward
            next_state = state_vector(pulls, streak, ewma, local, global_cov,
                                      suite.remaining, recent, tests, max_tests)
            available = np.asarray(suite.remaining) > 0
            done = tests >= max_tests or not available.any()
            policy.update(state=state, arm=arm, reward=reward, next_state=next_state,
                          available=available, done=done)
            writer.writerow((step, policy.name, policy.gamma, arm, reward, local_new,
                             global_new, len(global_cov), streak[arm], epsilon, tests))
            handle.flush()
            if reset_window and streak[arm] >= reset_window:
                policy.reset(arm)
                local[arm] = set(suite.initial_coverage)
                streak[arm] = 0
    return Result(tests, len(global_cov))
