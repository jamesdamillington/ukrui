#!/usr/bin/env bash
# Run targets::tar_make() under /usr/bin/time -v and log wall-clock times.
#
# Usage (from the project root):
#   analysis/run_timed.sh <label> [target_to_invalidate ...]
#   e.g. analysis/run_timed.sh enclosure_uncapped vegetation_enclosure_file
#
# Writes to outputs/logs/ (gitignored, so results stay on the machine):
#   timings.csv                       one row per run, appended
#   <stamp>_<host>_<label>.log        full /usr/bin/time -v and tar_make output
#   <stamp>_<host>_<label>_targets.csv  per-target start, finish, seconds
#                                       for targets built in this run
#   <stamp>_<host>_<label>_threads.csv  per-thread CPU use every 5 s
#                                       (analysis/sample_threads.sh)
# Times are ISO 8601 with a UTC offset, so they line up with temperature
# logs written in local time or UTC.
# RUI_RUN and other environment variables pass through to tar_make().
# TAR_PROJECT picks the targets store (see _targets.yaml). RUI_TARGETS, if
# set, is a comma-separated list of targets to build (with whatever they
# need), e.g. RUI_TARGETS=vegetation_surface_distance_file to time one stage
# of a large run; unset builds everything.
# TMPDIR sets where R, and so terra, writes temporary files. Point it at a
# large disk for runs too big for memory (e.g. TMPDIR=/mnt/storage/tmp on the
# local workstation for England; chunked layers need hundreds of GB).

set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "usage: $0 <label> [target_to_invalidate ...]" >&2
  exit 1
fi
label="$1"
shift
targets_to_invalidate=("$@")

log_dir="outputs/logs"
mkdir -p "$log_dir"
host="$(hostname -s)"
stamp="$(date +%Y-%m-%dT%H%M%S)"
run_log="${log_dir}/${stamp}_${host}_${label}.log"
target_csv="${log_dir}/${stamp}_${host}_${label}_targets.csv"
threads_csv="${log_dir}/${stamp}_${host}_${label}_threads.csv"
timings_csv="${log_dir}/timings.csv"

# CPU frequency cap at run time (kHz -> GHz); records whether the cap was on.
max_freq_ghz="$(awk '{printf "%.2f", $1 / 1e6}' \
  /sys/devices/system/cpu/cpu0/cpufreq/scaling_max_freq 2>/dev/null || echo NA)"
governor="$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null || echo NA)"

# Invalidate before the clock starts, so only the build is timed.
if [[ ${#targets_to_invalidate[@]} -gt 0 ]]; then
  invalidate_args="$(printf '"%s",' "${targets_to_invalidate[@]}")"
  Rscript -e "targets::tar_invalidate(c(${invalidate_args%,}))"
fi

start_iso="$(date --iso-8601=seconds)"
start_epoch="$(date +%s)"

# Keep going on failure so the failed run is still logged.
set +e
# tar_make(names = NULL) builds everything.
names_arg="NULL"
if [[ -n "${RUI_TARGETS:-}" ]]; then
  names_arg="c($(sed 's/[^,][^,]*/"&"/g' <<< "${RUI_TARGETS}"))"
fi
/usr/bin/time -v Rscript -e "targets::tar_make(names = ${names_arg})" > "$run_log" 2>&1 &
make_pid=$!
# Thread sampler follows the run and its child processes, then stops itself.
"$(dirname "$0")/sample_threads.sh" "$make_pid" "$threads_csv" 5 &
sampler_pid=$!
wait "$make_pid"
status=$?
wait "$sampler_pid"
set -e

end_iso="$(date --iso-8601=seconds)"
end_epoch="$(date +%s)"
duration_s=$((end_epoch - start_epoch))

# Peak resident memory of the largest single process in the run (the callr
# R process that builds the targets), reported by /usr/bin/time in kB.
max_rss_gb="$(awk -F': ' '/Maximum resident set size/ {printf "%.2f", $2 / 1048576}' "$run_log")"

# Thread summary: a thread counts as busy in a 5 s sample at >= 50% of one
# CPU. max_busy_threads = most busy at once; mean_busy_threads = average
# over samples; cpus_used = logical CPUs any busy thread ran on.
read -r max_busy mean_busy cpus_used < <(awk -F, '
  NR > 1 && $6 != "NA" {
    samples[$1] = 1
    if ($6 >= 50) { busy[$1]++; total++; cpus[$5] = 1 }
  }
  END {
    n = length(samples); mx = 0
    for (t in busy) if (busy[t] > mx) mx = busy[t]
    list = ""
    for (c in cpus) list = list (list == "" ? "" : " ") c
    printf "%d %.2f %s\n", mx, (n ? total / n : 0), (list == "" ? "none" : list)
  }' "$threads_csv")
# Sort CPU ids numerically and join with ";" so the CSV stays one field.
cpus_used="$(tr ' ' '\n' <<< "$cpus_used" | sort -n | paste -sd ';')"

if [[ ! -f "$timings_csv" ]]; then
  echo "label,host,start,end,duration_s,exit_status,max_rss_gb,max_freq_ghz,governor,run_env,log,max_busy_threads,mean_busy_threads,cpus_used" \
    > "$timings_csv"
fi
echo "${label},${host},${start_iso},${end_iso},${duration_s},${status},${max_rss_gb:-NA},${max_freq_ghz},${governor},${RUI_RUN:-default}${TAR_PROJECT:+/${TAR_PROJECT}},${run_log},${max_busy},${mean_busy},${cpus_used}" \
  >> "$timings_csv"

# Per-target times from targets' metadata: `time` is when a target finished,
# `seconds` its build time, so start = time - seconds. Keep targets that
# finished during this run.
Rscript - "$start_epoch" "$target_csv" <<'EOF'
args <- commandArgs(trailingOnly = TRUE)
run_start <- as.POSIXct(as.numeric(args[1]))
targets::tar_meta(fields = c(time, seconds)) |>
  dplyr::filter(!is.na(time), time >= run_start) |>
  dplyr::mutate(
    finish = format(time, "%Y-%m-%dT%H:%M:%S%z"),
    start = format(time - seconds, "%Y-%m-%dT%H:%M:%S%z")
  ) |>
  dplyr::arrange(time) |>
  dplyr::select(name, start, finish, seconds) |>
  readr::write_csv(args[2])
EOF

echo "${label}: ${duration_s} s, exit ${status}, peak ${max_rss_gb:-NA} GB; see ${timings_csv}"
exit "$status"
