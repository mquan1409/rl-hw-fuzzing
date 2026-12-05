import csv
import os
import tempfile
from unittest.mock import patch
import unittest
from pathlib import Path

import joint


class JointTest(unittest.TestCase):
    def test_arm_order_and_fixed_children(self):
        seeds = joint.load(joint.MATCHED / "corpora/seed-42")
        pairs = joint.arm_table(seeds)
        self.assertEqual(len(set(pairs)), 48)
        self.assertEqual(pairs[12], (1, "bitflip_1"))
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, TMP_THEHUZZ_ROOT="/tmp"):
            path = Path(tmp) / "child.hex"
            for operator in joint.OPERATORS:
                args = (seeds[0], operator, 42, path)
                joint.write_child(*args)
                first = path.read_bytes()
                self.assertEqual(len(first), seeds[0].stat().st_size)
                joint.write_child(*args)
                self.assertEqual(first, path.read_bytes())

    def test_all_policies_and_attribution(self):
        pairs = joint.arm_table(["a", "b"])
        for name in joint.POLICIES:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "trace.csv"
                seen = []
                def measure(arm, index):
                    seen.append((arm,index))
                    return {"branch": 1 << (1 + arm)}
                joint.schedule(name, pairs, 20, 300, 42, {"branch": 1},
                               [{"branch": 1}] * 2, 64, measure, out)
                with out.open() as f:
                    rows = list(csv.DictReader(f))
                self.assertEqual(len(rows), 300)
                prior = set()
                for row, (arm, index) in zip(rows, seen):
                    seed, operator = pairs[arm]
                    self.assertEqual((int(row["seed_index"]), row["operator"], int(row["variant"])),
                                     (seed, operator, index))
                    self.assertEqual(float(row["reward"]), float(arm not in prior))
                    prior.add(arm)
                self.assertEqual(len(prior), int(rows[-1]["total_global_cov"]) - 1)

    def test_continuous_exceeds_reference_budget_and_flushes(self):
        pairs = joint.arm_table(["first"])
        for name in joint.POLICIES:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "trace.csv"
                seen = []
                def measure(arm, index):
                    seen.append((arm, index))
                    return {"branch": 1}
                joint.schedule(name, pairs, None, 2, 42, {"branch": 1}, [{"branch": 1}],
                               64, measure, out, stop_requested=lambda: len(seen) == 70)
                with out.open() as stream:
                    rows = list(csv.DictReader(stream))
                self.assertEqual(len(rows), 70)
                self.assertEqual(rows[-1]["tests_including_seeds"], "71")
                self.assertEqual(len(set(seen)), 70)
