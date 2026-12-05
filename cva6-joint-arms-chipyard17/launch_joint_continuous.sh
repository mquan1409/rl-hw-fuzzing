#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")" && pwd)
policy=${1:?missing joint policy}
case "$policy" in ucb|epsilon-greedy|exp3|dqn) ;; *) exit 2 ;; esac
python=${CAMPAIGN_PYTHON:-"$root/../.venv/bin/python"}
matched="$root/../cva6-matched-chipyard17"
source "$matched/legacy/benchmarks/chipyard_v1_7_1/env.sh"
seeds=(42 43 44 45 46)
[[ -x "$python" ]]
for seed in "${seeds[@]}"; do
    [[ -r "$matched/corpora/seed-$seed/seeds.json" ]] || { echo "Missing corpus for seed $seed" >&2; exit 1; }
done
mkdir -p "$root/results"
group=$(mktemp -d "$root/results/continuous-$policy.XXXXXXXX")
printf 'Campaign results: %s\n' "$group"
pids=()
stopping=0
request_stop() {
    stopping=$1
    for pid in "${pids[@]}"; do kill -TERM "$pid" 2>/dev/null || true; done
}
trap 'request_stop 130' INT
trap 'request_stop 143' TERM
for seed in "${seeds[@]}"; do
    (( stopping == 0 )) || break
    setsid "$python" -B "$root/joint.py" --continuous --policy "$policy" --seed "$seed" \
        --output "$group/seed-$seed" >"$group/seed-$seed.log" 2>&1 &
    pids+=("$!")
    if (( stopping )); then request_stop "$stopping"; fi
done
printf 'Seeds 42–46. Ctrl+C finishes current tests and closes the traces.\n'
failed=0
for i in "${!pids[@]}"; do
    pid=${pids[i]}
    if ! wait "$pid"; then
        if (( stopping )); then
            wait "$pid" 2>/dev/null || true
        else
            printf 'Seed %s stopped with an error. See %s/seed-%s.log\n' "${seeds[i]}" "$group" "${seeds[i]}" >&2
            failed=1
        fi
    fi
done
(( stopping == 0 )) || exit "$stopping"
exit "$failed"
