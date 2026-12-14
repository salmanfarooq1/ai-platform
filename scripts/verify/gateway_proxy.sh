#!/usr/bin/env bash
# Live probes. Run only with owned test services and controlled fixtures.
set -euo pipefail
cd "$(dirname "$0")/../.."
P=${POETRY:-poetry}
case "${1:-}" in
    smoke)
        report=$(mktemp /tmp/gateway-smoke.XXXXXX.xml)
        trap 'rm -f -- "$report"' EXIT
        "$P" run pytest -q -p no:cacheprovider --junitxml="$report"             tests/integration/test_gateway_proxy_identity.py tests/integration/test_gateway_proxy_models.py             tests/integration/test_gateway_proxy_mcp.py tests/integration/test_gateway_proxy_console.py             tests/contracts/test_mcp_upstream.py
        ;;
    release)
        report=$(mktemp /tmp/gateway-release.XXXXXX.xml)
        trap 'rm -f -- "$report"' EXIT
        "$P" run pytest -q -p no:cacheprovider --junitxml="$report"             tests/integration/test_gateway_proxy_release.py tests/integration/test_migration_0014.py
        ;;
    egress)
        exec "$P" run python scripts/verify/gateway_egress.py
        ;;
    load)
        exec "$P" run python scripts/bench/gateway_proxy.py
        ;;
    *)
        printf '%s\n' "Usage: $0 smoke|egress|load|release" >&2
        exit 2
        ;;
esac
"$P" run python - "$report" <<'PY'
import sys
from xml.etree import ElementTree

cases = list(ElementTree.parse(sys.argv[1]).getroot().iter("testcase"))
skips = sum(case.find("skipped") is not None for case in cases)
print(f"cases={len(cases)} skips={skips}")
raise SystemExit(not cases or skips > 0)
PY
