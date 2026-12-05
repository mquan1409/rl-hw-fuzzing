# Methods and implementation details for the CVA6 coverage study

## Names to use in the paper

Use **UCB** (upper confidence bound) for the mode sometimes called “HCB.” Use **MABFuzz ε-greedy, MABFuzz UCB, and MABFuzz EXP3** for the three published seed-selection policies ported to the matched runner. Use **seed DQN** and **joint-arm DQN** for this project's neural policies. The joint DQN has one output per seed–operator pair. A two-head network was discussed during design, but the recorded experiment used a single 48-output head. TheHuzz here denotes the local classroom baseline in coverage-only mode. [TheHuzz paper](https://www.usenix.org/conference/usenixsecurity22/presentation/kande) · [MABFuzz paper](https://past.date-conference.com/proceedings-archive/2024/DATA/1157_pdf_upload.pdf)

| Mode and archive key | What one decision selects | Feedback and arm lifecycle | Paper role |
|---|---|---|---|
| TheHuzz, seed/thehuzz | Next up to four programs from a single FIFO queue | Global coverage increments enter the course feedback function. New programs fill batch shortages. | Local baseline |
| MABFuzz UCB, seed/ucb | One of four lineage queues | Mean reward plus count bonus. Stagnation or exhaustion can reset the selected arm. | Published policy in matched port |
| MABFuzz ε-greedy, seed/epsilon-greedy | One of four lineage queues | Uniform exploration with probability 0.2, otherwise highest mean reward. Same resets as UCB. | Published policy in matched port |
| MABFuzz EXP3, seed/exp3 | One of four lineage queues | Sample from a smoothed weight distribution and update the selected weight. Same reset triggers. | Published policy in matched port |
| Seed DQN, seed/dqn | One of four lineage queues | Predict immediate coverage reward from 23 features. Replenish depleted queues. | Project extension |
| Joint UCB, joint/ucb | One of 48 pairs | UCB statistics per pair. Three selected pulls with zero seed-local gain trigger a policy reset. | Joint-action extension |
| Joint ε-greedy, joint/epsilon-greedy | One of 48 pairs | Mean reward per pair and fixed 0.2 exploration. Same joint reset trigger as UCB. | Joint-action extension |
| Joint EXP3, joint/exp3 | One of 48 pairs | EXP3 weights per pair. Importance-weighted update and joint reset handling. | Joint-action extension |
| Joint DQN, joint/dqn | One of 48 pairs | Predict immediate reward from 243 features. Continuous arms remain available. | Joint-action extension |

Each row has five paired replicates, identified by campaign seeds 42–46. Within a replicate, the four starting *programs* occupy indices 0–3. Keep campaign seed, parent program, and arm ID distinct in the text. [Run inventory](tables/runs.csv) · [Ordered starting corpora](raw/corpora)

## Common target and measurement

The campaigns exercised the CVA6 design in the local Chipyard 1.7.1 simulation environment using the prebuilt VCS CVA6 configuration. The two runners share the simulator template and the matched coverage adapter. The archived settings select the five VCS metrics in the table below. For every test, coverage is the cumulative union of observed hardware coverage points including the NOP baseline. A point first observed on an earlier test adds zero to global novelty on a subsequent test. Branch results in the report are counts of distinct branch points. [Target configuration](cva6-matched-chipyard17/legacy/benchmarks/config_cva6.py) · [Measurement wrapper](cva6-matched-chipyard17/legacy/utils/vcs_run_cva6.bash)

| Metric | Coverage points |
|---|---:|
| Line | 6,183 |
| Branch | 11,147 |
| Condition | 44,943 |
| FSM | 199 |
| Toggle | 335,978 |
| **Total** | **398,450** |

Aggregate coverage is 100 times the number of covered points divided by 398,450. It weights each point equally, giving toggle coverage about 84.3% of the denominator. The matched runs used one simulator worker per campaign. Five concurrent campaigns shared each one-CPU, 5,000 MB Slurm allocation. All nine allocations ran on n02-hera with a 12-hour allocation limit. Shared resources and differing start times affect wall-clock throughput. The paper uses paired program budgets as its primary comparison. [Slurm evidence](slurm.psv) · [Matched endpoint definitions](REPORT.md)

The wrapper passes the campaign seed to VCS, sets a 300-second default process timeout, supplies a one-million-cycle ceiling and passes the configured simulator finish time of 3,400,000 (340 × 10,000 ps in the local target configuration). These are limits, not observed instruction or cycle counts. The target ran in coverage-only mode. No vulnerability count or detection-speed claim can be estimated from these data. All 20 surviving joint workspaces have the same simulator executable hash. Nineteen retained a parseable compiler/runtime banner for VCS V-2023.12-SP2-2_Full64. The shared Python environment inspected after the runs reports Python 3.11.13, CPU PyTorch 2.9.1+cpu and NumPy 2.4.6. The run JSONs do not pin the exact CVA6 RTL revision or a per-run Python package lock. [Environment record](methods/environment.json) · [Simulator evidence by workspace](methods/simulator_evidence.csv)

## The local TheHuzz control and the seed pipelines

The baseline loads four matched seed programs, simulates the oldest pending programs first, merges their coverage and passes per-program increments to the course feedback function. When fewer than four tests are waiting, it generates fresh programs to fill the batch. The generator config requests 20 test instructions, with 15 NOPs on each side. In the marked mutation region each eligible non-NOP instruction passes a random gate with probability 100/101. The legacy mutator chooses an operator separately at each selected instruction. A child can therefore contain several operator types. [Queue implementation](cva6-matched-chipyard17/legacy/thehuzz/thehuzz_utils.py) · [Mutation loop](cva6-matched-chipyard17/legacy/thehuzz/prog_mut.py)

**A consequential course-code difference.** With the configured maximum mutation count of ten, the local feedback function immediately skips queues over 1,000 entries. For smaller queues its load factor is zero and its provisional count remains ten, even for a coverage-increasing test. The `interesting` designation sits inside the branch for a provisional count below one. In the reachable default path, a fresh program instead receives a uniform draw of zero through four children; an already-mutated program receives zero. The age multiplier is computed but its application is commented out. The consequence is observable: **zero of 3,330 logged TheHuzz feedback batches** across the five seeds recorded a nonempty interesting list. This changes how to interpret a comparison to published TheHuzz. The seed-lineage custom runner also calls this function after feedback, with a separate explicit warm-up rule. [Feedback function](cva6-matched-chipyard17/legacy/thehuzz/fuzz.py) · [Audit by run](methods/audit_by_run.csv)

In the four lineage-policy modes, each initial program starts a FIFO arm. The runner measures the four starting programs and creates three initial mutated children per parent. A selection then executes up to four queued children from the chosen arm, observes the completed batch, updates coverage and applies the feedback and reset logic. An empty arm can be repopulated with a newly generated root. The lineage occupying an arm slot can therefore change during the run. TheHuzz uses the common FIFO and its own fill rule. Its baseline does not assign bandit rewards or make four-arm decisions. [Matched campaign loop](cva6-matched-chipyard17/matched.py)

## Reward, policy equations and resets

For the seed bandits and both neural configurations, the common reward is **R = 0.25 L + 0.75 G**. Here L counts newly covered points in the selected lineage or parent history, and G counts newly covered points across the campaign. These terms can overlap. A point new to both contributes 1.0; a previously seen global point that is new locally contributes 0.25. A seed-lineage action can accumulate reward over several programs. A joint action earns the reward of exactly one child.

- **ε-greedy.** Draw a uniform arm with probability 0.2. Otherwise select the first maximum of the estimated mean rewards. Increment the pull count and update the empirical mean using the observed raw reward.
- **UCB.** At decision t, increment the policy clock, then maximize mean reward plus √[2 log(t)/(arm count + 0.000001)]. Values and counts start at zero. The implementation uses a first-index argmax for ties. Its clock counts decisions, so t advances once per batch in the lineage study and once per child in the joint study.
- **EXP3.** Start with unit weights. For A available arms, sample i with probability pᵢ = 0.9 wᵢ/Σw + 0.1/A. Divide R by the coverage universe of 398,450 points, then by pᵢ to form the estimated reward. For these continuous runs, the multiplier on the selected weight is exp[(0.1/A) × estimated reward]. EXP3's 0.1 mixing parameter is distinct from the neural discount factor. The zero in the joint EXP3 CSV's epsilon column is an adapter default; EXP3 samples stochastically.

The seed MAB policies implement RC1 (three selected decisions with zero summed local gain) and RC2 (no pending child in the chosen queue). The runner discards the local lineage on reset. UCB and ε-greedy clear that slot's statistics; EXP3 reassigns its weight using peer weights. The seed DQN keeps shared model parameters when it replenishes a depleted queue and omits RC1. **No RC1 event appears in any of the 15 seed MAB policy traces.** RC2 occurs frequently: 2,247 recorded UCB updates, 2,244 ε-greedy updates and 2,281 EXP3 updates carry RC2. Seed DQN records 2,228 depletion events. This experiment gives little basis for attributing performance differences to disabling the three-pull rule. [Policy classes](hwfuzzing-mab/mabfuzz/MABAlgos.py) · [Recorded resets](methods/audit_by_run.csv)

## Stateful DQN in both studies

The seed model has shape **23 → 64 → 64 → 4**. The joint model has shape **243 → 64 → 64 → 48**. Both use ReLU after the hidden layers and a linear output. For A arms, the input has 5A + 3 float32 values. Each arm contributes pull share, zero-local-gain streak capped at ten and scaled to [0,1], tanh(EWMA reward / 5), local covered points divided by global covered points, and tanh(pool size / 50). The EWMA weights the previous estimate by 0.7 and the new reward by 0.3. Global features are tanh(sum of newly global points over the last 20 decisions / 20), reference-budget progress capped at one, and tanh(global covered points / 1,000). In the joint study, all 12 operators of a parent share its local coverage history, and the pool-size feature is constant at one in continuous mode. Pull, streak and EWMA features are maintained per pair. [Agent](stateful-mabfuzz/agent.py) · [Seed state builder](cva6-matched-chipyard17/matched.py) · [Joint state builder](cva6-joint-arms-chipyard17/joint.py)

Both agents use CPU execution, uniform replay with capacity 10,000, minibatches of 64, Adam with learning rate 0.001 and Smooth L1 loss. Training starts at 64 transitions and performs one gradient update per subsequent decision. The target network is copied every 100 gradient updates. The configured discount γ = 0 makes the regression target the immediate reward. “Neural contextual bandit” accurately describes this use of the DQN architecture.

The exploration probability is **1 − 0.95 × min(n / 25,000, 1)** under the continuous launches' 100,000-test reference schedule. Exploration draws a uniform available arm; exploitation picks the highest predicted score. Seed DQN uses completed programs including warm-up as n, while joint DQN uses previous child tests. With four initial parents, the choice for total program 406 used n = 401 and ε = 0.984762. The reference schedule and effective exploration rate belong next to any neural comparison. [Agent selection and update](stateful-mabfuzz/agent.py) · [Observed joint settings](tables/joint_behavior.csv)

## Joint seed–operator experiment

The parent index is fixed within an arm for the entire campaign. Arm ID equals 12 × parent index + operator index. Variant number counts previous pulls of that pair. Each variant uses a deterministic RNG seed derived from the campaign seed, arm and variant number, so different policies have the same child available at the same position in a pair's stream. A child is generated directly from its starting parent with a single operator across eligible instructions, simulated, and credited before the next decision. Identical binaries from different variants are possible. This preserves exposure to a common set of possible children but policies generally execute different sequences. [Joint runner and dispatch](cva6-joint-arms-chipyard17/joint.py)

| Operator IDs, in archived order | Meaning in the local mutator |
|---|---|
| 0–2: bitflip_1, bitflip_2, bitflip_4 | Flip 1, 2 or 4 eligible instruction bits. |
| 3–4: arith_8, arith_16 | Apply a signed arithmetic perturbation to a selected 8- or 16-bit field. |
| 5: random_8 | Toggle selected data bits using the instruction data mask. |
| 6–7: byte_flip, byte_flip_16 | Flip 8 or 16 eligible bits. |
| 8: random_8_any | Toggle selected bits under the broader mask that preserves the instruction-length bits. |
| 9: delete | Replace the instruction with a NOP. |
| 10: clone | Copy an instruction from the accumulated instruction history. |
| 11: opcode_mut | Perturb eligible opcode/encoding bits. |

The operator labels describe the dispatched transformation. The implementation may change fewer bits than the label suggests, or return the original encoding. For joint UCB, ε-greedy and EXP3, a three-pull zero-local-gain streak resets that pair's learned policy statistics. Parent and campaign coverage persist. A reset therefore does not restore coverage reward for points already seen by that parent. In continuous mode the pair stream stays available and variant indices continue to advance. Joint DQN uses persistent model and replay state and omits that heuristic. All four methods select one pair, and none trains separate seed and mutation heads. [Joint selection logic](cva6-joint-arms-chipyard17/joint.py) · [Bandit adapter](stateful-mabfuzz-chipyard17/run_legacy.py)

## How to describe the statistics and evidence

Use the five campaign seeds as the experimental replicates. For a program-budget comparison, pair policies by campaign seed, read cumulative coverage at the same program count, then report each policy's median plus the five within-seed differences. The median paired difference and the difference of group medians can differ. Use the 2,359-program horizon for the five seed-selection policies and 406 for the four joint policies when retaining every seed. Three traces end early. For time-budget results within each study, use the most recent observation at or before the cutoff. All programs in a seed-study batch can have the same timestamp; the joint trace clock begins after parent warm-up. Report the common three-seed 2,500-program result as a sensitivity analysis with its sample size. [Results and exclusions](REPORT.md) · [Rebuild script](analysis/analyze.py)

The policy and runner snapshots in this packet were captured after the campaigns. Their SHA-256 values establish which files were inspected. The per-run seed hashes, simulator workspaces, logs and recorded parameters provide stronger evidence for what actually ran. The original launches did not record complete source hashes or a separate package lock for each job. The seed-only UCB metadata in the earliest runs predates the explicit policy label; its runner default was UCB. Use “local coverage-only implementation,” “matched port,” or “project extension” as indicated in the mode table when describing fidelity. [Source manifest](methods/source_manifest.csv) · [Raw result manifest](manifest.csv)
