#!/usr/bin/env bash
# Legacy Chipyard 1.7.1 VCS command with a matched seed and exit status.
set -e
cd -- "$1"
status=0
timeout --kill-after=10s "${MATCHED_SIM_TIMEOUT:-300}s" \
    ./simv-chipyard-CVA6Config +permissive -cm "line+cond+fsm+tgl+branch" \
    +dramsim "+dramsim_ini_dir=$2" "+loadmem=$3" +loadmem_addr=80000000 \
    +max-cycles=1000000 "+ntb_random_seed=${MATCHED_SIM_SEED:-42}" \
    "+vcs+finish+$5" +permissive-off dummy.riscv \
    </dev/null >cva6_sim_terminal.log 2>&1 || status=$?
if (( status != 0 )); then
    printf 'VCS exit %s for %s\n' "$status" "$3" >&2
    if [[ -n "${MATCHED_RESULT_DIR:-}" ]]; then
        failure_log="$MATCHED_RESULT_DIR/vcs-failure-${PWD##*/}-${3##*/}.log"
        cp -- cva6_sim_terminal.log "$failure_log"
        printf 'Saved VCS output to %s\n' "$failure_log" >&2
    fi
    tail -30 cva6_sim_terminal.log >&2
fi
exit "$status"
