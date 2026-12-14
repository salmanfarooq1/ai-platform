"""Render the Gateway Kubernetes egress policy from reviewed destination addresses.

Use selectors matching same-namespace backing services. Include explicit IPv4 and
IPv6 HTTPS addresses for JWKS and hosted model endpoints. With no destinations,
only selected services and cluster DNS are reachable.
"""

import argparse
import json
from ipaddress import ip_address
from typing import Any


def network_policy(namespace: str, addresses: list[str], *, local_models: bool = False) -> dict[str, Any]:
    egress: list[dict[str, Any]] = [
        {"to": [{"podSelector": {"matchLabels": {"app.kubernetes.io/name": service}}}],
         "ports": [{"protocol": "TCP", "port": port}]}
        for service, port in (("postgres", 5432), ("valkey", 6379))
    ]
    egress.append({
        "to": [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
                "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}}}],
        "ports": [{"protocol": protocol, "port": 53} for protocol in ("TCP", "UDP")],
    })
    if local_models:
        egress.append({"to": [{"podSelector": {"matchLabels": {"app.kubernetes.io/name": "ollama"}}}],
                       "ports": [{"protocol": "TCP", "port": 11434}]})
    https = set()
    for value in addresses:
        address = ip_address(value)
        if not address.is_global or address.is_multicast or address.is_reserved:
            raise ValueError("HTTPS egress destinations must be public unicast addresses")
        https.add(f"{address}/{address.max_prefixlen}")
    if https:
        egress.append({"to": [{"ipBlock": {"cidr": cidr}} for cidr in sorted(https)],
                       "ports": [{"protocol": "TCP", "port": 443}]})
    return {
        "apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
        "metadata": {"name": "governed-agent-gateway-egress", "namespace": namespace},
        "spec": {
            "podSelector": {"matchLabels": {"app.kubernetes.io/name": "governed-agent-gateway"}},
            "policyTypes": ["Egress"], "egress": egress,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--namespace", required=True)
    parser.add_argument("--https-address", action="append", default=[])
    parser.add_argument("--local-models", action="store_true")
    args = parser.parse_args()
    try:
        policy = network_policy(args.namespace, args.https_address, local_models=args.local_models)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(policy, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
