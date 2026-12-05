# CVA6 coverage growth across 45 campaigns

## What belongs in the paper

Use the seed-selection study as the main reproduction result and the joint-arm study as the extension. Both ran on CVA6 with Chipyard 1.7.1 and used the same initial program hashes for each paired seed. They answer different questions. The first study compares five scheduling strategies under the legacy generation and mutation pipeline. The second compares four policies for choosing one of 48 seed–operator pairs, each producing a child directly from one of the four starting programs. Changing from the first protocol to the second also changes parent selection, mutation granularity and feedback frequency. A claim about the effect of adding an operator arm alone would require a control using the same fixed-parent, one-operator-per-child protocol.

**Recommended main figure.** Plot median total RTL coverage and median branch points against executed programs, with one panel per study and metric. Use a distinct horizontal axis for each study and retain the four starting programs in the count. All points on these curves have five observations per policy. The branch panels make the comparison relevant to Figure 3(a) of the original MABFuzz paper. Cite that figure for the metric and show this study’s own test budget. [Coverage growth figure](figures/matched-growth.pdf) · [MABFuzz paper](https://arxiv.org/pdf/2311.14594#page=6)

The [methods guide](METHODS.md) documents a qualification for the reproduction claim. In the local TheHuzz classroom implementation, all 3,330 feedback batches logged an empty interesting-test list. In the three seed MAB policies, depletion resets were frequent and no stagnation reset was recorded. Describe these results as a comparison on the local matched implementation.

## Seed selection across 2,359 programs

| Policy | Median total coverage | Median branch points | Mean coverage over the run¹ |
|---|---:|---:|---:|
| TheHuzz | 50.93% | 6,910 | 49.37% |
| UCB | 51.11% | 6,935 | 49.27% |
| Epsilon-greedy | 51.40% | 6,926 | 49.51% |
| EXP3 | 51.24% | 6,936 | 49.45% |
| Stateful DQN | 51.09% | 6,927 | 49.31% |

¹ For each seed, average cumulative coverage at every program count in the common interval, then take the median of those five averages. This rewards a policy for reaching coverage early. Endpoints and branch counts are also medians across seeds.

**Metric choice changes the ranking.** Epsilon-greedy leads on total coverage at the endpoint and over the full curve. EXP3 leads on branch coverage by just one median branch point over UCB. Toggle points account for 335,978 of 398,450 possible RTL coverage points (84.3%), so presenting the branch result alongside the total matters. At ten elapsed hours the same two policies lead on total coverage, with medians of 51.39% for epsilon-greedy and 51.24% for EXP3. [Matched endpoints](tables/matched_endpoints.csv) · [Elapsed-time results](tables/matched_time.csv)

**Seed pairing qualifies the advantage.** Epsilon-greedy exceeds TheHuzz on three seeds and trails on two. Relative to DQN it gains a median of only 0.03 percentage points in the five paired differences, despite a 0.32-point gap between the two group medians. The paired differences range from −0.43 to +0.43 points. Report both the endpoint medians and paired effects. These five seeds support a descriptive comparison, with substantial variation in which seed benefits. [Paired results](tables/paired.csv)

## Joint seed–operator selection across 406 programs

| Policy | Median total coverage | Median branch points | Most-used operator’s share² |
|---|---:|---:|---:|
| UCB | 48.27% | 6,618 | 34.1% |
| Epsilon-greedy | 47.99% | 6,654 | 39.6% |
| EXP3 | 46.72% | 6,532 | 10.2% |
| Stateful DQN | 46.90% | 6,540 | 10.7% |

² For each run, aggregate the first 402 child decisions by operator across its four parents, take the most frequent operator’s share, then take the median across seeds. Four starting programs plus 402 child tests give 406 programs. [Operator counts](tables/operator_pulls.csv) · [Per-seed behavior](tables/joint_behavior.csv)

**The strongest paired finding is early coverage under joint UCB.** At 406 programs UCB exceeds both EXP3 and DQN on all five seeds. Its median paired advantage is 1.21 points over EXP3 and 1.05 over DQN. UCB also exceeds epsilon-greedy on four seeds, though epsilon-greedy reaches more median branch points. Include the per-seed UCB–DQN differences, in seed order 42–46: +1.05, +0.70, +1.17, +0.71 and +1.75 percentage points. [Paired results](tables/paired.csv)

**The exploration schedule helps interpret the DQN result.** At program 406 the joint DQN logs an exploration probability of 98.48% on every seed. Its configured schedule takes 25,000 child tests to reach 5% exploration. Even the longest DQN runs here ended with exploration near 88%. The action frequencies show UCB and epsilon-greedy concentrating on particular operators earlier. This association cannot establish the causal contribution of any one operator or the performance of DQN after exploration decays. A follow-up could match the decay schedule to the achievable campaign budget. [Per-seed behavior](tables/joint_behavior.csv)

**The early ranking does not persist uniformly.** At 2,500 programs only seeds 43, 44 and 45 have data for all four joint policies. On this common subset the median total coverage is 49.58% for epsilon-greedy, 49.30% for DQN, 49.10% for EXP3 and 48.99% for UCB. In particular, UCB trails DQN on two of these three seeds. Include this as a secondary, explicitly three-seed sensitivity check. Losing two paired seeds limits what it can say about long-budget performance. [Later paired subset](tables/joint_late.csv)

## Experimental accounting

The experiments used seeds 42–46 for each configuration, with four starting programs per corpus. All nine Slurm allocations reached their 12-hour limit. They ran on the same node, each with one allocated CPU shared by five campaigns. Program-count comparisons avoid mixing execution throughput with coverage per test. Report elapsed-time comparisons within each study. The seed study records elapsed time at batch completion, and the joint study starts its child-test clock after seed warm-up.

Of 45 traces, 42 extend beyond 11.9 recorded hours. The earliest last observation in each study sets its complete five-seed horizon. For plots at fixed times use the latest observation at or before the cutoff and include every test in the last completed batch. No coverage is extrapolated past the final observation.

| Study | Trace ending early | Last recorded program | Recorded duration |
|---|---|---:|---:|
| Seed selection | Epsilon-greedy, seed 45 | 2,359 | 10.71 h |
| Joint arms | EXP3, seed 42 | 406 | 1.70 h |
| Joint arms | DQN, seed 46 | 1,604 | 6.35 h |

The causes of these three recording stops are unverified. Their completed observations are included. Treat the five campaign seeds as the replicates; successive tests within a campaign share training and coverage history. The longest all-seed elapsed-time cutoffs are 38,556.4 seconds for the seed-selection study and 6,120.002 seconds after warm-up for the joint study. [Run inventory](tables/runs.csv) · [Slurm accounting](slurm.psv)

## Archive and reproduction

The raw directory holds per-study, per-policy, per-seed results, launcher logs and the five starting corpora. The copy manifest records the original path, size and SHA-256 of each archived source file. Transient simulator workspaces were excluded. The analysis reads only the archived measurements, verifies the file hashes and seed manifests, checks that test counts and cumulative coverage are monotonic, and rebuilds all tables and the figure.

From this directory, run `python3.11 analysis/analyze.py` with Gnuplot on the path. The matched endpoints and paired differences give the compact main-paper table. The complete run inventory, intermediate checkpoints, action counts and three-seed late analysis belong in the supplement. [Copy manifest](manifest.csv) · [Analysis script](analysis/analyze.py) · [Individual seed checkpoints](tables/per_seed.csv)
