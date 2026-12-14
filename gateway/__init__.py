"""The gateway: one governance path (`enforce()`) for every model, tool and knowledge-base call.

A top-level package so it can split into its own service later. This module re-exports the public API only.
"""
from gateway.authorization import authorize
from gateway.boundary import BoundaryWidenError, ExecutionBoundary, build_boundary
from gateway.context import build_context
from gateway.enforce import enforce, require
from gateway.estimate import estimate_tokens
from gateway.guardrails import check_output
from gateway.limits import LIMITED_PATHS, record_cost, record_usage
from gateway.policy import (
    SCHEMA_CHECK_SECONDS,
    PolicyDocument,
    PolicyEngine,
    PolicyError,
    PythonPolicyEngine,
    load_active_policy,
    schema_allows,
)
from gateway.reasons import REASONS
from gateway.types import (
    Action,
    ActionKind,
    Decision,
    DependencyUnavailable,
    EnforcementContext,
    GatewayDenied,
    GatewayRefusal,
    GatewayRuntime,
)

__all__ = [
    "Action", "ActionKind", "BoundaryWidenError", "Decision", "DependencyUnavailable", "EnforcementContext",
    "ExecutionBoundary", "GatewayDenied", "GatewayRefusal", "GatewayRuntime", "PolicyDocument", "PolicyEngine", "PolicyError",
    "PythonPolicyEngine", "LIMITED_PATHS", "REASONS", "build_boundary", "build_context", "check_output",
    "SCHEMA_CHECK_SECONDS", "schema_allows", "authorize", "enforce", "estimate_tokens", "load_active_policy", "record_cost", "record_usage", "require",
]
