"""Record local API method/template outcomes from passing functional tests.

Use with explicit safe fixture test names and a disposable data directory.
No instance, tokens, URLs, request data, or response bodies are recorded.
"""
import argparse
import json
import os
import socket
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import routing
from fastapi.routing import APIRoute

_METHODS = frozenset({"get", "put", "post", "delete", "options", "head", "patch", "trace"})


def inventory():
    from app.main import create_app

    def schemas(demo, circulation):
        with patch.dict(os.environ, {"ENABLE_DEMO_RESERVATIONS": demo, "ENABLE_CIRCULATION": circulation}):
            app = create_app(testing=True)
            rows = {}
            for path, methods in app.openapi()["paths"].items():
                for method, description in methods.items():
                    if method in _METHODS:
                        rows[(method.upper(), path)] = (
                            description.get("operationId", ""), description.get("tags", [])
                        )
            for route in app.routes:
                if isinstance(route, APIRoute) and not route.include_in_schema:
                    for method in route.methods:
                        rows[(method, route.path_format)] = (route.name, ["hidden"])
            return rows

    default = schemas("false", "true")
    without_features = schemas("false", "false")
    all_registered = schemas("true", "true")
    return [
        {"method": key[0], "path": key[1], "operation": operation, "tags": tags,
         "feature": "demo" if key not in default else "circulation" if key not in without_features else "base"}
        for key, (operation, tags) in sorted(all_registered.items())
    ]


class Probe:
    def __init__(self):
        self.node = None
        self.responses = defaultdict(set)

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_protocol(self, item, nextitem):
        self.node = item.nodeid
        try:
            return (yield)
        finally:
            self.node = None

    def pytest_runtest_logreport(self, report):
        if report.when == "call" and report.passed:
            self.passed.add(report.nodeid)

    def run(self, args):
        self.passed = set()
        original = APIRoute.handle
        connect = socket.socket.connect
        connect_ex = socket.socket.connect_ex
        getaddrinfo = socket.getaddrinfo
        loopback = {"localhost", "127.0.0.1", "::1", None}

        # In this runner external network is a test failure, not a remote probe.
        def local_address(address):
            if isinstance(address, tuple) and address[0] not in loopback:
                raise OSError("Network outside loopback is blocked by API test runner")
            return address

        def local_connect(sock, address):
            return connect(sock, local_address(address))

        def local_connect_ex(sock, address):
            return connect_ex(sock, local_address(address))

        def local_getaddrinfo(host, *args, **kwargs):
            if host not in loopback:
                raise OSError("DNS outside loopback is blocked by API test runner")
            return getaddrinfo(host, *args, **kwargs)

        async def handle(route, scope, receive, send):
            node = self.node
            method = scope.get("method")
            # FastAPI's deferred router includes preserve the original route object.
            lookup = getattr(routing, "_get_scope_effective_route_context", None)
            context = lookup(scope) if lookup else None
            path_format = context.path_format if context is not None else route.path_format
            key = (method, path_format)

            async def collect(message):
                if node and method in route.methods and message["type"] == "http.response.start":
                    self.responses[key].add((node, message["status"]))
                await send(message)

            return await original(route, scope, receive, collect)

        with (patch.object(APIRoute, "handle", handle), patch.object(socket.socket, "connect", local_connect),
              patch.object(socket.socket, "connect_ex", local_connect_ex),
              patch.object(socket, "getaddrinfo", local_getaddrinfo)):
            return pytest.main(args, plugins=[self])

    def report(self, routes):
        for row in routes:
            events = self.responses[(row["method"], row["path"])]
            events = sorted((n, s) for n, s in events if n in self.passed)
            row["passed_responses"] = [{"test": n, "status": s} for n, s in events]
            row["observed_success"] = any(200 <= status < 400 for _, status in events)
        return routes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("tests", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not args.tests:
        parser.error("Provide explicit pytest arguments after --")
    routes = inventory()
    probe = Probe()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    code = probe.run(args.tests[1:] if args.tests[:1] == ["--"] else args.tests)
    args.out.write_text(json.dumps(
        {"route_count": len(routes), "passed_tests": len(probe.passed), "pytest_exit": int(code),
         "routes": probe.report(routes)}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{sum(row['observed_success'] for row in routes)}/{len(routes)} registered operations observed at 2xx/3xx in passed tests")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
