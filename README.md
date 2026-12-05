# RL hardware fuzzing on CVA6

This research artifact compares how seed selection and mutation-operator selection affect RTL coverage on CVA6 under Chipyard 1.7.1. It includes the coverage runners, four starting programs per campaign seed, records from 45 campaigns, and the analysis that produced the paper tables and growth figure. The project measures cumulative RTL coverage across 398,450 line, branch, condition, FSM and toggle points.

## Reproduce the results from a clone

On Linux, install Python 3.11 and Gnuplot with its `pdfcairo` terminal. Clone the repository, then run:

```bash
git clone https://github.com/mquan1409/rl-hw-fuzzing.git
cd rl-hw-fuzzing
python3.11 analysis/analyze.py
```

This command uses the Python standard library, verifies the archived input checksums and seed hashes, checks trace consistency, and rebuilds the CSV tables and PDF from the 45 traces. It runs independently of PyTorch, a RISC-V toolchain and a simulator license. Start with the [growth figure](figures/matched-growth.pdf), [results and limitations](REPORT.md), [methods guide](METHODS.md), and [paired differences](tables/paired.csv). The [data manifest](manifest.csv) uses repository-relative paths; launcher-log path prefixes were normalized for distribution.

## The nine configurations

| Study | Modes | Action and feedback |
|---|---|---|
| TheHuzz baseline | TheHuzz | Global FIFO queue with the local classroom generation and mutation feedback implementation. |
| Seed selection | MABFuzz UCB, epsilon-greedy, EXP3, stateful DQN | Choose one of four seed-lineage queues, simulate a batch and update from local and global coverage gains. |
| Joint selection | UCB, epsilon-greedy, EXP3, stateful DQN | Choose one of 48 fixed parent–operator pairs, execute one child and credit that pair. |

Both studies used campaign seeds 42–46. Joint DQN has one output for each pair. The DQNs use CPU PyTorch with zero discount, so they predict immediate reward. The two studies differ in how they generate children and how often they update the policy. Use within-study comparisons for policy effects. All nine allocations reached 12 hours; 42 traces reached at least 11.9 recorded hours. The five-seed common horizons are 2,359 programs for the seed study and 406 for the joint study. [Methods](METHODS.md) · [Run inventory](tables/runs.csv)

## Build and run fresh campaigns

The licensed simulation pipeline uses Linux, Bash, GNU Make, an RV64 bare-metal toolchain and the VCS coverage build. See [building or providing the simulator](docs/SIMULATOR.md) for the clean-checkout commands and the historical simulator fingerprint. A complete licensed build can be reused across all nine modes.

Create the Python environment at the repository root. CPU PyTorch is required for DQN and the full test suite.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install --index-url https://download.pytorch.org/whl/cpu 'torch==2.9.1+cpu'
```

After loading your Chipyard toolchain environment and VCS license environment, set `VCS_TEMPLATE` to an absolute path containing the prepared simulation runtime. It defaults to `build/vcs-template` in this repository. Confirm the real measurement path with a small fresh run:

```bash
python -B cva6-matched-chipyard17/matched.py run \
  --mode thehuzz --seed 42 --tests 12 --seconds 300 --id smoke
python -B cva6-joint-arms-chipyard17/joint.py \
  --policy ucb --seed 42 --tests 12 --output smoke-joint-ucb
```

The first command counts the four starting programs within its 12-test budget. The joint command runs 12 children after four starting programs. Use a fresh ID or output directory for each run. Check `total_points` (seed study) or the sum of `universe` (joint study) in each new `run.json` against 398,450 before comparing percentages.

### Five replicates per policy

Run one line per allocation from the repository root. Each line starts five independent campaigns using seeds 42–46 and prints its results directory. Set the allocation wall time to 12 hours to match the historical experiment. Ctrl+C asks that launcher to finish current work and close its outputs. Use the same CPU, simulator-worker and memory settings when comparing time-based measurements. Historical allocations requested one CPU and 5,000 MB shared by five processes.

```bash
bash cva6-matched-chipyard17/run_thehuzz_continuous.sh
MAB_POLICY=ucb bash cva6-matched-chipyard17/run_mabfuzz_continuous.sh
MAB_POLICY=epsilon-greedy bash cva6-matched-chipyard17/run_mabfuzz_continuous.sh
MAB_POLICY=exp3 bash cva6-matched-chipyard17/run_mabfuzz_continuous.sh
bash cva6-matched-chipyard17/run_stateful_mabfuzz_continuous.sh

bash cva6-joint-arms-chipyard17/run_ucb_continuous.sh
bash cva6-joint-arms-chipyard17/run_epsilon_greedy_continuous.sh
bash cva6-joint-arms-chipyard17/run_exp3_continuous.sh
bash cva6-joint-arms-chipyard17/run_dqn_continuous.sh
```

The seed launchers verify the included corpus for each seed. Their output goes under `cva6-matched-chipyard17/results/`. The joint launchers write under `cva6-joint-arms-chipyard17/results/`. Archived reference measurements live under `raw/`. The [analysis](analysis/analyze.py) reads that archive; a fresh campaign produces its own measurements.

### Test the code without a VCS license

Activate the Python environment and put the bare-metal compiler and binutils on PATH. The seed integration tests exercise the real compiler and mutator with a VCS stand-in. Joint unit tests cover deterministic child generation, reward attribution and all four policies.

```bash
python -B -m unittest discover -s cva6-matched-chipyard17 -v
python -B -m unittest discover -s cva6-joint-arms-chipyard17 -v
```

### Artifact map

| Location | Contents |
|---|---|
| `raw/seed/`, `raw/joint/`, `raw/corpora/` | Measurements, run metadata and ordered program images |
| `analysis/`, `tables/`, `figures/` | Rebuild script, per-seed comparisons and exportable figure |
| `cva6-matched-chipyard17/`, `cva6-joint-arms-chipyard17/` | Experiment runners, launchers and tests |
| `stateful-mabfuzz/`, `stateful-mabfuzz-chipyard17/`, `hwfuzzing-mab/mabfuzz/` | Neural agent, policy adapter and upstream bandit implementation |
| `methods/`, `slurm.psv` | Method audit, source fingerprints, references, software evidence and allocations |

For attribution use the included [BibTeX](methods/references.bib). Licensing details are in [Third-party notices](THIRD_PARTY.md).
