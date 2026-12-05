#!/usr/bin/env bash
# Launch one mode for paired seed corpora.
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
mode=$1
kind=${2:-bounded}
python=${CAMPAIGN_PYTHON:-"$root/../.venv/bin/python"}
workers=${CAMPAIGN_WORKERS:-1}
tests=${CAMPAIGN_TESTS:-100000}
seconds=${CAMPAIGN_SECONDS:-21600}
label=$mode
policy_options=()
if [[ "$mode" == mabfuzz ]]; then
    case "${MAB_POLICY:-ucb}" in
        ucb) ;;
        epsilon-greedy|exp3)
            label="mabfuzz-$MAB_POLICY"
            policy_options=(--mab-policy "$MAB_POLICY")
            ;;
        *) echo "MAB_POLICY must be ucb, epsilon-greedy, or exp3" >&2; exit 1 ;;
    esac
fi
if [[ "$kind" == continuous ]]; then
    seeds=(42 43 44 45 46)
    budget=(--continuous --tests "$tests")
    log_prefix="continuous-$label"
else
    seeds=(42 43 44)
    budget=(--seconds "$seconds" --tests "$tests")
    log_prefix="launcher-$label"
fi
pids=()

if [[ ! -x "$python" ]]; then
    printf 'Python interpreter unavailable: %s\n' "$python" >&2
    exit 1
fi
if [[ ! "$workers" =~ ^[1-4]$ || ! "$seconds" =~ ^[1-9][0-9]*$ ||
      ! "$tests" =~ ^[1-9][0-9]*$ ]] || (( tests < 4 )); then
    printf 'Use 1–4 workers, at least four tests, and a positive time limit.\n' >&2
    exit 1
fi

source "$root/legacy/benchmarks/chipyard_v1_7_1/env.sh"
mkdir -p "$root/corpora" "$root/results"
log_dir=$(mktemp -d "$root/results/$log_prefix.XXXXXXXX")
run_id=${log_dir##*.}
if [[ "$kind" == continuous ]]; then
    run_id="continuous-$run_id"
fi
printf 'Launcher logs: %s\n' "$log_dir"

stop_campaigns() {
    local status=$1 pid
    trap '' INT TERM
    if [[ "$kind" == continuous ]]; then
        printf '\nStopping after current batches finish.\n'
    fi
    for pid in "${pids[@]}"; do
        if [[ "$kind" == continuous ]]; then
            kill -TERM "$pid" 2>/dev/null || true
        else
            kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
        fi
    done
    wait || true
    exit "$status"
}
trap 'stop_campaigns 130' INT
trap 'stop_campaigns 143' TERM

for seed in "${seeds[@]}"; do
    # All mode launchers share these locks so simultaneous preparation is safe.
    flock "$root/corpora/.prepare-$seed.lock" "$python" -B "$root/matched.py" \
        prepare --seed "$seed" --count 4 --workers "$workers"
done

if [[ "$kind" == continuous ]]; then
    printf 'Mode %s | seeds %s | press Ctrl+C to stop\n' "$label" "${seeds[*]}"
else
    printf 'Mode %s | seeds %s | %s seconds per campaign\n' "$label" "${seeds[*]}" "$seconds"
fi
for seed in "${seeds[@]}"; do
    setsid "$python" -B "$root/matched.py" run --mode "$mode" "${policy_options[@]}" --seed "$seed" \
        --workers "$workers" "${budget[@]}" \
        --gamma 0.0 --id "$run_id" >"$log_dir/seed-$seed.log" 2>&1 &
    pids+=("$!")
    printf 'Seed %s results: %s/results/%s-seed%s-%s\n' "$seed" "$root" "$label" "$seed" "$run_id"
done

failed=0
for i in "${!pids[@]}"; do
    if wait "${pids[i]}"; then
        printf 'Seed %s finished.\n' "${seeds[i]}"
    else
        status=$?
        printf 'Seed %s failed (exit %s). See %s/seed-%s.log\n' \
            "${seeds[i]}" "$status" "$log_dir" "${seeds[i]}" >&2
        failed=1
    fi
done
exit "$failed"
