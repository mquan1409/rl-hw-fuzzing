"""CPU DQN for selecting scheduled tests from a fixed verification suite."""
import random
from collections import deque
from typing import NamedTuple

import numpy as np
import torch
from torch import nn


class Transition(NamedTuple):
    state: np.ndarray
    arm: int
    reward: float
    next_state: np.ndarray
    available: np.ndarray
    done: bool


class StatefulDQNAgent:
    name = "dqn"

    def __init__(self, arms, *, gamma=0.0, train_freq=1, seed=0):
        if arms < 1 or not 0 <= gamma <= 1 or train_freq < 1:
            raise ValueError("Expected positive arms and train_freq, and gamma in [0, 1]")
        self.gamma = gamma
        self.train_freq = train_freq
        self.rng = random.Random(seed)
        self.replay = deque(maxlen=10_000)
        self.steps = self.updates = self.syncs = 0
        self.epsilon = 1.0
        with torch.random.fork_rng(devices=[]):
            torch.manual_seed(seed)
            self.online = self._network(arms)
            self.target = self._network(arms)
        self.target.load_state_dict(self.online.state_dict())
        self.target.requires_grad_(False)
        self.optimizer = torch.optim.Adam(self.online.parameters(), lr=1e-3)
        self.loss = nn.SmoothL1Loss()

    @staticmethod
    def _network(arms):
        return nn.Sequential(
            nn.Linear(5 * arms + 3, 64),
            nn.ReLU(),
            nn.Linear(64, 64),
            nn.ReLU(),
            nn.Linear(64, arms),
        ).to(device="cpu", dtype=torch.float32)

    def select_arm(self, state, available, tests, max_tests):
        self.last_state = state
        self.epsilon = 1.0 - 0.95 * min(tests / (0.25 * max_tests), 1.0)
        if self.rng.random() < self.epsilon:
            return self.rng.choice(np.flatnonzero(available).tolist())
        with torch.no_grad():
            scores = self.online(torch.from_numpy(state))
            return int(scores.masked_fill(~torch.from_numpy(available), -torch.inf).argmax())

    def update(self, *, state, arm, reward, next_state, available, done):
        self.replay.append(Transition(state, arm, reward, next_state, available, done))
        self.steps += 1
        if len(self.replay) < 64 or self.steps % self.train_freq:
            return
        batch = Transition(*zip(*self.rng.sample(self.replay, 64)))
        states = torch.from_numpy(np.stack(batch.state))
        arms = torch.tensor(batch.arm).unsqueeze(1)
        rewards = torch.tensor(batch.reward, dtype=torch.float32)
        scores = self.online(states).gather(1, arms).squeeze(1)
        with torch.no_grad():
            targets = rewards
            if self.gamma:
                next_scores = self.target(torch.from_numpy(np.stack(batch.next_state)))
                available = torch.from_numpy(np.stack(batch.available))
                best = next_scores.masked_fill(~available, -torch.inf).amax(dim=1)
                best = best.masked_fill(torch.tensor(batch.done), 0.0)
                targets = rewards + self.gamma * best
        loss = self.loss(scores, targets)
        self.optimizer.zero_grad()
        loss.backward()
        self.optimizer.step()
        self.updates += 1
        if self.updates % 100 == 0:
            self.target.load_state_dict(self.online.state_dict())
            self.syncs += 1
