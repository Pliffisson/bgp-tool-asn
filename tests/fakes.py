"""Offline stand-ins for the external sources used by asn_toolkit."""

from __future__ import annotations

import json
import os
import urllib.parse
from typing import Any

import asn_toolkit as toolkit

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")


def fixture_text(name: str) -> str:
    with open(os.path.join(FIXTURES, name), "r", encoding="utf-8") as file:
        return file.read()


def fixture_json(name: str) -> Any:
    return json.loads(fixture_text(name))


class FakeSources:
    """Routes fetch_json / fetch_text / whois_query calls to fixtures by URL."""

    def __init__(self, json_routes: dict[str, Any] | None = None, text_routes: dict[str, str] | None = None,
                 whois: str = "") -> None:
        self.json_routes = json_routes or {}
        self.text_routes = text_routes or {}
        self.whois = whois
        self.urls: list[str] = []

    def fetch_json(self, url: str, timeout: float) -> toolkit.HttpResult:
        self.urls.append(url)
        path = urllib.parse.urlsplit(url).path
        for key, data in self.json_routes.items():
            if key in path:
                if isinstance(data, Exception):
                    raise data
                return toolkit.HttpResult(url=url, data=data)
        raise toolkit.ToolError(f"HTTP 404 ao consultar {url}")

    def fetch_text(self, url: str, timeout: float) -> str:
        self.urls.append(url)
        for key, text in self.text_routes.items():
            if key in url:
                return text
        raise toolkit.ToolError(f"HTTP 404 ao consultar {url}")

    def irr_graphql(self, query: str, timeout: float) -> dict[str, Any]:
        """Consulta de route/route6 por prefixo: devolve o texto RPSL de `whois` no formato do GraphQL."""
        self.urls.append(f"irr://{query}")
        if "rpslObjects(objectClass:" not in query or "ipExact" not in query:
            raise toolkit.ToolError("FakeSources: consulta IRR sem fixture")
        objects = []
        for block in self.whois.split("\n\n"):
            fields: dict[str, str] = {}
            for line in block.splitlines():
                if ":" in line and not line.startswith("%"):
                    key, value = line.split(":", 1)
                    fields.setdefault(key.strip().lower(), value.strip())
            if "origin" in fields:
                objects.append({"source": fields.get("source", ""), "prefix": fields.get("route") or fields.get("route6"),
                                "asn": int(fields["origin"][2:]), "descr": [fields.get("descr", "")],
                                "mntBy": [fields.get("mnt-by", "")]})
        return {"rpslObjects": objects}

    def whois_query(self, host: str, query: str, timeout: float, port: int = 43) -> str:
        self.urls.append(f"whois://{host}/{query.strip()}")
        return self.whois


def default_sources() -> FakeSources:
    return FakeSources(
        json_routes={
            "/prefix-overview/": fixture_json("prefix_overview.json"),
            "/looking-glass/": fixture_json("looking_glass.json"),
            "/rpki-validation/": fixture_json("rpki_valid.json"),
        },
        text_routes={"ix.br/particip/sp": fixture_text("ixbr_sp.html")},
        whois=fixture_text("radb_route.txt"),
    )


def patch_sources(test_case: Any, sources: FakeSources) -> FakeSources:
    """Patch the network functions for the duration of a unittest test."""
    from unittest import mock

    for name in ("fetch_json", "fetch_text", "whois_query", "irr_graphql"):
        patcher = mock.patch.object(toolkit, name, getattr(sources, name))
        patcher.start()
        test_case.addCleanup(patcher.stop)
    return sources
