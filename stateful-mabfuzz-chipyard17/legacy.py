"""Coverage adapter for TheHuzz's prebuilt Chipyard 1.7.1 CVA6 simulator."""
import json
import re
import runpy
import shutil
import subprocess
import sys
from collections import deque
from pathlib import Path

# Import the shared coverage helpers without writing bytecode beside them.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stateful-mabfuzz"))
from cva6 import CVA6Suite, METRICS, read_coverage

SIMULATOR = "simv-chipyard-CVA6Config"
VDB_TEST = Path(f"{SIMULATOR}.vdb/snps/coverage/db/testdata/test")
BYTE = re.compile(r"[0-9a-fA-F]{2}")


def load_memory_queues(manifest):
    data = json.loads(manifest.read_text())
    if not isinstance(data, list) or not data:
        raise ValueError("Manifest must contain at least one queue")
    queues = []
    for arm in data:
        if not isinstance(arm, list) or not arm or any(not isinstance(p, str) for p in arm):
            raise ValueError("Each queue must contain one or more .mem paths")
        queue = deque((manifest.parent / path).resolve(strict=True) for path in arm)
        for image in queue:
            if image.suffix != ".mem":
                raise ValueError(f"Expected a .mem file: {image}")
            lines = image.read_text(encoding="ascii").splitlines()
            if not lines or any(not BYTE.fullmatch(line) for line in lines):
                raise ValueError(f"Expected one hexadecimal byte per line: {image}")
        queues.append(queue)
    return queues


class LegacyCVA6Suite(CVA6Suite):
    def __init__(self, checkout, manifest, seed, timeout, tmp_parent):
        self.queues = load_memory_queues(manifest)
        self.remaining = [len(queue) for queue in self.queues]
        self.template = checkout / "sim/sim_chipyard/vcs_0"
        for filename in (SIMULATOR, "dummy.riscv"):
            if not (self.template / filename).is_file():
                raise FileNotFoundError(self.template / filename)
        self.dram = (checkout / "benchmarks/cva6/dramsim2_ini").resolve(strict=True)
        self.instances = runpy.run_path(str(checkout / "utils/cva6_inst_list.py"))["l"]
        self.nop = None
        self.seed = seed
        self.timeout = timeout
        self.tmp_parent = tmp_parent

    def _measure(self, test):
        if test is None:
            test = self.worker / "nop.mem"
            # RV64 NOP (addi x0, x0, 0), in little-endian byte-per-line format.
            test.write_text("13\n00\n00\n00\n" * 1024)
        coverage_dir = self.worker / VDB_TEST
        if coverage_dir.exists():
            shutil.rmtree(coverage_dir)
        command = [
            f"./{SIMULATOR}", "+permissive", "-cm", "+".join(METRICS),
            "+dramsim", f"+dramsim_ini_dir={self.dram}", f"+loadmem={test}",
            "+loadmem_addr=80000000", "+max-cycles=1000000",
            f"+ntb_random_seed={self.seed}", "+vcs+finish+3400000",
            "+permissive-off", "dummy.riscv",
        ]
        log = self.worker / "legacy-sim.log"
        with log.open("wb") as handle:
            try:
                subprocess.run(command, cwd=self.worker, stdin=subprocess.DEVNULL,
                               stdout=handle, stderr=subprocess.STDOUT,
                               timeout=self.timeout, check=True)
            except subprocess.SubprocessError as error:
                with log.open("rb") as output:
                    output.seek(max(0, log.stat().st_size - 4096))
                    details = output.read().decode(errors="replace").strip()
                raise RuntimeError(f"Legacy CVA6 failed for {test}: {error}\n{details}") from error
        return read_coverage(coverage_dir, self.instances)
