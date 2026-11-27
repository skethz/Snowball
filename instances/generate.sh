#!/usr/bin/env bash
# Generate the synthetic instances and check them against SHA256SUMS.
#   complete/K1000.rud, K4000.rud, K8000.rud   complete graphs, uniform +-1 weights, seed 20261127 + N (Table VIII), 0.5 GB
#   precision/{orig,sign,B1,B2,B3,B4}.rud      Gaussian 8-bit couplings on K_2000 and their reductions, seed 20261127 (Table V),
#   precision/meta.json                        0.14 GB; meta.json is also data/table5/meta.json
# About 1 min in total. usage: generate.sh [complete] [precision]   (default: both)
set -euo pipefail
cd "$(dirname "$0")"
want=${*:-complete precision}
for w in $want; do
  case $w in
    complete)
      mkdir -p complete
      for n in 1000 4000 8000; do
        [ -f complete/K$n.rud ] || python3 gen_complete.py $n $((20261127 + n)) complete/K$n.rud
      done ;;
    precision)
      mkdir -p precision
      [ -f precision/meta.json ] || python3 gen_precision.py precision ;;
    *) echo "unknown set $w" >&2; exit 2 ;;
  esac
done
python3 sha256check.py $want
