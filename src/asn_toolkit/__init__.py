#!/usr/bin/env python3
"""
ASN Toolkit: helper for BGP/IRR visibility checks.

The tool intentionally uses only the Python standard library so it can run in
NOC jump hosts without a dependency install step.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import ipaddress
import json
import os
import re
import socket
import sys
import textwrap
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any, Iterable


CYAN = "\033[96m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
DIM = "\033[2m"
BOLD = "\033[1m"
RESET = "\033[0m"
CACHE_TTL = 0
CACHE_DIR = ".asn-toolkit-cache"


@dataclass(frozen=True)
class HttpResult:
    url: str
    data: Any


@dataclass(frozen=True)
class PathCheck:
    as_path: str
    origin: str
    upstream: str
    visibility: int
    status: str
    suggestion: str


class ToolError(Exception):
    """Expected runtime error shown without a traceback."""


class FirstCellParser(HTMLParser):
    """Collect the text of the first <td>/<th> of every table row."""

    def __init__(self) -> None:
        super().__init__()
        self.first_cells: list[str] = []
        self._cell_index = -1
        self._in_first_cell = False
        self._buffer: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self._close_first_cell()
            self._cell_index = -1
        elif tag in {"td", "th"}:
            self._close_first_cell()
            self._cell_index += 1
            self._in_first_cell = self._cell_index == 0

    def handle_endtag(self, tag: str) -> None:
        if tag in {"td", "th", "tr", "table"}:
            self._close_first_cell()

    def handle_data(self, data: str) -> None:
        if self._in_first_cell:
            self._buffer.append(data)

    def close(self) -> None:
        super().close()
        self._close_first_cell()

    def _close_first_cell(self) -> None:
        if self._in_first_cell:
            self.first_cells.append("".join(self._buffer).strip())
        self._in_first_cell = False
        self._buffer = []


def color(text: str, code: str, enabled: bool) -> str:
    return f"{code}{text}{RESET}" if enabled else text


def normalize_asn(value: str | int) -> str:
    raw = str(value).strip().upper()
    if raw.startswith("AS"):
        raw = raw[2:]
    if not raw.isdigit():
        raise ToolError(f"ASN invalido: {value}")
    return f"AS{int(raw)}"


def parse_as_path(value: str) -> list[str]:
    return [normalize_asn(match) for match in re.findall(r"(?:AS)?\d+", value)]


def cache_path(url: str) -> str:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
    return os.path.join(CACHE_DIR, f"{digest}.json")


def read_cache(url: str) -> str | None:
    if CACHE_TTL <= 0:
        return None
    path = cache_path(url)
    try:
        with open(path, "r", encoding="utf-8") as file:
            cached = json.load(file)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return None
    timestamp = float(cached.get("timestamp", 0))
    if time.time() - timestamp > CACHE_TTL:
        return None
    payload = cached.get("payload")
    return payload if isinstance(payload, str) else None


def write_cache(url: str, payload: str) -> None:
    if CACHE_TTL <= 0:
        return
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(cache_path(url), "w", encoding="utf-8") as file:
            json.dump({"timestamp": time.time(), "url": url, "payload": payload}, file)
    except OSError:
        return


def fetch_json(url: str, timeout: float) -> HttpResult:
    cached_payload = read_cache(url)
    if cached_payload is not None:
        try:
            return HttpResult(url=url, data=json.loads(cached_payload))
        except json.JSONDecodeError:
            pass

    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "asn-toolkit/1.0 (+https://github.com/local/asn-toolkit)",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            payload = response.read().decode(charset, "replace")
    except urllib.error.HTTPError as exc:
        raise ToolError(f"HTTP {exc.code} ao consultar {url}") from exc
    except urllib.error.URLError as exc:
        raise ToolError(f"Falha de rede ao consultar {url}: {exc.reason}") from exc
    except TimeoutError as exc:
        raise ToolError(f"Timeout ao consultar {url}") from exc

    try:
        write_cache(url, payload)
        return HttpResult(url=url, data=json.loads(payload))
    except json.JSONDecodeError as exc:
        raise ToolError(f"Resposta JSON invalida em {url}") from exc


def fetch_text(url: str, timeout: float) -> str:
    cached_payload = read_cache(url)
    if cached_payload is not None:
        return cached_payload

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "asn-toolkit/1.0 (+https://github.com/local/asn-toolkit)",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            payload = response.read().decode(charset, "replace")
            write_cache(url, payload)
            return payload
    except urllib.error.HTTPError as exc:
        raise ToolError(f"HTTP {exc.code} ao consultar {url}") from exc
    except urllib.error.URLError as exc:
        raise ToolError(f"Falha de rede ao consultar {url}: {exc.reason}") from exc
    except TimeoutError as exc:
        raise ToolError(f"Timeout ao consultar {url}") from exc


def ripe_url(endpoint: str, resource: str) -> str:
    return (
        "https://stat.ripe.net/data/"
        + endpoint
        + "/data.json?"
        + urllib.parse.urlencode({"resource": resource})
    )


def get_prefix_overview(prefix: str, timeout: float) -> dict[str, Any]:
    result = fetch_json(ripe_url("prefix-overview", prefix), timeout)
    return result.data.get("data", {})


def get_looking_glass(resource: str, timeout: float) -> dict[str, Any]:
    result = fetch_json(ripe_url("looking-glass", resource), timeout)
    return result.data.get("data", {})


def get_announced_prefixes(asn: str, timeout: float) -> list[str]:
    result = fetch_json(ripe_url("announced-prefixes", asn), timeout)
    prefixes = result.data.get("data", {}).get("prefixes", [])
    return sorted({item.get("prefix") for item in prefixes if item.get("prefix")})


def get_routing_status(prefix: str, timeout: float) -> dict[str, Any]:
    result = fetch_json(ripe_url("routing-status", prefix), timeout)
    return result.data.get("data", {})


def get_rpki_validation(prefix: str, origin: str | None, timeout: float) -> dict[str, Any]:
    if not origin:
        return {"status": "unknown", "reason": "origin ausente"}
    url = (
        "https://stat.ripe.net/data/rpki-validation/data.json?"
        + urllib.parse.urlencode({"resource": origin, "prefix": prefix})
    )
    try:
        data = fetch_json(url, timeout).data.get("data", {})
    except ToolError as exc:
        return {"status": "unknown", "reason": str(exc)}
    status = data.get("status") or data.get("validating_roas", {}).get("status") or "unknown"
    return {"status": str(status).lower(), "raw": data}


WHOIS_MAX_BYTES = 4 * 1024 * 1024


def whois_query(host: str, query: str, timeout: float, port: int = 43) -> str:
    """Send a WHOIS query and read the response until the server closes it.

    A single recv() may return only part of the answer, so keep reading until
    EOF (or a size cap, to avoid unbounded memory use).
    """
    chunks: list[bytes] = []
    total = 0
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.sendall(query.encode("ascii"))
        sock.shutdown(socket.SHUT_WR)
        while total < WHOIS_MAX_BYTES:
            chunk = sock.recv(65536)
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
    return b"".join(chunks).decode("utf-8", "replace")


def irr_lookup_route(prefix: str, timeout: float) -> dict[str, Any]:
    network = ipaddress.ip_network(prefix, strict=False)
    object_type = "route6" if network.version == 6 else "route"
    query = f"-T {object_type} {prefix}\n"
    try:
        raw = whois_query("whois.radb.net", query, timeout)
    except OSError as exc:
        return {"status": "unknown", "reason": str(exc), "objects": []}

    objects: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for line in raw.splitlines():
        if not line.strip():
            if current:
                objects.append(current)
                current = {}
            continue
        if line.startswith("%") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        value = value.strip()
        if key in {object_type, "origin", "descr", "mnt-by", "source"} and key not in current:
            current[key] = value
    if current:
        objects.append(current)

    origins = sorted({normalize_asn(item["origin"]) for item in objects if item.get("origin")})
    return {"status": "found" if objects else "not_found", "type": object_type, "origins": origins, "objects": objects}


def cymru_lookup_prefix(prefix: str, timeout: float) -> list[dict[str, str]]:
    network = ipaddress.ip_network(prefix, strict=False)
    ip = str(network.network_address)
    query = f"begin\nverbose\n{ip}\nend\n"
    try:
        raw = whois_query("whois.cymru.com", query, timeout)
    except OSError as exc:
        raise ToolError(f"Falha ao consultar Team Cymru WHOIS: {exc}") from exc

    rows: list[dict[str, str]] = []
    for line in raw.splitlines()[1:]:
        parts = [part.strip() for part in line.split("|")]
        if len(parts) >= 7:
            rows.append(
                {
                    "asn": normalize_asn(parts[0]),
                    "prefix": parts[2],
                    "cc": parts[3],
                    "registry": parts[4],
                    "allocated": parts[5],
                    "name": parts[6],
                }
            )
    return rows


def rdap_lookup(resource: str, timeout: float) -> dict[str, Any]:
    value = resource.strip()
    endpoint = "autnum" if re.fullmatch(r"(?:AS)?\d+", value.upper()) else "ip"
    clean = value.upper().removeprefix("AS") if endpoint == "autnum" else value
    url = f"https://rdap.org/{endpoint}/{urllib.parse.quote(clean)}"
    return fetch_json(url, timeout).data


def peeringdb_net(asn: str, timeout: float) -> dict[str, Any] | None:
    clean = normalize_asn(asn).removeprefix("AS")
    url = "https://www.peeringdb.com/api/net?" + urllib.parse.urlencode({"asn": clean})
    data = fetch_json(url, timeout).data.get("data", [])
    return data[0] if data else None


def peeringdb_ix_lans(net_id: int, timeout: float) -> list[dict[str, Any]]:
    url = "https://www.peeringdb.com/api/netixlan?" + urllib.parse.urlencode({"net_id": net_id})
    return fetch_json(url, timeout).data.get("data", [])


def ix_br_participants(ix_code: str, timeout: float) -> list[str]:
    url = f"https://ix.br/particip/{urllib.parse.quote(ix_code)}"
    page = fetch_text(url, timeout)
    # The participants page lists the ASN as a bare number in the first column
    # of each row (e.g. <td>714</td>); header rows ("ASN", "V4"...) are skipped.
    parser = FirstCellParser()
    parser.feed(page)
    parser.close()
    asns = {normalize_asn(cell) for cell in parser.first_cells if re.fullmatch(r"(?:AS)?\d+", cell, re.I)}
    return sorted(asns, key=lambda asn: int(asn[2:]))


def extract_lg_paths(data: dict[str, Any]) -> list[list[str]]:
    """Return every AS-PATH seen in the looking-glass data, one per observation.

    Duplicates are kept on purpose: each repetition is another collector peer
    seeing the same path, which is what summarize_paths counts as visibility.
    """
    paths: list[list[str]] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                if key in {"as_path", "as-path", "path"} and isinstance(child, (str, list)):
                    if isinstance(child, str):
                        parsed = parse_as_path(child)
                    else:
                        parsed = [normalize_asn(item) for item in child if str(item).strip()]
                    if parsed:
                        paths.append(parsed)
                else:
                    walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(data)
    return paths


def summarize_paths(paths: Iterable[list[str]], expected_origin: str | None) -> list[PathCheck]:
    checks: dict[tuple[str, str, str], PathCheck] = {}
    for path in paths:
        if not path:
            continue
        origin = path[-1]
        upstream = path[-2] if len(path) > 1 else origin
        as_path = " ".join(path)
        key = (as_path, origin, upstream)
        current = checks.get(key)
        visibility = (current.visibility + 1) if current else 1
        expected_ok = not expected_origin or origin == expected_origin
        if expected_ok:
            status = "ORIGIN OK"
            suggestion = "Validar IRR/ROA e politica do upstream"
        else:
            status = "ORIGIN DIFERENTE"
            suggestion = f"Investigar anuncio por {origin}; esperado {expected_origin}"
        checks[key] = PathCheck(as_path, origin, upstream, visibility, status, suggestion)
    return sorted(checks.values(), key=lambda item: (-item.visibility, item.origin, item.upstream))


def terminal_width(default: int = 120) -> int:
    try:
        return os.get_terminal_size().columns
    except OSError:
        return default


def wrap_cell(text: str, width: int) -> list[str]:
    return textwrap.wrap(text, width=width, replace_whitespace=False, break_long_words=False) or [""]


def print_table(headers: list[str], rows: list[list[str]], use_color: bool) -> None:
    if not rows:
        print(color("Nenhum dado encontrado.", YELLOW, use_color))
        return

    max_width = max(80, terminal_width())
    base_widths = [30, 10, 14, 16]
    fixed = [max(base_widths[index], len(headers[index])) for index in range(len(headers) - 1)]
    last_width = max(24, max_width - sum(fixed) - len(headers) * 3 - 2)
    widths = fixed + [last_width]
    line = "+" + "+".join("-" * (width + 2) for width in widths) + "+"

    print(color(line, DIM, use_color))
    print("| " + " | ".join(header.ljust(widths[i]) for i, header in enumerate(headers)) + " |")
    print(color(line, DIM, use_color))
    for row in rows:
        wrapped = [wrap_cell(row[i], widths[i]) for i in range(len(headers))]
        height = max(len(cell) for cell in wrapped)
        for index in range(height):
            values = []
            for column, cell in enumerate(wrapped):
                value = cell[index] if index < len(cell) else ""
                values.append(value.ljust(widths[column]))
            rendered = "| " + " | ".join(values) + " |"
            status_text = row[-1] if row else ""
            if "DIFERENTE" in status_text or "FALHA" in status_text:
                rendered = color(rendered, RED, use_color)
            elif "OK" in status_text:
                rendered = color(rendered, GREEN, use_color)
            print(rendered)
    print(color(line, DIM, use_color))


def print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True))


def load_json_file(path: str) -> dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except FileNotFoundError as exc:
        raise ToolError(f"Arquivo de configuracao nao encontrado: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ToolError(f"JSON invalido em {path}: linha {exc.lineno}, coluna {exc.colno}") from exc
    if not isinstance(data, dict):
        raise ToolError(f"Configuracao precisa ser um objeto JSON: {path}")
    return data


def analyze_prefix(
    prefix_value: str,
    expected_origin_value: str | None,
    ixbr_code: str | None,
    community_value: str | None,
    timeout: float,
    check_irr: bool = True,
) -> dict[str, Any]:
    prefix = str(ipaddress.ip_network(prefix_value, strict=False))
    expected_origin = normalize_asn(expected_origin_value) if expected_origin_value else None
    community = community_value or "65000"

    overview = get_prefix_overview(prefix, timeout)
    origins = [normalize_asn(item["asn"]) for item in overview.get("asns", []) if item.get("asn")]
    inferred_origin = expected_origin or (origins[0] if origins else None)

    lg_data = get_looking_glass(prefix, timeout)
    paths = extract_lg_paths(lg_data)
    checks = summarize_paths(paths, inferred_origin)
    ix_participants = set(ix_br_participants(ixbr_code, timeout)) if ixbr_code else set()
    upstream_visibility = Counter(check.upstream for check in checks for _ in range(check.visibility))
    rpki = get_rpki_validation(prefix, inferred_origin, timeout)
    irr = irr_lookup_route(prefix, timeout) if check_irr else {"status": "skipped", "origins": []}

    alerts: list[str] = []
    if expected_origin and origins and expected_origin not in origins:
        alerts.append(f"origin_ripe_stat_diferente:{','.join(origins)}")
    if any(check.status == "ORIGIN DIFERENTE" for check in checks):
        alerts.append("as_path_com_origin_diferente")
    if rpki["status"] == "invalid":
        alerts.append("rpki_invalid")
    if check_irr and irr["status"] == "not_found":
        alerts.append("irr_route_object_ausente")
    if check_irr and inferred_origin and irr.get("origins") and inferred_origin not in irr["origins"]:
        alerts.append("irr_origin_diferente:" + ",".join(irr["origins"]))

    return {
        "prefix": prefix,
        "expected_origin": inferred_origin,
        "configured_origin": expected_origin,
        "origins": origins,
        "checks": checks,
        "ixbr": ixbr_code,
        "ix_participants": ix_participants,
        "community": community,
        "upstream_visibility": upstream_visibility,
        "rpki": rpki,
        "irr": irr,
        "alerts": alerts,
    }


def cmd_prefix(args: argparse.Namespace) -> int:
    analysis = analyze_prefix(args.prefix, args.origin, args.ixbr, args.community, args.timeout)
    checks = analysis["checks"]
    origins = analysis["origins"]
    inferred_origin = analysis["expected_origin"]
    upstream_visibility = analysis["upstream_visibility"]
    ix_participants = analysis["ix_participants"]

    if args.json:
        print_json(
            {
                "prefix": analysis["prefix"],
                "expected_origin": inferred_origin,
                "origins": origins,
                "upstream_visibility": dict(upstream_visibility.most_common()),
                "ixbr": analysis["ixbr"],
                "rpki": analysis["rpki"],
                "irr": analysis["irr"],
                "alerts": analysis["alerts"],
                "paths": [check.__dict__ for check in checks],
            }
        )
        return 0

    print(color(f"\nPrefix: {analysis['prefix']}", BOLD, args.color))
    if origins:
        print(f"Origin RIPEstat: {', '.join(origins)}")
    if inferred_origin:
        print(f"Origin esperado: {inferred_origin}")
    print(f"RPKI: {analysis['rpki']['status']}")
    print(f"IRR: {analysis['irr']['status']}")

    rows = [
        [
            check.as_path,
            check.origin,
            check.upstream,
            str(check.visibility),
            format_status(check, ix_participants, analysis["community"]),
        ]
        for check in checks[: args.limit]
    ]
    print_table(["AS-PATH", "Origin", "Upstream", "Visibility", "Status"], rows, args.color)
    if len(checks) > args.limit:
        print(color(f"... mais {len(checks) - args.limit} caminhos ocultos. Use --limit para ajustar.", DIM, args.color))

    if upstream_visibility:
        print(color("\nUpstream Visibility:", BOLD, args.color))
        for upstream, count in upstream_visibility.most_common(args.upstream_limit):
            percent = (count / sum(upstream_visibility.values())) * 100
            ix_note = " | IX.br match" if upstream in ix_participants else ""
            print(f"{upstream}: {count} paths ({percent:.1f}%){ix_note}")

    if args.cymru:
        print(color("\nTeam Cymru:", BOLD, args.color))
        for row in cymru_lookup_prefix(analysis["prefix"], args.timeout):
            print(f"{row['asn']} {row['prefix']} {row['registry']} {row['cc']} {row['name']}")
    return 0


def format_status(check: PathCheck, ix_participants: set[str], community: str) -> str:
    base = f"{check.status}. {check.suggestion}"
    if check.upstream in ix_participants:
        return f"{base}. ASN {check.upstream} participa do mesmo IX; avaliar community {community}:{check.upstream}"
    return base


def normalize_prefix_entries(config: dict[str, Any]) -> list[dict[str, Any]]:
    entries = config.get("prefixes")
    if not isinstance(entries, list) or not entries:
        raise ToolError("Configuracao precisa ter uma lista nao vazia em 'prefixes'")

    normalized: list[dict[str, Any]] = []
    default_origin = config.get("origin") or config.get("asn")
    default_upstreams = normalize_asn_list(config.get("expected_upstreams"))
    for index, entry in enumerate(entries, start=1):
        if isinstance(entry, str):
            normalized.append({"prefix": entry, "origin": default_origin, "expected_upstreams": default_upstreams})
            continue
        if not isinstance(entry, dict):
            raise ToolError(f"Entrada invalida em prefixes[{index}]")
        prefix = entry.get("prefix")
        if not prefix:
            raise ToolError(f"Entrada prefixes[{index}] sem campo 'prefix'")
        normalized.append(
            {
                "prefix": prefix,
                "name": entry.get("name") or entry.get("descricao") or "",
                "origin": entry.get("origin") or default_origin,
                "ixbr": entry.get("ixbr") or config.get("ixbr"),
                "community": entry.get("community") or config.get("community"),
                "expected_upstreams": normalize_asn_list(entry.get("expected_upstreams")) or default_upstreams,
            }
        )
    return normalized


def normalize_asn_list(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ToolError("'expected_upstreams' precisa ser uma lista")
    return [normalize_asn(item) for item in value]


def apply_expected_upstream_alerts(analysis: dict[str, Any], expected_upstreams: list[str]) -> None:
    if not expected_upstreams:
        return
    expected = set(expected_upstreams)
    seen = set(analysis["upstream_visibility"].keys())
    unexpected = sorted(seen - expected)
    missing = sorted(expected - seen)
    if unexpected:
        analysis["alerts"].append("upstream_inesperado:" + ",".join(unexpected))
    if missing:
        analysis["alerts"].append("upstream_esperado_ausente:" + ",".join(missing))
    analysis["expected_upstreams"] = expected_upstreams


def worst_severity(alerts: list[str]) -> str:
    order = {"ok": 0, "info": 1, "warning": 2, "critical": 3}
    severity = "ok"
    for alert in alerts:
        current = alert_severity(alert)
        if order[current] > order[severity]:
            severity = current
    return severity


def alert_severity(alert: str) -> str:
    if alert in {"rpki_invalid", "as_path_com_origin_diferente"}:
        return "critical"
    if alert.startswith("origin_ripe_stat_diferente:") or alert.startswith("irr_origin_diferente:"):
        return "critical"
    if alert in {"irr_route_object_ausente"} or alert.startswith("upstream_inesperado:"):
        return "warning"
    if alert.startswith("upstream_esperado_ausente:"):
        return "warning"
    return "info"


def cmd_check_meus_blocos(args: argparse.Namespace) -> int:
    config = load_json_file(args.config)
    entries = normalize_prefix_entries(config)
    results: list[dict[str, Any]] = []
    exit_code = 0

    for entry in entries:
        try:
            analysis = analyze_prefix(
                entry["prefix"],
                entry.get("origin"),
                entry.get("ixbr"),
                entry.get("community"),
                args.timeout,
                check_irr=not args.no_irr,
            )
            apply_expected_upstream_alerts(analysis, entry.get("expected_upstreams") or [])
            results.append({"entry": entry, "analysis": analysis, "error": None})
            if analysis["alerts"]:
                exit_code = 2
        except ToolError as exc:
            results.append({"entry": entry, "analysis": None, "error": str(exc)})
            exit_code = 2
            if not args.keep_going:
                break

    serialized = [serialize_batch_result(item) for item in results]
    snapshot = build_snapshot(args.config, serialized)
    wants_diff = args.diff_last or args.only_changes
    diff = diff_snapshot(load_snapshot(args.snapshot), snapshot) if wants_diff else []
    if args.only_changes:
        print_only_changes(diff, args.color)
        if not args.no_save_snapshot:
            save_snapshot(args.snapshot, snapshot)
        return exit_code if args.fail_on_alert else 0
    if args.report:
        write_report(args.report, snapshot, diff)
    if args.html_report:
        write_html_report(args.html_report, snapshot, diff)
    if not args.no_save_snapshot:
        save_snapshot(args.snapshot, snapshot)

    if args.json:
        print_json(
            {
                "config": args.config,
                "results": serialized,
                "diff": diff,
                "ok": exit_code == 0,
            }
        )
        return exit_code if args.fail_on_alert else 0

    print(color(f"\nCheck meus blocos: {args.config}", BOLD, args.color))
    rows: list[list[str]] = []
    for item in results:
        entry = item["entry"]
        if item["error"]:
            rows.append([entry["prefix"], entry.get("origin") or "-", "-", "-", f"ERRO: {item['error']}"])
            continue

        analysis = item["analysis"]
        upstreams = analysis["upstream_visibility"].most_common(args.upstream_limit)
        top_upstreams = ", ".join(f"{asn}({count})" for asn, count in upstreams) or "-"
        status = "sem alertas" if not analysis["alerts"] else "ALERTA: " + format_alerts(analysis["alerts"])
        rows.append(
            [
                analysis["prefix"],
                analysis["expected_origin"] or "-",
                ", ".join(analysis["origins"]) or "-",
                top_upstreams,
                f"{worst_severity(analysis['alerts']).upper()}, RPKI {analysis['rpki']['status']}, IRR {analysis['irr']['status']}, {status}",
            ]
        )

    print_table(["Prefix", "Esperado", "RIPEstat", "Top Upstreams", "Status"], rows, args.color)
    total = len(results)
    failed = sum(1 for item in results if item["error"] or (item["analysis"] and item["analysis"]["alerts"]))
    print(f"\nResumo: {total - failed}/{total} OK")
    if diff:
        print(color("\nDiff da ultima execucao:", BOLD, args.color))
        for item in diff:
            print(f"- {item}")
    if args.report:
        print(f"\nRelatorio: {args.report}")
    if args.html_report:
        print(f"Relatorio HTML: {args.html_report}")
    if not args.no_save_snapshot:
        print(f"Snapshot: {args.snapshot}")

    return exit_code if args.fail_on_alert else 0


def build_snapshot(config_path: str, results: list[dict[str, Any]]) -> dict[str, Any]:
    compact_results = []
    for item in results:
        if item.get("error"):
            compact_results.append({"entry": item["entry"], "error": item["error"]})
            continue
        upstreams = item["upstream_visibility"]
        compact_results.append(
            {
                "entry": item["entry"],
                "prefix": item["prefix"],
                "expected_origin": item["expected_origin"],
                "origins": item["origins"],
                "rpki_status": item["rpki"]["status"],
                "irr_status": item["irr"]["status"],
                "irr_origins": item["irr"].get("origins", []),
                "severity": worst_severity(item["alerts"]),
                "alerts": item["alerts"],
                "expected_upstreams": item["expected_upstreams"],
                "upstreams": sorted(upstreams.keys()),
                "upstream_visibility": upstreams,
            }
        )
    return {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "config": config_path,
        "results": compact_results,
    }


def load_snapshot(path: str) -> dict[str, Any] | None:
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return None
    return data if isinstance(data, dict) else None


def save_snapshot(path: str, snapshot: dict[str, Any]) -> None:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        json.dump(snapshot, file, indent=2, ensure_ascii=False, sort_keys=True)


def diff_snapshot(previous: dict[str, Any] | None, current: dict[str, Any]) -> list[str]:
    if not previous:
        return ["sem snapshot anterior para comparar"]
    old = {item.get("prefix"): item for item in previous.get("results", []) if item.get("prefix")}
    new = {item.get("prefix"): item for item in current.get("results", []) if item.get("prefix")}
    changes: list[str] = []
    for prefix in sorted(set(old) | set(new)):
        if prefix not in old:
            changes.append(f"{prefix}: prefixo novo no check")
            continue
        if prefix not in new:
            changes.append(f"{prefix}: prefixo removido do check")
            continue
        old_item = old[prefix]
        new_item = new[prefix]
        for field in ("expected_origin", "origins", "rpki_status", "irr_status", "irr_origins", "severity", "alerts"):
            if old_item.get(field) != new_item.get(field):
                changes.append(f"{prefix}: {field} mudou de {old_item.get(field)} para {new_item.get(field)}")
        old_upstreams = set(old_item.get("upstreams", []))
        new_upstreams = set(new_item.get("upstreams", []))
        added = sorted(new_upstreams - old_upstreams)
        removed = sorted(old_upstreams - new_upstreams)
        if added:
            changes.append(f"{prefix}: novos upstreams {', '.join(added)}")
        if removed:
            changes.append(f"{prefix}: upstreams ausentes {', '.join(removed)}")
    return changes


def write_report(path: str, snapshot: dict[str, Any], diff: list[str]) -> None:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    lines = [
        "# ASN Toolkit Report",
        "",
        f"- Config: `{snapshot['config']}`",
        f"- Gerado em: `{snapshot['generated_at']}`",
        "",
        "## Resumo",
        "",
        "| Prefix | Esperado | RIPEstat | RPKI | IRR | Severity | Alertas | Top upstreams |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for item in snapshot["results"]:
        if item.get("error"):
            lines.append(f"| {item['entry'].get('prefix')} | - | - | - | - | critical | `{item['error']}` | - |")
            continue
        top = list(item["upstream_visibility"].items())[:5]
        top_text = ", ".join(f"{asn} ({count})" for asn, count in top) or "-"
        alerts = format_alerts(item["alerts"]) if item["alerts"] else "OK"
        origins = ", ".join(item["origins"]) or "-"
        lines.append(
            f"| {item['prefix']} | {item['expected_origin'] or '-'} | {origins} | "
            f"{item['rpki_status']} | {item.get('irr_status', '-')} | {item.get('severity', 'ok')} | {alerts} | {top_text} |"
        )
    if diff:
        lines.extend(["", "## Diff", ""])
        lines.extend(f"- {item}" for item in diff)
    with open(path, "w", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")


def write_html_report(path: str, snapshot: dict[str, Any], diff: list[str]) -> None:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    rows = []
    for item in snapshot["results"]:
        if item.get("error"):
            rows.append(
                "<tr class=\"critical\"><td>{}</td><td colspan=\"7\">{}</td></tr>".format(
                    html.escape(str(item["entry"].get("prefix"))), html.escape(item["error"])
                )
            )
            continue
        top = list(item["upstream_visibility"].items())[:5]
        top_text = ", ".join(f"{asn} ({count})" for asn, count in top) or "-"
        alerts = format_alerts(item["alerts"]) if item["alerts"] else "OK"
        severity = item.get("severity", "ok")
        rows.append(
            "<tr class=\"{}\"><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>".format(
                html.escape(severity),
                html.escape(item["prefix"]),
                html.escape(item.get("expected_origin") or "-"),
                html.escape(", ".join(item.get("origins", [])) or "-"),
                html.escape(item.get("rpki_status", "-")),
                html.escape(item.get("irr_status", "-")),
                html.escape(severity),
                html.escape(alerts),
                html.escape(top_text),
            )
        )
    diff_html = "".join(f"<li>{html.escape(item)}</li>" for item in diff) or "<li>Sem mudancas</li>"
    document = f"""<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <title>ASN Toolkit Report</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 32px; color: #17202a; }}
    table {{ border-collapse: collapse; width: 100%; }}
    th, td {{ border: 1px solid #d5d8dc; padding: 8px; text-align: left; vertical-align: top; }}
    th {{ background: #f4f6f7; }}
    .ok {{ background: #eafaf1; }}
    .warning {{ background: #fff8e1; }}
    .critical {{ background: #fdecea; }}
    code {{ background: #f4f6f7; padding: 2px 4px; }}
  </style>
</head>
<body>
  <h1>ASN Toolkit Report</h1>
  <p>Config: <code>{html.escape(snapshot['config'])}</code></p>
  <p>Gerado em: <code>{html.escape(snapshot['generated_at'])}</code></p>
  <table>
    <thead><tr><th>Prefix</th><th>Esperado</th><th>RIPEstat</th><th>RPKI</th><th>IRR</th><th>Severity</th><th>Alertas</th><th>Top upstreams</th></tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
  <h2>Diff</h2>
  <ul>{diff_html}</ul>
</body>
</html>
"""
    with open(path, "w", encoding="utf-8") as file:
        file.write(document)


def print_only_changes(diff: list[str], use_color: bool) -> None:
    if not diff:
        print(color("Sem mudancas desde a ultima execucao.", GREEN, use_color))
        return
    for item in diff:
        print(item)


def format_alerts(alerts: list[str]) -> str:
    labels: list[str] = []
    for alert in alerts:
        if alert.startswith("origin_ripe_stat_diferente:"):
            labels.append("origem RIPEstat diferente (" + alert.split(":", 1)[1].replace(",", ", ") + ")")
        elif alert == "as_path_com_origin_diferente":
            labels.append("AS-PATH com origem diferente")
        elif alert == "rpki_invalid":
            labels.append("RPKI invalid")
        elif alert == "irr_route_object_ausente":
            labels.append("objeto route/route6 ausente no IRR")
        elif alert.startswith("irr_origin_diferente:"):
            labels.append("origem IRR diferente (" + alert.split(":", 1)[1].replace(",", ", ") + ")")
        elif alert.startswith("upstream_inesperado:"):
            labels.append("upstream inesperado (" + alert.split(":", 1)[1].replace(",", ", ") + ")")
        elif alert.startswith("upstream_esperado_ausente:"):
            labels.append("upstream esperado ausente (" + alert.split(":", 1)[1].replace(",", ", ") + ")")
        else:
            labels.append(alert)
    return "; ".join(labels)


def serialize_batch_result(item: dict[str, Any]) -> dict[str, Any]:
    analysis = item["analysis"]
    if not analysis:
        return {"entry": item["entry"], "error": item["error"]}
    return {
        "entry": item["entry"],
        "error": None,
        "prefix": analysis["prefix"],
        "expected_origin": analysis["expected_origin"],
        "origins": analysis["origins"],
        "alerts": analysis["alerts"],
        "severity": worst_severity(analysis["alerts"]),
        "rpki": analysis["rpki"],
        "irr": analysis["irr"],
        "expected_upstreams": analysis.get("expected_upstreams", []),
        "upstream_visibility": dict(analysis["upstream_visibility"].most_common()),
        "paths": [check.__dict__ for check in analysis["checks"]],
    }


def build_discovered_config(
    asn_value: str,
    timeout: float,
    ixbr: str | None,
    community: str | None,
    include_peeringdb: bool,
    limit: int,
) -> dict[str, Any]:
    asn = normalize_asn(asn_value)
    prefixes = get_announced_prefixes(asn, timeout)
    if limit > 0:
        prefixes = prefixes[:limit]
    config: dict[str, Any] = {
        "asn": asn,
        "origin": asn,
        "ixbr": ixbr or "",
        "community": community or "65000",
        "expected_upstreams": [],
        "prefixes": [{"name": "", "prefix": prefix} for prefix in prefixes],
    }
    if include_peeringdb:
        peering = peeringdb_net(asn, timeout)
        if peering and peering.get("irr_as_set"):
            config["irr_as_set"] = peering["irr_as_set"]
        if peering and peering.get("name"):
            config["name"] = peering["name"]
    return config


def cmd_discover(args: argparse.Namespace) -> int:
    config = build_discovered_config(
        args.asn,
        args.timeout,
        args.ixbr,
        args.community,
        not args.no_peeringdb,
        args.limit,
    )
    payload = json.dumps(config, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    if args.output:
        with open(args.output, "w", encoding="utf-8") as file:
            file.write(payload)
        print(f"Config descoberta salva em: {args.output}")
        print(f"Prefixos encontrados: {len(config['prefixes'])}")
        return 0
    print(payload, end="")
    return 0


def cmd_asn(args: argparse.Namespace) -> int:
    asn = normalize_asn(args.asn)
    announced = get_announced_prefixes(asn, args.timeout)
    peering = None
    ix_lans: list[dict[str, Any]] = []

    if not args.no_peeringdb:
        peering = peeringdb_net(asn, args.timeout)
        if peering and peering.get("id"):
            ix_lans = peeringdb_ix_lans(int(peering["id"]), args.timeout)

    if args.json:
        print_json({"asn": asn, "peeringdb": peering, "ix_lans": ix_lans, "prefixes": announced})
        return 0

    print(color(f"\nASN: {asn}", BOLD, args.color))
    if peering:
        print(f"PeeringDB: {peering.get('name') or '-'} | Policy: {peering.get('policy_general') or '-'}")
        if peering.get("irr_as_set"):
            print(f"AS-SET IRR: {peering.get('irr_as_set')}")
    if announced:
        print(color("\nPrefixos anunciados:", BOLD, args.color))
        for prefix in announced[: args.limit]:
            print(prefix)
        if len(announced) > args.limit:
            print(color(f"... mais {len(announced) - args.limit} prefixos", DIM, args.color))

    if ix_lans:
        print(color("\nIX via PeeringDB:", BOLD, args.color))
        for item in sorted(ix_lans, key=lambda row: (row.get("name") or "", row.get("ixlan_id") or 0)):
            name = item.get("name") or f"IXLAN {item.get('ixlan_id')}"
            ipaddr4 = item.get("ipaddr4") or "-"
            ipaddr6 = item.get("ipaddr6") or "-"
            print(f"{name}: {ipaddr4} {ipaddr6}")
    return 0


def cmd_ix(args: argparse.Namespace) -> int:
    participants = ix_br_participants(args.code, args.timeout)
    if args.json:
        print_json({"ix": args.code, "participants": participants})
        return 0
    print(color(f"\nIX.br {args.code}: {len(participants)} ASNs encontrados", BOLD, args.color))
    for asn in participants:
        print(asn)
    return 0


def cmd_rdap(args: argparse.Namespace) -> int:
    print_json(rdap_lookup(args.resource, args.timeout))
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    checks = [
        ("RIPEstat", lambda: get_prefix_overview("8.8.8.0/24", args.timeout)),
        ("RIPEstat RPKI", lambda: get_rpki_validation("8.8.8.0/24", "AS15169", args.timeout)),
        ("PeeringDB", lambda: peeringdb_net("AS15169", args.timeout)),
        ("RDAP", lambda: rdap_lookup("AS15169", args.timeout)),
        ("IX.br", lambda: ix_br_participants(args.ixbr, args.timeout)),
        ("RADb IRR", lambda: irr_lookup_route("8.8.8.0/24", args.timeout)),
    ]
    rows: list[list[str]] = []
    ok = True
    for name, fn in checks:
        started = time.monotonic()
        try:
            result = fn()
            elapsed = time.monotonic() - started
            # Some sources report failures as data instead of raising
            # (IRR/RPKI return status "unknown" with a reason).
            if isinstance(result, dict) and result.get("status") == "unknown" and result.get("reason"):
                raise ToolError(str(result["reason"]))
            if isinstance(result, list) and not result:
                raise ToolError("nenhum item retornado; o formato da fonte pode ter mudado")
            status = "OK"
            detail = "-"
            if isinstance(result, list):
                detail = f"{len(result)} itens"
            rows.append([name, status, f"{elapsed:.2f}s", detail])
        except Exception as exc:
            ok = False
            elapsed = time.monotonic() - started
            rows.append([name, "FALHA", f"{elapsed:.2f}s", str(exc)])
    if args.json:
        print_json({"ok": ok, "checks": [{"name": row[0], "status": row[1], "time": row[2], "detail": row[3]} for row in rows]})
    else:
        print_table(["Fonte", "Status", "Tempo", "Detalhe"], rows, args.color)
    return 0 if ok else 2


def cmd_prometheus(args: argparse.Namespace) -> int:
    snapshot = load_snapshot(args.snapshot)
    if not snapshot:
        raise ToolError(f"Snapshot nao encontrado ou invalido: {args.snapshot}")
    lines = [
        "# HELP bgp_prefix_origin_ok Prefix origin matches expected origin.",
        "# TYPE bgp_prefix_origin_ok gauge",
        "# HELP bgp_prefix_alerts Number of alerts by prefix.",
        "# TYPE bgp_prefix_alerts gauge",
        "# HELP bgp_prefix_severity Numeric severity: ok=0 info=1 warning=2 critical=3.",
        "# TYPE bgp_prefix_severity gauge",
        "# HELP bgp_prefix_upstreams_seen Number of upstream ASNs seen by prefix.",
        "# TYPE bgp_prefix_upstreams_seen gauge",
        "# HELP bgp_prefix_rpki_status RPKI status by prefix.",
        "# TYPE bgp_prefix_rpki_status gauge",
    ]
    severity_value = {"ok": 0, "info": 1, "warning": 2, "critical": 3}
    rpki_statuses = ["valid", "invalid", "not_found", "unknown"]
    for item in snapshot.get("results", []):
        prefix = item.get("prefix")
        if not prefix:
            continue
        expected = item.get("expected_origin") or ""
        origins = item.get("origins", [])
        origin_ok = 1 if expected and expected in origins else 0
        labels = f'prefix="{escape_prom_label(prefix)}",origin="{escape_prom_label(expected)}"'
        lines.append(f"bgp_prefix_origin_ok{{{labels}}} {origin_ok}")
        lines.append(f"bgp_prefix_alerts{{{labels}}} {len(item.get('alerts', []))}")
        lines.append(f"bgp_prefix_severity{{{labels}}} {severity_value.get(item.get('severity', 'ok'), 0)}")
        lines.append(f"bgp_prefix_upstreams_seen{{{labels}}} {len(item.get('upstreams', []))}")
        for status in rpki_statuses:
            value = 1 if item.get("rpki_status") == status else 0
            lines.append(f'bgp_prefix_rpki_status{{{labels},status="{status}"}} {value}')
    print("\n".join(lines))
    return 0


def escape_prom_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def build_common_options(suppress_defaults: bool) -> argparse.ArgumentParser:
    """Options accepted both before and after the subcommand.

    The top-level parser holds the real defaults. Subparsers use SUPPRESS so
    that, when an option is not repeated after the subcommand, the value given
    before it (or the top-level default) is kept instead of being overwritten.
    """

    def default(value: Any) -> Any:
        return argparse.SUPPRESS if suppress_defaults else value

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--timeout", type=float, default=default(12.0), help="timeout das consultas em segundos")
    common.add_argument("--json", action="store_true", default=default(False), help="imprime saida JSON")
    common.add_argument(
        "--no-color", dest="color", action="store_false", default=default(sys.stdout.isatty()), help="desativa cores ANSI"
    )
    common.add_argument("--cache-ttl", type=int, default=default(0), help="tempo de cache HTTP em segundos")
    common.add_argument("--cache-dir", default=default(".asn-toolkit-cache"), help="diretorio do cache HTTP")
    return common


def build_parser() -> argparse.ArgumentParser:
    common = build_common_options(suppress_defaults=True)

    parser = argparse.ArgumentParser(
        prog="asn-toolkit",
        description="Analisa prefixos, ASN, AS-PATH, upstreams, IX e dados IRR/RDAP.",
        parents=[build_common_options(suppress_defaults=False)],
    )

    sub = parser.add_subparsers(dest="command", required=True)

    prefix = sub.add_parser("prefix", parents=[common], help="analisa origem e AS-PATH de um prefixo")
    prefix.add_argument("prefix", help="prefixo IPv4/IPv6, ex: 203.0.113.0/24")
    prefix.add_argument("--origin", help="ASN esperado para origem, ex: AS64500")
    prefix.add_argument("--cymru", action="store_true", help="inclui lookup Team Cymru WHOIS")
    prefix.add_argument("--ixbr", help="codigo do IX.br para comparar upstreams, ex: sp")
    prefix.add_argument("--community", help="community base sugerida quando houver match no IX, padrao: 65000")
    prefix.add_argument("--limit", type=int, default=40, help="limite de caminhos exibidos")
    prefix.add_argument("--upstream-limit", type=int, default=20, help="limite do resumo de upstreams")
    prefix.set_defaults(func=cmd_prefix)

    discover = sub.add_parser("discover", parents=[common], help="descobre prefixos anunciados por um ASN e gera JSON de config")
    discover.add_argument("asn", help="ASN, ex: AS64500")
    discover.add_argument("--output", "-o", help="arquivo de saida, ex: meus-blocos.json")
    discover.add_argument("--ixbr", help="codigo IX.br padrao para o config")
    discover.add_argument("--community", help="community padrao para o config")
    discover.add_argument("--limit", type=int, default=0, help="limite de prefixos; 0 significa sem limite")
    discover.add_argument("--no-peeringdb", action="store_true", help="nao consulta PeeringDB para enriquecer o config")
    discover.set_defaults(func=cmd_discover)

    asn = sub.add_parser("asn", parents=[common], help="lista prefixos anunciados e IXs de um ASN")
    asn.add_argument("asn", help="ASN, ex: AS64500")
    asn.add_argument("--limit", type=int, default=50, help="limite de prefixos exibidos")
    asn.add_argument("--no-peeringdb", action="store_true", help="nao consulta PeeringDB")
    asn.set_defaults(func=cmd_asn)

    check = sub.add_parser(
        "check-meus-blocos",
        parents=[common],
        help="valida em lote os prefixos definidos em um arquivo JSON",
    )
    check.add_argument("--config", default="meus-blocos.json", help="arquivo JSON de configuracao")
    check.add_argument("--keep-going", action="store_true", help="continua mesmo se um prefixo falhar")
    check.add_argument("--fail-on-alert", action="store_true", help="retorna codigo 2 quando houver alerta")
    check.add_argument("--upstream-limit", type=int, default=5, help="quantidade de upstreams no resumo")
    check.add_argument("--report", help="gera relatorio Markdown no caminho informado")
    check.add_argument("--html-report", help="gera relatorio HTML no caminho informado")
    check.add_argument("--diff-last", action="store_true", help="compara com o ultimo snapshot salvo")
    check.add_argument("--only-changes", action="store_true", help="imprime apenas o diff da ultima execucao")
    check.add_argument("--snapshot", default=".asn-toolkit-last.json", help="arquivo de snapshot do check")
    check.add_argument("--no-save-snapshot", action="store_true", help="nao salva snapshot ao final do check")
    check.add_argument("--no-irr", action="store_true", help="desativa consulta IRR/RADb no check")
    check.set_defaults(func=cmd_check_meus_blocos)

    ix = sub.add_parser("ixbr", parents=[common], help="lista ASNs encontrados na pagina publica de participantes do IX.br")
    ix.add_argument("code", help="codigo do IX.br, ex: sp, rj, mg")
    ix.set_defaults(func=cmd_ix)

    rdap = sub.add_parser("rdap", parents=[common], help="consulta RDAP bruto para IP/prefixo/ASN")
    rdap.add_argument("resource", help="IP, prefixo ou ASN")
    rdap.set_defaults(func=cmd_rdap)

    doctor = sub.add_parser("doctor", parents=[common], help="testa conectividade com fontes externas")
    doctor.add_argument("--ixbr", default="sp", help="codigo IX.br usado no teste")
    doctor.set_defaults(func=cmd_doctor)

    prometheus = sub.add_parser("prometheus", parents=[common], help="exporta metricas Prometheus a partir de um snapshot")
    prometheus.add_argument("--snapshot", default=".asn-toolkit-last.json", help="arquivo de snapshot")
    prometheus.set_defaults(func=cmd_prometheus)

    return parser


def main(argv: list[str] | None = None) -> int:
    global CACHE_DIR, CACHE_TTL
    parser = build_parser()
    args = parser.parse_args(argv)
    CACHE_TTL = max(0, int(getattr(args, "cache_ttl", 0)))
    CACHE_DIR = getattr(args, "cache_dir", ".asn-toolkit-cache")
    started = time.monotonic()
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        print("\nInterrompido.", file=sys.stderr)
        return 130
    except ToolError as exc:
        print(color(f"Erro: {exc}", RED, getattr(args, "color", False)), file=sys.stderr)
        return 1
    finally:
        if os.environ.get("ASN_TOOLKIT_DEBUG_TIME"):
            elapsed = time.monotonic() - started
            print(f"tempo={elapsed:.2f}s", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
