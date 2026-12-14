#!/usr/bin/env bash
# Requires a prepared worktree, pinned tools and owned test services. Installs nothing.
set -uo pipefail
set +x
cd "$(dirname "$0")/../../.." || exit 2

P=${POETRY:-poetry}
PACK=planning/sprints/016-gateway-service-and-proxy
mode=${1:---final}
if (( $# > 1 )); then
  echo 'usage: accept.sh [--baseline|--images|--final]' >&2
  exit 2
fi
case "$mode" in
  --baseline) EV=$PACK/evidence/baseline ;;
  --images) EV=$PACK/evidence/images ;;
  --final) EV=$PACK/evidence ;;
  *) echo 'usage: accept.sh [--baseline|--images|--final]' >&2; exit 2 ;;
esac

head=$(git rev-parse --verify HEAD) || exit 2
if [[ ! -f pyproject.toml || ! -f docker-compose.yml ]]; then
  echo 'Run from a complete ai-platform worktree.' >&2
  exit 2
fi
if ! command -v "$P" >/dev/null; then
  echo 'Pinned Poetry is required; set POETRY to its executable if it is not on PATH.' >&2
  exit 2
fi
export POETRY="$P"
mkdir -p "$EV" || exit 2
EV=$(cd "$EV" && pwd) || exit 2
OUT=$EV/checks.txt
: > "$OUT" || exit 2
fails=0

run() {
  local label=$1 rc
  shift
  "$@" > "$EV/accept-$label.log" 2>&1
  rc=$?
  printf '%-18s rc=%s\n' "$label" "$rc" | tee -a "$OUT" || exit 2
  if (( rc != 0 )); then fails=$((fails + 1)); fi
}

no_skips() {
  "$P" run python - "$@" <<'PY'
import sys
import xml.etree.ElementTree as ET

bad = False
for path in sys.argv[1:]:
    cases = list(ET.parse(path).getroot().iter('testcase'))
    skipped = sum(case.find('skipped') is not None for case in cases)
    failed = sum(case.find('failure') is not None or case.find('error') is not None
                 for case in cases)
    print(f'{path}: tests={len(cases)} skipped={skipped} failed={failed}')
    bad |= not cases or skipped > 0 or failed > 0
raise SystemExit(int(bad))
PY
}

image_inventory() {
  local inventory=sbom/checks/images/identities.tsv
  test -s "$inventory" && cp -- "$inventory" "$EV/image-identities.tsv"
}

printf 'Sprint 016 mode=%s base=%s (includes working tree)\n' "$mode" "$head" | tee -a "$OUT" || exit 2
if [[ "$mode" != --images ]]; then
  run preflight bash scripts/preflight.sh
  run ruff "$P" run ruff check api core gateway evidence ports adapters workers sandbox_agent tests scripts/e2e scripts/docs scripts/supply_chain scripts/showcase scripts/ci scripts/verify scripts/bench
  run mypy "$P" run mypy
  run imports "$P" run lint-imports
  run ddl bash scripts/check_no_ddl.sh
  run docs "$P" run python scripts/docs/generate.py --check
  run eval "$P" run python scripts/eval/run_gate.py
  run licences bash scripts/supply_chain/licence_gate.sh
fi

run pins "$P" run python scripts/supply_chain/check_pins.py
run image-scan bash scripts/supply_chain/image_scan.sh
run image-inventory image_inventory

if [[ "$mode" != --images ]]; then
  run unit "$P" run pytest -m unit -q -p no:cacheprovider --junitxml="$EV/unit.xml"
  run unit-no-skips no_skips "$EV/unit.xml"
  run live-tiers "$P" run pytest -m 'integration or e2e' -q -rs -p no:cacheprovider --junitxml="$EV/live-tiers.xml"
  run skip-guard "$P" run python scripts/check_skips.py "$EV/live-tiers.xml"
  run editions bash scripts/ci/edition_smoke.sh
  run ui-tokens npm --prefix ui run tokens:check
  run ui-lint npm --prefix ui run lint
  run ui-types npm --prefix ui run typecheck
  run ui-unit npm --prefix ui test -- --run
  run ui-build npm --prefix ui run build
  run ui-chunks npm --prefix ui run chunk-report
  run ui-copy npm --prefix ui run copy-check
  run browser-all npm --prefix ui run test:e2e
  run chain "$P" run python scripts/bench/decision_path.py --iterations 1000
fi

if [[ "$mode" != --baseline ]]; then
  run ollama bash scripts/verify/ollama.sh
  run ollama-proof rg -Fx 'PASS: ollama-lock-check exited successfully' "$EV/accept-ollama.log"
  run seaweedfs bash scripts/verify/seaweedfs.sh
  run seaweedfs-proof rg -q '^[1-9][0-9]* passed, .*deselected|^[1-9][0-9]* passed in ' "$EV/accept-seaweedfs.log"
  run seaweedfs-no-skips bash -c 'rc=0; rg -qi "(^SKIP|[0-9]+ skipped)" "$1" || rc=$?; [[ "$rc" == 1 ]]' _ "$EV/accept-seaweedfs.log"
fi

if [[ "$mode" == --final ]]; then
  run feature "$P" run pytest -q -p no:cacheprovider --junitxml="$EV/feature.xml" \
    tests/integration/test_gateway_proxy_identity.py \
    tests/integration/test_gateway_proxy_models.py \
    tests/integration/test_gateway_proxy_mcp.py \
    tests/integration/test_gateway_proxy_console.py \
    tests/contracts/test_mcp_upstream.py
  run feature-no-skips no_skips "$EV/feature.xml"
  run browser npm --prefix ui run test:e2e -- --project=gateway-proxy mcp-registry.spec.ts gateway-proxy.spec.ts
  run live bash scripts/verify/gateway_proxy.sh smoke
  run egress bash scripts/verify/gateway_proxy.sh egress
  run load bash scripts/verify/gateway_proxy.sh load
  run release bash scripts/verify/gateway_proxy.sh release
fi

printf 'failures: %s\n' "$fails" | tee -a "$OUT" || exit 2
if (( fails != 0 )); then exit 1; fi
