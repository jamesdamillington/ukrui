#!/usr/bin/env bash
# Sample per-thread CPU use of a process and all its descendants from /proc
# (no sysstat needed).
#
# Usage: analysis/sample_threads.sh <root_pid> <out_csv> [interval_s]
# Runs until root_pid exits. Writes one row per thread per interval:
#   time      ISO 8601 with UTC offset (matches run_timed.sh)
#   pid, tid  process and thread ids
#   comm      process name (R, Rscript, sh, ...)
#   cpu       logical CPU the thread last ran on. On the local workstation
#             CPUs 0-13 and 28-41 are socket 0, 14-27 and 42-55 socket 1; n and n + 28
#             are hyperthreads of one core.
#   cpu_pct   CPU time used in the interval as % of one CPU (100 = one
#             thread fully busy); NA the first time a thread is seen.

set -u

root_pid="$1"
out_csv="$2"
interval="${3:-5}"
hz="$(getconf CLK_TCK)"

# All descendants of a pid (depth first), including the pid itself.
descendants() {
  local p="$1"
  echo "$p"
  for child in $(ps -o pid= --ppid "$p" 2>/dev/null); do
    descendants "$child"
  done
}

declare -A prev_ticks
prev_time="$EPOCHREALTIME"

echo "time,pid,tid,comm,cpu,cpu_pct" > "$out_csv"

while kill -0 "$root_pid" 2>/dev/null; do
  sleep "$interval"
  now_time="$EPOCHREALTIME"
  stamp="$(date --iso-8601=seconds)"
  elapsed="$(awk -v a="$prev_time" -v b="$now_time" 'BEGIN {print b - a}')"
  prev_time="$now_time"

  for pid in $(descendants "$root_pid"); do
    comm="$(cat "/proc/${pid}/comm" 2>/dev/null)" || continue
    for stat_file in /proc/"${pid}"/task/*/stat; do
      line="$(cat "$stat_file" 2>/dev/null)" || continue
      tid="${line%% *}"
      # Drop "pid (comm) " so a comm containing spaces cannot shift fields;
      # f[0] is then stat field 3 (state), so field n is f[n - 3].
      read -r -a f <<< "${line##*) }"
      ticks=$(( f[11] + f[12] ))   # utime + stime (fields 14, 15)
      cpu="${f[36]}"               # processor (field 39)
      if [[ -n "${prev_ticks[$tid]:-}" ]]; then
        pct="$(awk -v d=$(( ticks - prev_ticks[$tid] )) -v hz="$hz" -v e="$elapsed" \
          'BEGIN {printf "%.1f", 100 * d / hz / e}')"
      else
        pct="NA"
      fi
      prev_ticks[$tid]="$ticks"
      echo "${stamp},${pid},${tid},${comm},${cpu},${pct}" >> "$out_csv"
    done
  done
done
