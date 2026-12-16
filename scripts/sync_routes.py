#!/usr/bin/env python3
"""Check the client's routes against the backend contract.

Two checks, both run by default against checked-in snapshots:

1. **Route map** (``scripts/route_map.txt``): every backend
   ``Settings.ROUTE_MAP`` key must exist in the client's ``ROUTES`` with the
   same path. The client may carry extra routes (health, lookup, …).
2. **Operations** (``scripts/openapi_operations.txt``): every non-deprecated
   ``METHOD /path`` in the OpenAPI spec must be called somewhere in the client
   (``"METHOD", ROUTES["key"]`` in ``src/``), and the client must not call a
   deprecated operation.

Usage:
  # Against the checked-in snapshots (CI):
  python scripts/sync_routes.py

  # Against a live monorepo checkout:
  python scripts/sync_routes.py \\
      --backend-config ../cognichem/apps/back-end-api/src/core/config.py \\
      --openapi ../cognichem/packages/api-spec/openapi.v1.json

  # Refresh both snapshots from a monorepo checkout:
  python scripts/sync_routes.py --backend-config <path> --openapi <path> \\
      --write-snapshot
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "cognichem_client"
CLIENT_CONSTANTS = SRC / "constants.py"
ROUTE_SNAPSHOT = ROOT / "scripts" / "route_map.txt"
OPERATIONS_SNAPSHOT = ROOT / "scripts" / "openapi_operations.txt"
API_V1_STR = "/api/v1"
HTTP_METHODS = ("get", "post", "put", "patch", "delete")

# ``"GET", ROUTES["jobs_status"]`` (any whitespace / newlines between).
_CLIENT_CALL = re.compile(
    r'"(GET|POST|PUT|PATCH|DELETE)",\s*ROUTES\["([a-z0-9_]+)"\]', re.MULTILINE
)


def _render(value: ast.expr, prefix_names: dict[str, str]) -> str:
    """Render a string / f-string route value to a path.

    Parameters
    ----------
    value : ast.expr
        Literal or f-string node (implicit concatenation is already merged).
    prefix_names : dict of str to str
        Names substituted inside ``{...}`` (``API_V1_STR`` or the backend's
        ``b``).

    Returns
    -------
    str
        The path.
    """
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return value.value
    if isinstance(value, ast.JoinedStr):
        parts: list[str] = []
        for part in value.values:
            if isinstance(part, ast.Constant):
                parts.append(str(part.value))
            elif (
                isinstance(part, ast.FormattedValue)
                and isinstance(part.value, ast.Name)
                and part.value.id in prefix_names
            ):
                parts.append(prefix_names[part.value.id])
            else:
                raise RuntimeError(f"Unsupported route value: {ast.dump(value)}")
        return "".join(parts)
    raise RuntimeError(f"Unsupported route value: {ast.dump(value)}")


def client_routes() -> dict[str, str]:
    """Return the client's ROUTES as ``{key: path}``."""
    tree = ast.parse(CLIENT_CONSTANTS.read_text())
    for node in tree.body:
        if (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "ROUTES"
            and isinstance(node.value, ast.Dict)
        ):
            routes: dict[str, str] = {}
            for key, value in zip(node.value.keys, node.value.values, strict=True):
                assert isinstance(key, ast.Constant) and isinstance(key.value, str)
                routes[key.value] = _render(value, {"API_V1_STR": API_V1_STR})
            return routes
    raise RuntimeError("ROUTES dict not found in constants.py")


def client_operations(routes: dict[str, str]) -> set[str]:
    """Return every ``METHOD /path`` the client source calls.

    Parameters
    ----------
    routes : dict of str to str
        Client ROUTES.

    Returns
    -------
    set of str
        Operations as ``METHOD /path``.
    """
    ops: set[str] = set()
    for path in SRC.rglob("*.py"):
        for method, key in _CLIENT_CALL.findall(path.read_text()):
            ops.add(f"{method} {routes[key]}")
    return ops


def backend_routes(path: Path) -> dict[str, str]:
    """Parse ``Settings.ROUTE_MAP`` from the backend config source.

    Parameters
    ----------
    path : Path
        ``apps/back-end-api/src/core/config.py``.

    Returns
    -------
    dict of str to str
        ``{key: path}``, or empty when ``ROUTE_MAP`` is not found.
    """
    tree = ast.parse(path.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "ROUTE_MAP":
            for inner in ast.walk(node):
                if isinstance(inner, ast.Return) and isinstance(inner.value, ast.Dict):
                    return {
                        key.value: _render(value, {"b": API_V1_STR})
                        for key, value in zip(
                            inner.value.keys, inner.value.values, strict=True
                        )
                        if isinstance(key, ast.Constant) and isinstance(key.value, str)
                    }
    return {}


def spec_operations(path: Path) -> dict[str, bool]:
    """Read ``{"METHOD /path": deprecated}`` from an OpenAPI document.

    Parameters
    ----------
    path : Path
        ``packages/api-spec/openapi.v1.json``.

    Returns
    -------
    dict of str to bool
        Every operation and whether it is deprecated.
    """
    spec = json.loads(path.read_text())
    return {
        f"{method.upper()} {route}": bool(op.get("deprecated"))
        for route, item in spec["paths"].items()
        for method, op in item.items()
        if method in HTTP_METHODS
    }


def read_route_snapshot() -> dict[str, str]:
    """Read ``route_map.txt`` (``key path`` per line)."""
    routes: dict[str, str] = {}
    for line in ROUTE_SNAPSHOT.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            key, path = line.split(maxsplit=1)
            routes[key] = path
    return routes


def read_operations_snapshot() -> dict[str, bool]:
    """Read ``openapi_operations.txt`` (``METHOD /path [deprecated]``)."""
    ops: dict[str, bool] = {}
    for line in OPERATIONS_SNAPSHOT.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            method, path, *flag = line.split()
            ops[f"{method} {path}"] = flag == ["deprecated"]
    return ops


def check_routes(expected: dict[str, str], client: dict[str, str]) -> bool:
    """Report ROUTE_MAP keys missing from, or different in, the client.

    Parameters
    ----------
    expected : dict of str to str
        Backend ROUTE_MAP.
    client : dict of str to str
        Client ROUTES.

    Returns
    -------
    bool
        ``True`` when every backend key matches.
    """
    missing = sorted(set(expected) - set(client))
    changed = sorted(
        key for key in set(expected) & set(client) if expected[key] != client[key]
    )
    for key in missing:
        print(f"Missing in client ROUTES: {key} {expected[key]}", file=sys.stderr)
    for key in changed:
        print(
            f"Path mismatch for {key}: backend {expected[key]} != client {client[key]}",
            file=sys.stderr,
        )
    if missing or changed:
        return False
    print(
        f"OK: {len(expected)} backend ROUTE_MAP keys match "
        f"({len(set(client) - set(expected))} client-only routes)"
    )
    return True


def check_operations(expected: dict[str, bool], called: set[str]) -> bool:
    """Report spec operations the client lacks, and deprecated ones it calls.

    Parameters
    ----------
    expected : dict of str to bool
        Spec operations and whether each is deprecated.
    called : set of str
        Operations the client calls.

    Returns
    -------
    bool
        ``True`` when every current operation is called and no deprecated
        one is.
    """
    missing = sorted(op for op, dep in expected.items() if not dep and op not in called)
    deprecated = sorted(op for op, dep in expected.items() if dep and op in called)
    unknown = sorted(called - set(expected))
    for op in missing:
        print(f"Operation not called by the client: {op}", file=sys.stderr)
    for op in deprecated:
        print(f"Client calls a deprecated operation: {op}", file=sys.stderr)
    for op in unknown:
        print(f"Client calls an operation the spec lacks: {op}", file=sys.stderr)
    if missing or deprecated or unknown:
        return False
    current = sum(1 for dep in expected.values() if not dep)
    print(
        f"OK: client calls all {current} current spec operations "
        f"(skips {len(expected) - current} deprecated)"
    )
    return True


def _sort_key(op: str) -> tuple[str, str]:
    """Order operations by path, then method."""
    method, path = op.split(" ", 1)
    return path, method


def main() -> int:
    """Run the drift checks and return a process exit code."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--backend-config",
        type=Path,
        help="Path to cognichem apps/back-end-api/src/core/config.py",
    )
    parser.add_argument(
        "--openapi",
        type=Path,
        help="Path to cognichem packages/api-spec/openapi.v1.json",
    )
    parser.add_argument(
        "--write-snapshot",
        action="store_true",
        help="Write the snapshots from --backend-config / --openapi",
    )
    args = parser.parse_args()

    if args.write_snapshot and not (args.backend_config or args.openapi):
        print(
            "--write-snapshot needs --backend-config and/or --openapi",
            file=sys.stderr,
        )
        return 1

    expected_routes = (
        backend_routes(args.backend_config)
        if args.backend_config
        else read_route_snapshot()
    )
    if not expected_routes:
        print("Failed to parse backend ROUTE_MAP", file=sys.stderr)
        return 1
    expected_ops = (
        spec_operations(args.openapi) if args.openapi else read_operations_snapshot()
    )

    if args.write_snapshot:
        if args.backend_config:
            lines = ["# Backend Settings.ROUTE_MAP: key path"]
            lines += [f"{key} {path}" for key, path in expected_routes.items()]
            ROUTE_SNAPSHOT.write_text("\n".join(lines) + "\n")
            print(f"Wrote {ROUTE_SNAPSHOT} ({len(expected_routes)} routes)")
        if args.openapi:
            lines = ["# OpenAPI operations: METHOD path [deprecated]"]
            lines += [
                f"{op} deprecated" if expected_ops[op] else op
                for op in sorted(expected_ops, key=_sort_key)
            ]
            OPERATIONS_SNAPSHOT.write_text("\n".join(lines) + "\n")
            print(f"Wrote {OPERATIONS_SNAPSHOT} ({len(expected_ops)} operations)")
        return 0

    routes = client_routes()
    ok = check_routes(expected_routes, routes)
    ok = check_operations(expected_ops, client_operations(routes)) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
