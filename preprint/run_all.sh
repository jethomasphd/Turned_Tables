#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
#  Rebuild the Tables Turned preprint.
#
#    ./run_all.sh            ANALYSIS (default; free; no model calls)
#                            Recompute every number and figure from the frozen data in
#                            data/, then typeset Tables_Turned_preprint.pdf. Output matches
#                            the published paper.
#
#    ./run_all.sh full       FULL: re-run the evaluation study and its audit against live
#                            services (PubMed, the model, web search), then rebuild.
#                            Routes model calls through a Tables Turned Worker
#                            (TT_WORKER_URL; defaults to the production Worker) or, if set,
#                            ANTHROPIC_API_KEY. About 2,000 calls; throttled to the Worker's
#                            15 per minute (≈2.5 h). Live systems change, so new numbers will
#                            differ from the paper; the text updates itself from metrics.
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail
cd "$(dirname "$0")"
MODE="${1:-analysis}"

echo "▸ dependencies"
python3 -m pip install -q -r requirements.txt

if [[ "$MODE" == "full" ]]; then
  echo "▸ evaluation: 50 TREC 2021 questions × 3 architectures"
  rm -rf data/eval/tt data/eval/chat data/eval/web data/eval/audit
  python3 scripts/eval_run.py --workers 9
  echo "▸ audit (blinded judge + deterministic checks)"
  python3 scripts/eval_audit.py --workers 6
  echo "▸ interface replay for Figure 2"
  python3 scripts/fig2_interface.py
fi

echo "▸ pilot metrics (frozen September 2026 data)"
python3 scripts/pilot_analyze.py >/dev/null
echo "▸ evaluation metrics + Figures 3–4"
python3 scripts/eval_analyze.py
echo "▸ Figure 1"
python3 scripts/fig1_architecture.py
echo "▸ typesetting (pandoc + headless Chromium)"
python3 paper/build.py
echo "✓ done"
