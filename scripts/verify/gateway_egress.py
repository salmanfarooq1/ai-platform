"""Verify the applied Kubernetes egress rule using two controlled HTTPS services."""

import os
import shutil
import subprocess
from urllib.parse import urlsplit

_PROBE = """
import sys
import urllib.error
import urllib.request

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
try:
    with opener.open(sys.argv[1], timeout=4) as response:
        sys.exit(0 if response.status == 200 else 3)
except (TimeoutError, urllib.error.URLError, OSError) as error:
    reason = error.reason if isinstance(error, urllib.error.URLError) else error
    sys.exit(42 if isinstance(reason, (TimeoutError, ConnectionRefusedError)) else 43)
"""


def main() -> int:
    names = ("GATEWAY_EGRESS_NAMESPACE", "GATEWAY_EGRESS_POD", "GATEWAY_EGRESS_CONTROL_POD",
             "GATEWAY_EGRESS_ALLOWED_URL", "GATEWAY_EGRESS_DENIED_URL")
    values = [os.getenv(name) for name in names]
    if any(not value for value in values) or not shutil.which("kubectl"):
        print("Egress verification requires kubectl and " + ", ".join(names))
        return 2
    namespace, gateway, control, allowed, denied = values
    if gateway == control or urlsplit(allowed).hostname == urlsplit(denied).hostname:
        print("Egress proof requires distinct pods and destinations")
        return 2
    for raw in (allowed, denied):
        url = urlsplit(raw)
        if url.scheme != "https" or not url.hostname or url.username or url.password or url.query:
            print("Use controlled HTTPS probe URLs without credentials or query parameters")
            return 2

    def observe(pod: str, target: str) -> int:
        result = subprocess.run(
            ["kubectl", "-n", namespace, "exec", pod, "--", "python", "-c", _PROBE, target],
            text=True, capture_output=True, timeout=30, check=False,
        )
        return result.returncode

    expectations = [
        ("control to allowed", control, allowed, 0), ("control to negative destination", control, denied, 0),
        ("gateway to allowed", gateway, allowed, 0), ("gateway to negative destination", gateway, denied, 42),
    ]
    valid = True
    for label, pod, target, expected in expectations:
        code = observe(pod, target)
        print(f"{label} result={code} expected={expected}")
        valid &= code == expected
    return int(not valid)


if __name__ == "__main__":
    raise SystemExit(main())
