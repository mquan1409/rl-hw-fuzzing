# Preparing the Chipyard 1.7.1 CVA6 simulator

The reference runs used a prebuilt VCS simulator and dummy ELF supplied by the lab. If you have that template, set `VCS_TEMPLATE` to its absolute directory and load the corresponding RISC-V toolchain and VCS environment. The original ELF and VCS build products are external inputs. The historical compiler/runtime banner is V-2023.12-SP2-2_Full64 and the archived Python environment used Python 3.11, CPU PyTorch and NumPy. [Environment record](../methods/environment.json)

## Build on a licensed Linux machine

The following recipe starts from a fresh Chipyard 1.7.1 checkout. The experiment archive contains the coverage hierarchy, compile flags and CVA6 preprocessor Makefile. It lacks an exact run-time RTL commit record and the original dummy ELF source, so a rebuild must be validated against the recorded coverage universe. Install your site's VCS tool and license environment, the release's JDK/Scala build dependencies, and the Chipyard system prerequisites first. [Chipyard 1.7.1 setup](https://chipyard.readthedocs.io/en/1.7.1/Chipyard-Basics/Initial-Repo-Setup.html) · [VCS simulation guide](https://chipyard.readthedocs.io/en/1.7.1/Simulation/Software-RTL-Simulation.html)

From the artifact root:

```bash
export ARTIFACT_ROOT="$PWD"
mkdir -p build
git clone --branch 1.7.1 https://github.com/ucb-bar/chipyard.git build/chipyard
cd build/chipyard
./scripts/init-submodules-no-riscv-tools.sh
./scripts/build-toolchains.sh riscv-tools
source env.sh
command -v vcs
command -v riscv64-unknown-elf-gcc
```

Use the dedicated build checkout created above. Install the provided CVA6 preprocessing recipe in the CVA6 wrapper and use the study's VCS flags and coverage hierarchy in the build. Chipyard's VCS simulator Makefile includes the top-level `vcs.mk`.

```bash
export THEHUZZ_ROOT="$ARTIFACT_ROOT/cva6-matched-chipyard17/legacy"
cfg="$THEHUZZ_ROOT/benchmarks/cva6"
wrapper_dir=$(dirname "$(find generators/cva6 -type f -name CVA6CoreBlackbox.sv -print -quit)")
test -f "$wrapper_dir/CVA6CoreBlackbox.sv" && cp "$cfg/Makefile" "$wrapper_dir/Makefile"
sed 's|benchmarks/chipyard_v1_7_1/cva6.config|benchmarks/cva6/cva6.config|' "$cfg/vcs.mk" > vcs.mk
make -C sims/vcs CONFIG=CVA6Config
```

The run wrapper expects a compact template containing `simv-chipyard-CVA6Config`, its `.daidir` and coverage `.vdb`, and a compatible HTIF `dummy.riscv` ELF. The test program itself is supplied as a memory image. Use the matching lab ELF for the closest comparison. For a new build without that file, the supplied minimal HTIF program can serve as a replacement. From the Chipyard checkout with its environment active:

```bash
export DUMMY_RISCV="$ARTIFACT_ROOT/build/dummy.riscv"
riscv64-unknown-elf-gcc -specs=htif.specs -o "$DUMMY_RISCV" "$ARTIFACT_ROOT/docs/dummy.c"
riscv64-unknown-elf-readelf -s "$DUMMY_RISCV" | grep -E ' (tohost|fromhost)$'
```

The replacement ELF was cross-compiled and its entry point and HTIF symbols verified. Its layout differs from the historical ELF. With a replacement, compare NOP and initial seed coverage as well as the universe before interpreting live measurements. To use the original ELF instead, set `DUMMY_RISCV` to its absolute path. Stage the template:

```bash
: "${DUMMY_RISCV:?set to the absolute path of a compatible dummy.riscv}"
export VCS_TEMPLATE="$ARTIFACT_ROOT/build/vcs-template"
mkdir -p "$VCS_TEMPLATE"
cp -a sims/vcs/simv-chipyard-CVA6Config{,.daidir,.vdb} "$VCS_TEMPLATE/"
cp "$DUMMY_RISCV" "$VCS_TEMPLATE/dummy.riscv"
cd "$ARTIFACT_ROOT"
sha256sum "$VCS_TEMPLATE/simv-chipyard-CVA6Config" "$VCS_TEMPLATE/dummy.riscv"
```

The reference hashes are `71d22aee42ed0573feb9e3e31a45ae9876e5dcf7ce1713ba1ee056e8c40e7e61` (simulator) and `979974235a3ae1f3e6c4cbe5032561df6bc60b8472209528042df414f54cc4d8` (dummy ELF). A newly compiled executable can differ. Compare the measured universe after the README smoke run: 6,183 line, 11,147 branch, 44,943 condition, 199 FSM and 335,978 toggle points. The archived run data and figure can be reproduced directly even when the licensed toolchain is unavailable.
