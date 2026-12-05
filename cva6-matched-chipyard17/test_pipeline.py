"""Opt-in integration check with the real compiler and an instrumented VCS stand-in."""
import csv
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def write_vcs_fixture(path):
    path.mkdir()
    (path / "dummy.riscv").touch()
    binary = path / "simv-chipyard-CVA6Config"
    binary.write_text(f"#!{sys.executable}\n" + '''
import gzip
import hashlib
import os
import signal
import sys
from pathlib import Path
data = Path(next(arg.partition("=")[2] for arg in sys.argv if arg.startswith("+loadmem="))).read_bytes()
# Record the identity of each input at the simulator interface.
trace_path = Path(os.environ["MATCHED_FIXTURE_TRACES"])
with trace_path.open("a") as trace:
    trace.write(hashlib.sha256(data).hexdigest() + "\\n")
if "MATCHED_FIXTURE_STOP_PARENT" in os.environ and len(trace_path.read_text().splitlines()) == 9:
    os.kill(int(os.environ["MATCHED_FIXTURE_STOP_PARENT"]), signal.SIGTERM)
out = Path("simv-chipyard-CVA6Config.vdb/snps/coverage/db/testdata/test")
out.mkdir(parents=True, exist_ok=True)
instance = "TestDriver.testHarness.chiptop.system.tile_prci_domain.tile_reset_domain.cva6_tile.core.i_ariane"
covered = int.from_bytes(hashlib.sha256(data).digest()[:2], "little") % 64
bits = "".join("1" if i == covered else "0" for i in range(64))
for metric in ("line", "branch", "cond", "fsm", "tgl"):
    with gzip.open(out / (metric + ".verilog.data.xml"), "wt") as stream:
        stream.write(f'<root><instance_data name="{instance}" value="{bits}"/></root>')
''')
    binary.chmod(0o755)


class PipelineTest(unittest.TestCase):
    def test_vcs_timeout_keeps_diagnostics(self):
        import os

        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            simulator = work / "simv-chipyard-CVA6Config"
            simulator.write_text("#!/bin/bash\necho 'waiting for simulator startup'\nsleep 20\n")
            simulator.chmod(0o755)
            result = work / "results"
            result.mkdir()
            wrapper = ROOT / "legacy/utils/vcs_run_cva6.bash"
            process = subprocess.run(
                [wrapper, work, work, work / "nop.mem", "unused.log", "3400000"],
                env=os.environ | {"MATCHED_SIM_TIMEOUT": "1", "MATCHED_RESULT_DIR": str(result)},
                text=True, capture_output=True, timeout=5,
            )
            self.assertEqual(process.returncode, 124)
            saved, = result.glob("vcs-failure-*.log")
            self.assertIn("waiting for simulator startup", saved.read_text())

    def test_shared_legacy_programs_and_all_modes(self):
        prepared = ROOT / "corpora/seed-42"
        if not prepared.exists():
            self.skipTest("Run matched.py prepare --seed 42 first")
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            (work / "corpora").mkdir()
            shutil.copytree(prepared, work / "corpora/seed-42")
            fixture = work / "vcs"
            write_vcs_fixture(fixture)
            manifests = []
            traces = []
            variants = (
                ("thehuzz", None), ("mabfuzz", None), ("stateful", None),
                ("mabfuzz", "epsilon-greedy"), ("mabfuzz", "exp3"),
            )
            for mode, policy in variants:
                label = f"{mode}-{policy}" if policy else mode
                trace = work / f"{label}.trace"
                extra = ["--mab-policy", policy] if policy else []
                command = (
                    "import os, sys; from pathlib import Path; import matched; "
                    f"matched.ROOT = Path({str(work)!r}); matched.TEMPLATE = Path({str(fixture)!r}); "
                    f"os.environ['MATCHED_FIXTURE_TRACES'] = {str(trace)!r}; "
                    f"sys.argv = ['matched.py', 'run', '--mode', {mode!r}, '--seed', '42', '--tests', '12'] + {extra!r}; "
                    "matched.main()"
                )
                result = subprocess.run([sys.executable, "-B", "-c", command], cwd=ROOT,
                                        capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                directory = work / "results" / f"{label}-seed42-main"
                if mode == "mabfuzz":
                    self.assertEqual(json.loads((directory / "run.json").read_text()).get("mab_policy", "ucb"),
                                     policy or "ucb")
                manifests.append((directory / "seeds.json").read_bytes())
                digests = trace.read_text().splitlines()
                # NOP is first, followed by the four actual compiled seeds.
                traces.append(digests[:5])
                self.assertTrue(set(digests[5:]) - set(digests[:5]))
                rows = [json.loads(line) for line in (directory / "cov_log.jsonl").read_text().splitlines()]
                self.assertEqual(len(rows), 12)
                if mode != "thehuzz":
                    with (directory / "policy.csv").open() as handle:
                        self.assertEqual(int(list(csv.DictReader(handle))[-1]["tests_completed"]), 12)
            self.assertEqual(len(set(manifests)), 1)
            self.assertTrue(all(trace == traces[0] for trace in traces))


    def test_continuous_modes_ignore_budgets_and_flush_on_stop(self):
        prepared = ROOT / "corpora/seed-42"
        if not prepared.exists():
            self.skipTest("Run matched.py prepare --seed 42 first")
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            (work / "corpora").mkdir()
            shutil.copytree(prepared, work / "corpora/seed-42")
            fixture = work / "vcs"
            write_vcs_fixture(fixture)
            for mode in ("thehuzz", "mabfuzz", "stateful"):
                with self.subTest(mode=mode):
                    trace = work / f"{mode}.trace"
                    command = (
                        "import os, sys; from pathlib import Path; import matched; "
                        f"matched.ROOT = Path({str(work)!r}); matched.TEMPLATE = Path({str(fixture)!r}); "
                        f"os.environ['MATCHED_FIXTURE_TRACES'] = {str(trace)!r}; "
                        "os.environ['MATCHED_FIXTURE_STOP_PARENT'] = str(os.getpid()); "
                        f"sys.argv = ['matched.py', 'run', '--mode', {mode!r}, '--seed', '42', "
                        "'--tests', '4', '--seconds', '1', '--continuous']; matched.main()"
                    )
                    result = subprocess.run([sys.executable, "-B", "-c", command], cwd=ROOT,
                                            capture_output=True, text=True, timeout=60)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    directory = work / "results" / f"{mode}-seed42-main"
                    rows = (directory / "cov_log.jsonl").read_text().splitlines()
                    self.assertGreaterEqual(len(rows), 8)
                    self.assertTrue((directory / "merged_cov.json").is_file())
                    meta = json.loads((directory / "run.json").read_text())
                    self.assertIsNone(meta["tests"])
                    self.assertIsNone(meta["seconds"])
