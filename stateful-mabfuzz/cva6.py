"""Read RTL coverage from a fixed suite of precompiled CVA6 verification tests."""
import gzip
import json
import runpy
import shutil
import subprocess
import xml.etree.ElementTree as ET
from collections import deque
from pathlib import Path
from tempfile import TemporaryDirectory

SIMULATOR = "simv-chipyard.harness-CVA6Config"
METRICS = ("line", "branch", "cond", "fsm", "tgl")
VDB_TEST = Path(f"{SIMULATOR}.vdb/snps/coverage/db/testdata/test")


def read_coverage(directory, instances):
    """Use a stable metric, RTL instance, and bit index for each coverage point."""
    sizes = {}
    points = set()
    selected = set(instances)
    for metric in METRICS:
        path = directory / f"{metric}.verilog.data.xml"
        with gzip.open(path, "rb") as handle:
            root = ET.parse(handle).getroot()
        metric_sizes = {}
        for node in root.findall("instance_data"):
            name = node.attrib["name"]
            if name not in selected:
                continue
            bits = node.attrib["value"]
            if name in metric_sizes:
                raise ValueError(f"Duplicate coverage instance {name} in {path}")
            metric_sizes[name] = len(bits)
            points.update((metric, name, i) for i, bit in enumerate(bits) if bit == "1")
        sizes[metric] = metric_sizes
    if not any(sizes.values()):
        raise ValueError("No CVA6 coverage instances matched the simulator database")
    return sizes, points


def load_manifest(path):
    arms = json.loads(path.read_text())
    if not isinstance(arms, list) or not arms:
        raise ValueError("Manifest must be a non-empty JSON array of test queues")
    queues = []
    for arm in arms:
        if not isinstance(arm, list) or not arm or not all(isinstance(test, str) for test in arm):
            raise ValueError("Each arm must contain one or more ELF paths")
        queue = deque((path.parent / test).resolve(strict=True) for test in arm)
        for test in queue:
            with test.open("rb") as handle:
                header = handle.read(20)
            if len(header) != 20 or header[:6] != b"\x7fELF\x02\x01" or header[18:20] != b"\xf3\x00":
                raise ValueError(f"Expected a little-endian RISC-V ELF64 test: {test}")
        queues.append(queue)
    return queues


class CVA6Suite:
    """Read a simulator template and run coverage measurements in a private copy."""

    def __init__(self, checkout, manifest, seed, timeout, tmp_parent):
        self.queues = load_manifest(manifest)
        self.remaining = [len(queue) for queue in self.queues]
        self.template = checkout / "sim/sim_chipyard_1130/vcs_0"
        if not (self.template / SIMULATOR).is_file():
            raise FileNotFoundError(f"Build the CVA6 simulator first: {self.template / SIMULATOR}")
        self.dram = (checkout / "benchmarks/cva6/dramsim2_ini").resolve(strict=True)
        self.nop = (checkout / "noptest/inst_nop_file_0.riscv").resolve(strict=True)
        self.instances = runpy.run_path(str(checkout / "utils/cva6_inst_list.py"))["l"]
        self.seed = seed
        self.timeout = timeout
        self.tmp_parent = tmp_parent

    def __enter__(self):
        self.workspace = TemporaryDirectory(prefix="cva6-", dir=self.tmp_parent)
        try:
            self.worker = Path(self.workspace.name) / "worker"
            shutil.copytree(self.template, self.worker)
            self.sizes, self.initial_coverage = self._measure(self.nop)
            self.total_points = sum(sum(metric.values()) for metric in self.sizes.values())
        except BaseException:
            self.workspace.cleanup()
            raise
        return self

    def __exit__(self, *error):
        self.workspace.cleanup()

    def _measure(self, test):
        coverage_dir = self.worker / VDB_TEST
        if coverage_dir.exists():
            shutil.rmtree(coverage_dir)
        command = [
            f"./{SIMULATOR}", "+permissive", "-cm", "+".join(METRICS),
            "+dramsim", f"+dramsim_ini_dir={self.dram}",
            "+max-cycles=10000000", f"+ntb_random_seed={self.seed}",
            f"+loadmem={test}", "+vcs+finish+10000000",
            "+permissive-off", str(test),
        ]
        log_path = self.worker / "simulator.log"
        try:
            with log_path.open("wb") as log:
                subprocess.run(
                    command, cwd=self.worker, stdin=subprocess.DEVNULL,
                    stdout=log, stderr=subprocess.STDOUT, check=True, timeout=self.timeout,
                )
            return read_coverage(coverage_dir, self.instances)
        except (OSError, ValueError, ET.ParseError, subprocess.SubprocessError) as error:
            with log_path.open("rb") as log:
                log.seek(max(0, log_path.stat().st_size - 4096))
                tail = log.read().decode(errors="replace").strip()
            raise RuntimeError(f"CVA6 coverage failed for {test}: {error}\n{tail}") from error

    def run_batch(self, arm, size):
        size = min(size, self.remaining[arm])
        covered = set()
        for _ in range(size):
            sizes, points = self._measure(self.queues[arm][0])
            if sizes != self.sizes:
                raise ValueError("Simulator coverage layout changed relative to the NOP run")
            self.queues[arm].popleft()
            self.remaining[arm] -= 1
            covered.update(points)
        return size, covered
