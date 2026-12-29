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
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Iterable

try:  # instalado como pacote
    from . import bgpgen, perfil, webui
except ImportError:  # executado direto: python3 src/asn_toolkit/__init__.py
    import bgpgen  # type: ignore[no-redef]
    import perfil  # type: ignore[no-redef]
    import webui  # type: ignore[no-redef]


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
            "Accept": "application/rdap+json, application/json",  # rdap+json: LACNIC/registro.br recusam so JSON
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
    """route/route6 exatos do prefixo em todos os bancos IRR (RADB, TC, LACNIC...), via HTTPS no IRRd da NTT.

    Antes usava whois na porta 43 do RADB, que muitas redes bloqueiam na saida. O pseudo-banco RPKI
    do IRRd (ROAs) fica de fora: aqui interessa so o route object.
    """
    network = ipaddress.ip_network(prefix, strict=False)
    object_type = "route6" if network.version == 6 else "route"
    fragment = "RPSLRoute6" if network.version == 6 else "RPSLRoute"
    query = ('{ rpslObjects(objectClass: ["%s"], ipExact: "%s") { source ... on %s { prefix asn descr mntBy } } }'
             % (object_type, network.with_prefixlen, fragment))
    try:
        data = irr_graphql(query, timeout)
    except (ToolError, OSError) as exc:
        return {"status": "unknown", "reason": str(exc), "objects": []}

    objects: list[dict[str, str]] = []
    for item in data.get("rpslObjects") or []:
        if not isinstance(item, dict) or item.get("source") == "RPKI" or item.get("asn") is None:
            continue
        objects.append({
            object_type: str(item.get("prefix") or network.with_prefixlen),
            "origin": f"AS{item['asn']}",
            "descr": str((item.get("descr") or [""])[0]),
            "mnt-by": str((item.get("mntBy") or [""])[0]),
            "source": str(item.get("source") or ""),
        })
    origins = sorted({normalize_asn(item["origin"]) for item in objects})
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
    try:
        data = fetch_json(url, timeout).data.get("data", [])
    except ToolError as exc:
        if "HTTP 404" in str(exc):  # o PeeringDB responde 404 para ASN sem cadastro
            return None
        raise
    return data[0] if data else None


IRRD_GRAPHQL_URL = "https://rr.ntt.net/graphql/"
IRR_MIN_TIMEOUT = 45.0
# Acima disso o AS-SET e de operadora (ex.: AS-CTBC tem 13 mil ASNs e 1,3 milhao
# de prefixos): prefix-list estatica nao serve e a expansao estoura a memoria.
DEFAULT_MAX_SET_MEMBERS = 500
_AS_SET_NAME = re.compile(r"AS[A-Za-z0-9_.:-]*", re.I)


def post_json(url: str, payload: dict[str, Any], timeout: float) -> Any:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        method="POST",
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "asn-toolkit/1.0 (+https://github.com/local/asn-toolkit)",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            body = response.read().decode(charset, "replace")
    except urllib.error.HTTPError as exc:
        raise ToolError(f"HTTP {exc.code} ao consultar {url}") from exc
    except urllib.error.URLError as exc:
        raise ToolError(f"Falha de rede ao consultar {url}: {exc.reason}") from exc
    except TimeoutError as exc:
        raise ToolError(f"Timeout ao consultar {url}") from exc
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise ToolError(f"Resposta JSON invalida em {url}") from exc


def irr_graphql(query: str, timeout: float) -> dict[str, Any]:
    """Consulta o GraphQL do IRRd (HTTPS; dispensa whois na porta 43)."""
    result = post_json(IRRD_GRAPHQL_URL, {"query": query}, max(timeout, IRR_MIN_TIMEOUT))
    if result.get("errors"):
        message = "; ".join(str(err.get("message", err)) for err in result["errors"])
        raise ToolError(f"Erro na consulta IRR: {message}")
    return result.get("data") or {}


def parse_irr_as_sets(value: str | None) -> list[str]:
    """'RADB::AS-FOO AS-BAR' -> ['AS-FOO', 'AS-BAR'] (fonte removida, so nomes validos)."""
    sets: list[str] = []
    for token in re.split(r"[\s,]+", value or ""):
        name = token.split("::")[-1].strip().upper()
        if name and _AS_SET_NAME.fullmatch(name) and not re.fullmatch(r"AS\d+", name) and name not in sets:
            sets.append(name)
    return sets


def irr_prefixes(field_name: str, argument: str, timeout: float) -> tuple[list[str], list[str]]:
    query = (
        "{ v4: %s(%s, ipVersion: 4) { prefixes } v6: %s(%s, ipVersion: 6) { prefixes } }"
        % (field_name, argument, field_name, argument)
    )
    data = irr_graphql(query, timeout)
    v4 = sorted({p for item in data.get("v4") or [] for p in item.get("prefixes") or []})
    v6 = sorted({p for item in data.get("v6") or [] for p in item.get("prefixes") or []})
    return v4, v6


# Fontes que conferem quem e dono do bloco antes de aceitar o route object:
# RIRs, o IRR do Registro.br e os objetos que o IRRd gera a partir das ROAs (RPKI).
# RADB, TC, ALTDB e afins aceitam registro de qualquer cliente pagante/membro.
IRR_AUTHORITATIVE = {"RPKI", "LACNIC", "REGISTROBR", "RIPE", "ARIN", "APNIC", "AFRINIC"}


def irr_route_sources(asns: list[str], timeout: float) -> dict[str, dict[str, Any]]:
    """{prefixo: {"sources": [...], "rpki": "valid|not_found|..."}} dos route objects dos ASNs.

    O IRRd da NTT ja esconde route objects RPKI invalidos; o que sobra e valido
    (bate com uma ROA) ou not_found (nao ha ROA para o bloco).
    """
    numbers = [a[2:] for a in asns if re.fullmatch(r"AS\d{1,10}", a)]
    if not numbers:
        return {}
    data = irr_graphql(
        '{ rpslObjects(asn: [%s], objectClass: ["route", "route6"]) { source '
        "... on RPSLRoute { prefix rpkiStatus } ... on RPSLRoute6 { prefix rpkiStatus } } }"
        % ", ".join(numbers), timeout,
    )
    out: dict[str, dict[str, Any]] = {}
    for item in data.get("rpslObjects") or []:
        prefix = str(item.get("prefix") or "")
        if not prefix:
            continue
        entry = out.setdefault(prefix, {"sources": set(), "rpki": "not_found"})
        entry["sources"].add(str(item.get("source") or "?").upper())
        if item.get("rpkiStatus") == "valid":
            entry["rpki"] = "valid"
    return {p: {"sources": sorted(e["sources"]), "rpki": e["rpki"]} for p, e in out.items()}


def irr_source_report(prefixes: list[str], members: list[str], timeout: float,
                      warnings: list[str]) -> dict[str, Any]:
    """Fonte e RPKI de cada prefixo aceito, e os que so dependem de IRR nao autoritativo sem ROA."""
    try:
        routes = irr_route_sources(members, timeout)
    except ToolError as exc:
        warnings.append(f"Fontes dos route objects indisponiveis: {exc}")
        return {"prefix_sources": {}, "source_counts": {}, "weak_prefixes": []}
    sources: dict[str, list[str]] = {}
    counts: dict[str, int] = {}
    weak: list[str] = []
    for prefix in prefixes:
        info = routes.get(prefix)
        if not info:
            continue
        sources[prefix] = info["sources"]
        for name in info["sources"]:
            counts[name] = counts.get(name, 0) + 1
        if info["rpki"] != "valid" and not IRR_AUTHORITATIVE & set(info["sources"]):
            weak.append(prefix)
    if weak:
        names = sorted({n for p in weak for n in sources[p]})
        sample = ", ".join(weak[:5]) + (f" e mais {len(weak) - 5}" if len(weak) > 5 else "")
        warnings.append(
            f"{len(weak)} prefixo(s) so em {'/'.join(names)} e sem ROA: {sample}. Continuam aceitos, mas "
            "essas fontes nao conferem o dono do bloco; peca ao cliente para criar a ROA no RPKI"
        )
    return {
        "prefix_sources": sources,
        "source_counts": dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))),
        "weak_prefixes": weak,
    }


def irr_own_as_sets(peer: str, timeout: float) -> list[str]:
    """AS-SETs hierarquicos do proprio ASN (AS64500:AS-...) que o contem, com a fonte. Falha = lista vazia."""
    try:
        data = irr_graphql('{ rpslObjects(members: [%s], objectClass: ["as-set"]) { rpslPk source } }'
                           % json.dumps(peer), timeout)
    except ToolError:
        return []
    found: list[str] = []
    for item in data.get("rpslObjects") or []:
        name = str(item.get("rpslPk") or "").upper()
        label = f"{name} ({item.get('source')})" if item.get("source") else name
        if name.startswith(peer + ":") and label not in found:
            found.append(label)
    return found


def irr_as_set_details(peer: str, timeout: float, names: list[str] | None = None) -> list[dict[str, Any]]:
    """AS-SETs no IRR com fonte e membros (recursivo).

    Sem `names`: os AS-SETs hierarquicos do proprio ASN (AS64500:AS-...) que o contem.
    """
    if names:
        query = '{ rpslObjects(rpslPk: %s, objectClass: ["as-set"]) { rpslPk source } }' % json.dumps(names)
    else:
        query = '{ rpslObjects(members: [%s], objectClass: ["as-set"]) { rpslPk source } }' % json.dumps(peer)
    data = irr_graphql(query, timeout)
    sources: dict[str, list[str]] = {}
    for item in data.get("rpslObjects") or []:
        name = str(item.get("rpslPk") or "").upper()
        if name in (names or []) or (not names and name.startswith(peer + ":")):
            src = str(item.get("source") or "").upper()
            sources.setdefault(name, [])
            if src and src not in sources[name]:
                sources[name].append(src)
    if not sources:
        return []
    data = irr_graphql("{ recursiveSetMembers(setNames: %s) { rpslPk members } }" % json.dumps(sorted(sources)),
                       timeout)
    members = {
        str(item.get("rpslPk") or "").upper(): sorted(
            {str(m).upper() for m in item.get("members") or [] if re.fullmatch(r"AS\d+", str(m), re.I)},
            key=lambda value: int(value[2:]))
        for item in data.get("recursiveSetMembers") or []
    }
    return [{"name": name, "sources": sorted(sources[name]), "members": members.get(name, [])}
            for name in sorted(sources)]


def collect_session_data(asn: str, timeout: float, as_set: str | None = None,
                         max_members: int = DEFAULT_MAX_SET_MEMBERS, with_prefixes: bool = True,
                         extra_sets: list[str] | None = None) -> dict[str, Any]:
    """Busca no PeeringDB e no IRR tudo o que a configuracao da sessao precisa."""
    peer = normalize_asn(asn)
    number = int(peer[2:])
    warnings: list[str] = []
    pdb: dict[str, Any] | None = None
    try:
        pdb = peeringdb_net(peer, timeout)
    except ToolError as exc:
        warnings.append(f"PeeringDB indisponivel: {exc}")
    if pdb is None and not any(w.startswith("PeeringDB") for w in warnings):
        warnings.append(f"{peer} nao tem cadastro no PeeringDB")

    if as_set and re.fullmatch(r"\s*(?:AS)?\d+\s*", as_set, re.I):
        # Numero de ASN no campo AS-SET: o proprio vizinho equivale a "sem AS-SET".
        if normalize_asn(as_set.strip()) != peer:
            raise ToolError(
                f"{as_set.strip()} e um ASN, nao um AS-SET. Informe o nome do AS-SET (ex.: {peer}:AS-CLIENTES) "
                f"ou deixe vazio para usar os route objects de {peer}."
            )
        warnings.append(f"Campo AS-SET com o proprio ASN: usando os route objects de {peer}")
        as_set = None
        pdb = dict(pdb or {}, irr_as_set="")  # ignora tambem o AS-SET do PeeringDB
    if as_set:
        sets = parse_irr_as_sets(as_set)
        if not sets:
            raise ToolError(f"AS-SET invalido: {as_set}. Use o nome do objeto, ex.: AS-EXEMPLO ou {peer}:AS-CLIENTES")
    else:
        sets = parse_irr_as_sets((pdb or {}).get("irr_as_set"))
        # Consulta de ASN: soma os AS-SETs do proprio ASN que estao no IRR.
        sets += [name for name in extra_sets or [] if name not in sets]

    result: dict[str, Any] = {
        "asn": peer,
        "name": (pdb or {}).get("name") or "",
        "as_sets": sets,
        "source": "",
        "members": [],
        "prefixes_v4": [],
        "prefixes_v6": [],
        "too_large": False,
        "peeringdb": {
            key: (pdb or {}).get(key)
            for key in ("id", "info_prefixes4", "info_prefixes6", "info_type", "policy_general", "irr_as_set",
                        "website")
        },
        "warnings": warnings,
    }
    if not with_prefixes:
        result["source"] = "nenhuma (sessao sem filtro por IRR)"
        return result

    members: list[str] = []
    if sets:
        data = irr_graphql(
            "{ recursiveSetMembers(setNames: %s) { rpslPk members } }" % json.dumps(sets), timeout
        )
        found = data.get("recursiveSetMembers") or []
        found_names = {str(item.get("rpslPk", "")).upper() for item in found}
        for name in sets:
            if name not in found_names:
                warnings.append(f"AS-SET {name} nao encontrado no IRR")
        members = sorted(
            {m.upper() for item in found for m in item.get("members") or [] if re.fullmatch(r"AS\d+", str(m), re.I)},
            key=lambda value: int(value[2:]),
        )
        if not members:
            warnings.append("AS-SET vazio ou inexistente: usando apenas as rotas registradas para o proprio ASN")
            sets = []

    if sets:
        result["source"] = "AS-SET " + ", ".join(sets)
        result["members"] = members
        if peer not in members:
            warnings.append(f"{peer} nao esta dentro do proprio AS-SET: confira com o cliente")
        if len(members) > max_members:
            result["too_large"] = True
            warnings.append(
                f"AS-SET com {len(members)} ASNs (limite {max_members}): tamanho de operadora. Prefix-list "
                "estatica nao e recomendada; trate como upstream/peer com RPKI e max-prefix ou aumente o limite."
            )
            return result
        v4, v6 = irr_prefixes("asSetPrefixes", "setNames: " + json.dumps(sets), timeout)
    else:
        result["source"] = f"route objects de {peer}"
        result["members"] = [peer]
        hint = irr_own_as_sets(peer, timeout)
        if hint:
            warnings.append(
                "AS-SET do cliente no IRR que nao esta no PeeringDB: " + ", ".join(hint)
                + ". Para usar, informe no campo AS-SET."
            )
        v4, v6 = irr_prefixes("asnPrefixes", f"asns: [{number}]", timeout)

    result["prefixes_v4"], result["prefixes_v6"] = v4, v6
    if not v4 and not v6:
        warnings.append("Nenhum route/route6 encontrado no IRR: o cliente precisa registrar os prefixos antes")
    else:
        result.update(irr_source_report(v4 + v6, result["members"], timeout, warnings))
    return result


def suggested_max_prefix(data: dict[str, Any]) -> dict[str, dict[str, int]]:
    pdb = data.get("peeringdb") or {}
    out: dict[str, dict[str, int]] = {}
    for session in bgpgen.SESSION_TYPES:
        out[session] = {
            f"ipv{v}": bgpgen.suggest_max_prefix(
                session, v, len(data.get(f"prefixes_v{v}") or []), pdb.get(f"info_prefixes{v}")
            )
            for v in (4, 6)
        }
    return out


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
    with open(path, "w", encoding="utf-8") as file:
        file.write(render_report(snapshot, diff))


def render_report(snapshot: dict[str, Any], diff: list[str]) -> str:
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
    return "\n".join(lines) + "\n"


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
    return "; ".join(alert_labels(alerts))


def alert_labels(alerts: list[str]) -> list[str]:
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
    return labels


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


DOCTOR_SOURCES = ["RIPEstat", "RIPEstat RPKI", "PeeringDB", "RDAP", "IX.br", "IRR (NTT)"]
# Prazo TOTAL de cada fonte. O timeout das consultas vale por leitura do socket: uma fonte
# que manda os dados devagar (a pagina do IX.br e grande) passaria muito dele.
DOCTOR_DEADLINE = 25.0
# Teste que estourou o prazo continua rodando ate o timeout do socket; o pool e
# compartilhado para que testes repetidos nao criem threads sem limite.
_doctor_pool = ThreadPoolExecutor(max_workers=12, thread_name_prefix="doctor")


def doctor_check(name: str, timeout: float, ixbr: str) -> Any:
    checks = {
        "RIPEstat": lambda: get_prefix_overview("8.8.8.0/24", timeout),
        "RIPEstat RPKI": lambda: get_rpki_validation("8.8.8.0/24", "AS15169", timeout),
        "PeeringDB": lambda: peeringdb_net("AS15169", timeout),
        "RDAP": lambda: rdap_lookup("AS15169", timeout),
        "IX.br": lambda: ix_br_participants(ixbr, timeout),
        "IRR (NTT)": lambda: irr_lookup_route("8.8.8.0/24", timeout),
    }
    if name not in checks:
        raise ToolError(f"Fonte desconhecida: {name}. Use: {', '.join(DOCTOR_SOURCES)}")
    return checks[name]()


def _doctor_row(name: str, started: float, future: Any, deadline: float) -> list[str]:
    """Espera o teste ate o prazo total. Linha: [fonte, OK|FALHA, tempo, detalhe]."""
    try:
        result = future.result(timeout=max(0.0, started + deadline - time.monotonic()))
        elapsed = time.monotonic() - started
        # Some sources report failures as data instead of raising
        # (IRR/RPKI return status "unknown" with a reason).
        if isinstance(result, dict) and result.get("status") == "unknown" and result.get("reason"):
            raise ToolError(str(result["reason"]))
        if isinstance(result, list) and not result:
            raise ToolError("nenhum item retornado; o formato da fonte pode ter mudado")
        detail = f"{len(result)} itens" if isinstance(result, list) else "-"
        return [name, "OK", f"{elapsed:.2f}s", detail]
    except FutureTimeout:
        return [name, "FALHA", f"{deadline:.0f}s", f"sem resposta em {deadline:.0f}s"]
    except Exception as exc:
        return [name, "FALHA", f"{time.monotonic() - started:.2f}s", str(exc)]


def run_doctor(timeout: float, ixbr: str, sources: list[str] | None = None,
               deadline: float = DOCTOR_DEADLINE) -> tuple[bool, list[list[str]]]:
    """Testa as fontes externas em paralelo, cada uma com prazo total `deadline`."""
    names = sources or DOCTOR_SOURCES
    for name in names:
        if name not in DOCTOR_SOURCES:
            raise ToolError(f"Fonte desconhecida: {name}. Use: {', '.join(DOCTOR_SOURCES)}")
    started = time.monotonic()
    futures = {name: _doctor_pool.submit(doctor_check, name, timeout, ixbr) for name in names}
    rows = [_doctor_row(name, started, futures[name], deadline) for name in names]
    return all(row[1] == "OK" for row in rows), rows


def cmd_doctor(args: argparse.Namespace) -> int:
    ok, rows = run_doctor(args.timeout, args.ixbr)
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


def split_prefix_args(values: list[str] | None) -> tuple[list[str], list[str]]:
    """'--own-prefix a,b --own-prefix c' -> (ipv4, ipv6)."""
    v4: list[str] = []
    v6: list[str] = []
    for value in values or []:
        for item in re.split(r"[\s,]+", value):
            if not item:
                continue
            try:
                network = ipaddress.ip_network(item, strict=False)
            except ValueError as exc:
                raise ToolError(f"Prefixo invalido: {item}") from exc
            (v4 if network.version == 4 else v6).append(str(network))
    return v4, v6


def build_spec(payload: dict[str, Any], data: dict[str, Any] | None,
               profile: "perfil.Profile | None" = None) -> bgpgen.SessionSpec:
    """Monta o SessionSpec a partir do formulario (web) ou dos argumentos (CLI)."""
    own_v4, own_v6 = split_prefix_args([str(payload.get("own_prefixes") or "")])
    session = str(payload.get("session_type") or "customer")
    data = data or {}

    def number(key: str) -> int | None:
        value = payload.get(key)
        if value in (None, ""):
            return None
        try:
            parsed = int(value)
        except (TypeError, ValueError) as exc:
            raise bgpgen.SpecError(f"{key} deve ser um numero") from exc
        if parsed <= 0:
            raise bgpgen.SpecError(f"{key} deve ser maior que zero")
        return parsed

    return bgpgen.SessionSpec(
        vendor=str(payload.get("vendor") or ""),
        session_type=session,
        local_asn=payload.get("local_asn") or "",  # validado em build_plan
        peer_asn=payload.get("peer_asn") or data.get("asn") or "",
        peer_name=str(payload.get("peer_name") or data.get("name") or ""),
        neighbor_v4=payload.get("neighbor_v4") or None,
        neighbor_v6=payload.get("neighbor_v6") or None,
        md5=payload.get("md5") or None,
        prefixes_v4=list(data.get("prefixes_v4") or []),
        prefixes_v6=list(data.get("prefixes_v6") or []),
        own_prefixes_v4=own_v4,
        own_prefixes_v6=own_v6,
        max_prefix_v4=number("max_prefix_v4"),
        max_prefix_v6=number("max_prefix_v6"),
        export_mode=str(payload.get("export_mode") or "full"),
        accept_default=bool(payload.get("accept_default")),
        rpki=payload.get("rpki", True) not in (False, "false", "0", 0),
        as_set=", ".join(data.get("as_sets") or []) or None,
        name_prefix=str(payload.get("name_prefix", bgpgen.DEFAULT_OBJECT_PREFIX) or ""),
        include_shared=payload.get("include_shared", True) not in (False, "false", "0", 0),
        short_name=str(payload.get("short_name") or ""),
        role_policies=str(payload.get("role_policies") or "auto"),
        profile=profile if str(payload.get("vendor") or "") == "junos" else None,
        community_id=number("community_id"),
        blackhole=payload.get("blackhole", True) not in (False, "false", "0", 0),
        shutdown=payload.get("shutdown", False) in (True, "true", "1", 1),
        cone_asns=[int(m[2:]) for m in (str(x).upper() for x in data.get("members") or [])
                   if re.fullmatch(r"AS\d{1,10}", m)],
    )


def needs_irr(session_type: str) -> bool:
    return session_type in {"customer", "peer"}


def cmd_gen_config(args: argparse.Namespace) -> int:
    use_color = args.color
    data = collect_session_data(
        args.asn, args.timeout, as_set=args.as_set, max_members=args.max_members,
        with_prefixes=needs_irr(args.type),
    )
    if data["too_large"] and needs_irr(args.type):
        for warning in data["warnings"]:
            print(color(f"Aviso: {warning}", YELLOW, use_color), file=sys.stderr)
        raise ToolError("AS-SET grande demais para gerar prefix-list; use --max-members para forcar")
    payload = {
        "vendor": args.vendor,
        "session_type": args.type,
        "local_asn": args.local_asn,
        "peer_asn": data["asn"],
        "peer_name": args.peer_name,
        "neighbor_v4": args.neighbor_v4,
        "neighbor_v6": args.neighbor_v6,
        "md5": args.md5,
        "own_prefixes": ",".join(args.own_prefix or []),
        "max_prefix_v4": args.max_prefix_v4 or suggested_max_prefix(data)[args.type]["ipv4"],
        "max_prefix_v6": args.max_prefix_v6 or suggested_max_prefix(data)[args.type]["ipv6"],
        "export_mode": args.export,
        "accept_default": args.accept_default,
        "rpki": not args.no_rpki,
        "name_prefix": args.name_prefix,
        "include_shared": not args.no_shared,
        "short_name": args.short_name,
        "role_policies": args.role_policies,
        "community_id": args.community_id,
        "blackhole": not args.no_blackhole,
        "shutdown": args.shutdown,
    }
    try:
        profile = perfil.Profile.load(args.profile) if args.profile else None
        if profile and args.vendor != "junos":
            print(color("Aviso: perfil ignorado (so vale para Junos)", YELLOW, use_color), file=sys.stderr)
        result = bgpgen.generate(build_spec(payload, data, profile))
    except bgpgen.SpecError as exc:
        raise ToolError(str(exc)) from exc

    if args.json:
        print_json({"lookup": {k: v for k, v in data.items() if k != "warnings"}, **result,
                    "warnings": data["warnings"] + result["warnings"]})
        return 0
    if args.output:
        with open(args.output, "w", encoding="utf-8") as file:
            file.write(result["config"])
    else:
        sys.stdout.write(result["config"])
    err = sys.stderr
    print(color(f"\n{data['asn']} {data['name']} - fonte: {data['source']}", BOLD, use_color), file=err)
    if needs_irr(args.type):
        print(
            f"IRR: {len(data['members'])} ASN(s), {len(data['prefixes_v4'])} prefixo(s) IPv4, "
            f"{len(data['prefixes_v6'])} IPv6", file=err,
        )
    for warning in data["warnings"] + result["warnings"]:
        print(color(f"Aviso: {warning}", YELLOW, use_color), file=err)
    print(color("Antes de aplicar, garanta:", BOLD, use_color), file=err)
    for item in result["checklist"]:
        print(f"  - {item}", file=err)
    print(color("Como aplicar com rollback:", BOLD, use_color), file=err)
    for number, step in enumerate(result["apply_steps"], start=1):
        print(f"  {number}. {step}", file=err)
    if args.output:
        print(color(f"Configuracao salva em {args.output}", GREEN, use_color), file=err)
    return 0


class WebHandler(BaseHTTPRequestHandler):
    """Interface web: formulario + API JSON. Sem estado entre requisicoes."""

    server_version = "asn-toolkit"
    timeout_seconds = 12.0
    max_members = DEFAULT_MAX_SET_MEMBERS
    profile: "perfil.Profile | None" = None
    snapshot_path = ".asn-toolkit-last.json"
    doctor_ixbr = "sp"
    MAX_BODY = 8 * 1024 * 1024

    def log_message(self, fmt: str, *values: Any) -> None:
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % values))

    def send_body(self, status: int, body: bytes, content_type: str,
                  headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; img-src data:; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'",
        )
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status: int, data: Any) -> None:
        self.send_body(status, json.dumps(data).encode(), "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802
        path = urllib.parse.urlsplit(self.path).path
        if path in ("/", "/index.html"):
            self.send_body(200, webui.PAGE.encode(), "text/html; charset=utf-8")
        elif path == "/api/meta":
            self.send_json(200, {
                "vendors": bgpgen.VENDORS,
                "session_types": bgpgen.SESSION_TYPES,
                "export_modes": bgpgen.EXPORT_MODES,
                "profile": profile_summary(self.profile),
                "version": package_version(),
                "transit_asns": bgpgen.TRANSIT_ASNS,
                "max_cone_asns": bgpgen.MAX_CONE_ASNS,
                "doctor_sources": DOCTOR_SOURCES,
                "doctor_deadline": DOCTOR_DEADLINE,
            })
        elif path == "/api/overview":
            self.send_json(200, api_overview(self.snapshot_path))
        elif path == "/api/dashboard":
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            asn = (query.get("asn") or [""])[0].strip()
            if not asn and self.profile is not None:
                asn = str(self.profile.local_asn)
            if not asn:
                self.send_json(200, {"available": False, "reason": "sem perfil do roteador; informe um ASN"})
                return
            try:
                data = cached_dashboard(asn, self.timeout_seconds, self.max_members,
                                        refresh=(query.get("refresh") or [""])[0] == "1")
                self.send_json(200, apply_accepted_no_roa(data, self.profile))
            except ToolError as exc:
                self.send_json(400, {"error": str(exc)})
        elif path == "/api/report.md":
            snapshot = load_snapshot(self.snapshot_path)
            if not snapshot or not isinstance(snapshot.get("results"), list):
                self.send_json(404, {"error": "snapshot nao encontrado"})
                return
            self.send_body(200, render_report(snapshot, []).encode(), "text/markdown; charset=utf-8",
                           {"Content-Disposition": 'attachment; filename="asn-toolkit-relatorio.md"'})
        else:
            self.send_json(404, {"error": "nao encontrado"})

    def read_payload(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > self.MAX_BODY:
            raise ToolError("Requisicao vazia ou grande demais")
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            raise ToolError("Envie JSON")
        payload = json.loads(self.rfile.read(length))
        if not isinstance(payload, dict):
            raise ToolError("JSON deve ser um objeto")
        return payload

    def do_POST(self) -> None:  # noqa: N802
        path = urllib.parse.urlsplit(self.path).path
        if path == "/api/doctor":  # {} testa todas; {"source": "IX.br"} so uma (o painel pede uma por vez)
            try:
                has_body = int(self.headers.get("Content-Length") or 0) > 0
                source = str(self.read_payload().get("source") or "") if has_body else ""
                ok, rows = run_doctor(self.timeout_seconds, self.doctor_ixbr, [source] if source else None)
            except (ToolError, json.JSONDecodeError, ValueError) as exc:
                self.send_json(400, {"error": str(exc)})
                return
            self.send_json(200, {"ok": ok, "checks": [
                {"name": r[0], "ok": r[1] == "OK", "time": r[2], "detail": r[3]} for r in rows]})
            return
        try:
            payload = self.read_payload()
            if path == "/api/lookup":
                self.send_json(200, api_lookup(payload, self.timeout_seconds, self.max_members))
            elif path == "/api/asn":
                self.send_json(200, api_asn_info(payload, self.timeout_seconds, self.max_members))
            elif path == "/api/asn/detail":
                self.send_json(200, cached_asn_detail(payload, self.timeout_seconds))
            elif path == "/api/generate":
                self.send_json(200, api_generate(payload, self.profile if payload.get("use_profile") else None))
            else:
                self.send_json(404, {"error": "nao encontrado"})
        except (ToolError, bgpgen.SpecError, json.JSONDecodeError, ValueError) as exc:
            self.send_json(400, {"error": str(exc)})


def package_version() -> str | None:
    try:
        from importlib.metadata import PackageNotFoundError, version
        return version("asn-toolkit")
    except (ImportError, PackageNotFoundError):
        return None


def api_overview(snapshot_path: str) -> dict[str, Any]:
    """Resumo do ultimo check-meus-blocos para o painel. Nao consulta a rede."""
    snapshot = load_snapshot(snapshot_path)
    if not snapshot or not isinstance(snapshot.get("results"), list):
        return {"available": False, "snapshot_path": snapshot_path}
    rows: list[dict[str, Any]] = []
    for item in snapshot["results"]:
        if not isinstance(item, dict):
            continue
        entry = item.get("entry") if isinstance(item.get("entry"), dict) else {}
        if item.get("error"):
            rows.append({"prefix": str(entry.get("prefix") or "-"), "name": str(entry.get("name") or ""),
                         "severity": "error", "error": str(item["error"])})
            continue
        visibility = item.get("upstream_visibility")
        pairs = [(str(asn), count) for asn, count in (visibility.items() if isinstance(visibility, dict) else [])
                 if isinstance(count, int)]
        top = sorted(pairs, key=lambda pair: (-pair[1], pair[0]))
        alerts = [str(a) for a in item.get("alerts") or []]
        rows.append({
            "prefix": str(item.get("prefix") or "-"),
            "name": str(entry.get("name") or ""),
            "origin": item.get("expected_origin"),
            "origins": item.get("origins") or [],
            "rpki": str(item.get("rpki_status") or "unknown"),
            "irr": str(item.get("irr_status") or "unknown"),
            "severity": str(item.get("severity") or "ok"),
            "alerts": alert_labels(alerts),
            "upstream_alert": any(a.startswith(("upstream_inesperado:", "upstream_esperado_ausente:"))
                                  for a in alerts),
            "upstreams": [[asn, count] for asn, count in top],
        })
    family = Counter()
    for row in rows:
        try:
            family[ipaddress.ip_network(row["prefix"], strict=False).version] += 1
        except ValueError:
            pass
    return {
        "available": True,
        "snapshot_path": snapshot_path,
        "generated_at": snapshot.get("generated_at"),
        "config": snapshot.get("config"),
        "ipv4": family[4],
        "ipv6": family[6],
        "upstreams": sorted({asn for row in rows for asn, _ in row.get("upstreams", [])}),
        "results": rows,
    }


def rdap_summary(data: dict[str, Any]) -> dict[str, Any]:
    """Campos uteis de uma resposta RDAP de autnum (dono, pais, datas)."""
    def vcard_name(entity: dict[str, Any]) -> str:
        vcard = entity.get("vcardArray")
        if isinstance(vcard, list) and len(vcard) > 1 and isinstance(vcard[1], list):
            for item in vcard[1]:
                if isinstance(item, list) and len(item) > 3 and item[0] == "fn":
                    return str(item[3])
        return ""

    owner = ""
    for entity in data.get("entities") or []:
        if isinstance(entity, dict) and "registrant" in (entity.get("roles") or []):
            owner = vcard_name(entity)
            if owner:
                break
    events = {str(e.get("eventAction")): str(e.get("eventDate", ""))[:10]
              for e in data.get("events") or [] if isinstance(e, dict)}
    return {
        "handle": str(data.get("handle") or ""),
        "name": str(data.get("name") or ""),
        "owner": owner,
        "country": str(data.get("country") or ""),
        "registered": events.get("registration", ""),
        "changed": events.get("last changed", ""),
    }


ASN_INFO_MAX_LIST = 5000  # itens por lista enviados ao navegador
# Consultas por prefixo (RPKI e visibilidade no RIPEstat) e nomes de vizinhos:
# acima disso a pagina so mostra a lista, sem o detalhe (ASN de operadora).
ASN_INFO_MAX_DETAIL = 120
ASN_INFO_MAX_NAMES = 60
# Visibilidade de um prefixo = fracao dos pares full table do RIS que o veem.
VISIBILITY_GLOBAL = 90.0
VISIBILITY_LOW = 10.0


def get_asn_neighbours(asn: str, timeout: float) -> list[dict[str, Any]]:
    """Vizinhos vistos no RIS: left = operadora (mais perto do coletor), right = cliente."""
    data = fetch_json(ripe_url("asn-neighbours", asn), timeout).data.get("data", {})
    kinds = {"left": "provider", "right": "customer"}
    out = []
    for item in data.get("neighbours") or []:
        try:
            number = int(item.get("asn"))
        except (TypeError, ValueError):
            continue
        out.append({"asn": f"AS{number}", "type": kinds.get(str(item.get("type")), "uncertain"),
                    "v4": int(item.get("v4_peers") or 0), "v6": int(item.get("v6_peers") or 0),
                    "power": int(item.get("power") or 0)})
    return sorted(out, key=lambda x: (-x["power"], int(x["asn"][2:])))


def get_routing_status(asn: str, timeout: float) -> dict[str, Any]:
    data = fetch_json(ripe_url("routing-status", asn), timeout).data.get("data", {})
    space = data.get("announced_space") or {}
    vis = data.get("visibility") or {}

    def ratio(family: str) -> float | None:
        item = vis.get(family) or {}
        total = item.get("total_ris_peers") or 0
        return round(100.0 * (item.get("ris_peers_seeing") or 0) / total, 1) if total else None

    return {
        "first_seen": ((data.get("first_seen") or {}).get("time") or "")[:10],
        "ips_v4": int((space.get("v4") or {}).get("ips") or 0),
        "s48_v6": int((space.get("v6") or {}).get("48s") or 0),
        "visibility_v4": ratio("v4"),
        "visibility_v6": ratio("v6"),
    }


def get_as_holder(asn: str, timeout: float) -> str:
    return str(fetch_json(ripe_url("as-overview", asn), timeout).data.get("data", {}).get("holder") or "")


def get_prefix_visibility(prefix: str, timeout: float) -> float | None:
    """% dos pares full table do RIS que veem o prefixo."""
    data = fetch_json(ripe_url("visibility", prefix), timeout).data.get("data", {})
    family = "ipv6" if ":" in prefix else "ipv4"
    total = missing = 0
    for item in data.get("visibilities") or []:
        total += int(item.get(f"{family}_full_table_peer_count") or 0)
        missing += len(item.get(f"{family}_full_table_peers_not_seeing") or [])
    return round(100.0 * (total - missing) / total, 1) if total else None


def peeringdb_facilities(net_id: int, timeout: float) -> list[dict[str, Any]]:
    url = "https://www.peeringdb.com/api/netfac?" + urllib.parse.urlencode({"net_id": net_id})
    rows = fetch_json(url, timeout).data.get("data", [])
    return sorted(({"name": str(x.get("name") or ""), "city": str(x.get("city") or ""),
                    "country": str(x.get("country") or "")} for x in rows if isinstance(x, dict)),
                  key=lambda x: (x["country"], x["city"], x["name"].lower()))


def rpki_validate_many(prefixes: list[str], origin: int, timeout: float) -> dict[str, str]:
    """Validacao de origem (RFC 6811) com as ROAs que o IRRd da NTT publica como fonte RPKI.

    Uma consulta GraphQL para varios prefixos (aliases), em vez de uma por prefixo no RIPEstat.
    """
    out: dict[str, str] = {}
    for start in range(0, len(prefixes), 50):
        chunk = prefixes[start:start + 50]
        query = "{ " + " ".join(
            'p%d: rpslObjects(ipLessSpecific: %s, sources: ["RPKI"]) '
            "{ ... on RPSLRoute { asn rpkiMaxLength prefixLength } "
            "... on RPSLRoute6 { asn rpkiMaxLength prefixLength } }" % (i, json.dumps(p))
            for i, p in enumerate(chunk)) + " }"
        data = irr_graphql(query, timeout)
        for i, prefix in enumerate(chunk):
            length = ipaddress.ip_network(prefix, strict=False).prefixlen
            roas = [r for r in data.get(f"p{i}") or [] if r.get("asn") is not None]
            if not roas:
                out[prefix] = "unknown"
            elif any(int(r["asn"]) == origin and origin != 0
                     and length <= int(r.get("rpkiMaxLength") or r.get("prefixLength") or 0) for r in roas):
                out[prefix] = "valid"
            else:
                out[prefix] = "invalid"
    return out


def is_bogon_prefix(prefix: str) -> bool:
    try:
        network = ipaddress.ip_network(prefix, strict=False)
    except ValueError:
        return False
    source = bgpgen.BOGONS_V4 if network.version == 4 else bgpgen.BOGONS_V6
    return any(network.overlaps(ipaddress.ip_network(b)) for b in source)



def api_asn_info(payload: dict[str, Any], timeout: float, max_members: int) -> dict[str, Any]:
    """Tudo sobre um ASN para o painel: IRR, anuncios (RIPEstat), PeeringDB e RDAP."""
    raw = str(payload.get("asn") or "").strip()
    if not re.fullmatch(r"(?:AS)?\d{1,10}", raw, re.I):
        raise ToolError("Informe um ASN, ex: AS64500")
    asn = normalize_asn(raw)
    number = int(asn[2:])
    warnings: list[str] = []

    def guarded(label: str, fn: Any, default: Any) -> Any:
        try:
            return fn()
        except (ToolError, OSError, ValueError) as exc:
            if "HTTP 404" in str(exc):
                warnings.append(f"{label}: nada encontrado para {asn}")
            else:
                warnings.append(f"{label} indisponivel: {exc}")
            return default

    # AS-SETs do ASN no IRR (nem sempre o do PeeringDB e o unico ou o mais completo).
    irr_sets = guarded("IRR (AS-SETs)", lambda: irr_as_set_details(asn, timeout), [])
    with ThreadPoolExecutor(max_workers=7) as pool:
        f_nb = pool.submit(guarded, "RIPEstat (vizinhos)", lambda: get_asn_neighbours(asn, timeout), [])
        f_rs = pool.submit(guarded, "RIPEstat (visibilidade)", lambda: get_routing_status(asn, timeout), {})
        f_irr = pool.submit(guarded, "IRR", lambda: collect_session_data(
            asn, timeout, max_members=max_members, extra_sets=[x["name"] for x in irr_sets]), None)
        f_own = pool.submit(guarded, "IRR (route objects)",
                            lambda: irr_prefixes("asnPrefixes", f"asns: [{number}]", timeout), ([], []))
        # announced-prefixes do RIPEstat e lento para ASNs grandes: espera mais que o timeout padrao.
        f_ann = pool.submit(guarded, "RIPEstat", lambda: get_announced_prefixes(asn, max(timeout, 30.0)), [])
        f_rdap = pool.submit(guarded, "RDAP", lambda: rdap_summary(rdap_lookup(asn, timeout)), {})
        f_src = pool.submit(guarded, "IRR (fontes)", lambda: irr_route_sources([asn], timeout), {})
        irr, (own_v4, own_v6), announced, rdap = f_irr.result(), f_own.result(), f_ann.result(), f_rdap.result()
        route_sources = f_src.result()
        neighbours, routing = f_nb.result(), f_rs.result()

    irr = irr or {"name": "", "as_sets": [], "members": [], "prefixes_v4": [], "prefixes_v6": [],
                  "too_large": False, "source": "", "peeringdb": {}, "warnings": []}
    warnings = irr.get("warnings", []) + warnings
    pdb = irr.get("peeringdb") or {}
    ixs: list[dict[str, Any]] = []
    if pdb.get("id"):
        lans = guarded("PeeringDB (IXs)", lambda: peeringdb_ix_lans(int(pdb["id"]), timeout), [])
        ixs = sorted(({"name": str(x.get("name") or ""), "ipv4": x.get("ipaddr4") or "", "ipv6": x.get("ipaddr6") or "",
                       "speed": int(x.get("speed") or 0), "rs_peer": bool(x.get("is_rs_peer"))}
                      for x in lans if isinstance(x, dict)), key=lambda x: x["name"].lower())

    if pdb.get("id"):
        facilities = guarded("PeeringDB (facilidades)", lambda: peeringdb_facilities(int(pdb["id"]), timeout), [])
    else:
        facilities = []
    detail = announced[:ASN_INFO_MAX_DETAIL]
    rpki = guarded("RPKI (ROAs)", lambda: rpki_validate_many(detail, number, timeout), {}) if detail else {}

    own = set(own_v4) | set(own_v6)
    cone_set = set(irr.get("prefixes_v4") or []) | set(irr.get("prefixes_v6") or [])
    registered = own | cone_set
    announced_rows = [{"prefix": p, "in_irr": p in registered} for p in announced]
    announced_set = set(announced)
    own_rows = []
    for p in own_v4 + own_v6:
        info = route_sources.get(p) or {"sources": [], "rpki": ""}
        own_rows.append({
            "prefix": p, "announced": p in announced_set, "sources": info["sources"], "rpki": info["rpki"],
            "weak": bool(info["sources"]) and info["rpki"] != "valid"
            and not IRR_AUTHORITATIVE & set(info["sources"]),
        })

    def capped(items: list[Any]) -> list[Any]:
        return items[:ASN_INFO_MAX_LIST]

    pdb_sets = parse_irr_as_sets(pdb.get("irr_as_set"))
    details = {x["name"]: x for x in irr_sets}
    missing = [name for name in pdb_sets if name not in details]
    if missing and not irr.get("too_large"):
        for item in guarded("IRR (AS-SET do PeeringDB)", lambda: irr_as_set_details(asn, timeout, missing), []):
            details[item["name"]] = item
    set_rows = [{"name": name, "sources": (details.get(name) or {}).get("sources") or [],
                 "members_total": len((details.get(name) or {}).get("members") or []) if name in details else None,
                 "peeringdb": name in pdb_sets}
                for name in irr.get("as_sets") or []]
    others = [x for x in irr_sets if x["name"] not in pdb_sets]
    if pdb_sets and others and all(n in details for n in pdb_sets):
        pdb_total = sum(len((details.get(n) or {}).get("members") or []) for n in pdb_sets if n in details)
        bigger = [x for x in others if len(x["members"]) > pdb_total]
        if bigger:
            warnings.append(
                f"PeeringDB aponta {', '.join(pdb_sets)}, mas no IRR "
                + ", ".join(f"{x['name']} tem {len(x['members'])} ASNs" for x in bigger)
                + ": operadora que monta o filtro pelo PeeringDB nao ve esses ASNs"
            )
    in_sets = {m: [x["name"] for x in irr_sets if m in x["members"]] for m in irr.get("members") or []}
    member_rows = [{"asn": m, "sets": in_sets.get(m) or []} for m in irr.get("members") or []]

    family = lambda items, v: sum(1 for p in items if (":" in p) == (v == 6))  # noqa: E731
    # So o que e do proprio ASN: o aviso de fonte fraca do cone (prefixos de clientes do AS-SET) e do gerador.
    warnings = [w for w in warnings if "Continuam aceitos, mas essas fontes" not in w]
    weak_rows = [row for row in own_rows if row["weak"]]
    weak = {row["prefix"] for row in weak_rows}
    if weak_rows:
        warnings.append(own_weak_warning(asn, weak_rows))
    prefix_rows = []
    for p in announced:
        # A visibilidade chega depois, por /api/asn/detail.
        prefix_rows.append({"prefix": p, "rpki": rpki.get(p, ""), "route_object": p in own,
                            "in_irr": p in registered, "bogon": is_bogon_prefix(p)})
    for n in neighbours:
        n["name"] = ""
    return {
        "asn": asn,
        "name": irr.get("name") or rdap.get("name") or "",
        "peeringdb": {k: pdb.get(k) for k in ("info_type", "policy_general", "website",
                                               "info_prefixes4", "info_prefixes6") if pdb.get(k)},
        "rdap": rdap,
        "as_sets": irr.get("as_sets") or [],
        "as_set_rows": set_rows,
        "members": capped(irr.get("members") or []),
        "member_rows": capped(member_rows),
        "members_total": len(irr.get("members") or []),
        "too_large": bool(irr.get("too_large")),
        "cone_v4": len(irr.get("prefixes_v4") or []),
        "cone_v6": len(irr.get("prefixes_v6") or []),
        "cone": capped((irr.get("prefixes_v4") or []) + (irr.get("prefixes_v6") or [])),
        "own_v4": len(own_v4),
        "own_v6": len(own_v6),
        "route_objects": capped(own_rows),
        "announced_v4": family(announced, 4),
        "announced_v6": family(announced, 6),
        "announced": capped(announced_rows),
        "announced_without_irr": sum(1 for row in announced_rows if not row["in_irr"]),
        "ixs": ixs,
        "facilities": facilities,
        "neighbours": capped(neighbours),
        "prefix_rows": capped(prefix_rows),
        "weak_irr": sorted(weak),
        "routing": routing,
        "detail_limit": ASN_INFO_MAX_DETAIL,
        "thresholds": {"global": VISIBILITY_GLOBAL, "low": VISIBILITY_LOW},
        "max_list": ASN_INFO_MAX_LIST,
        "warnings": warnings,
    }


def own_weak_warning(asn: str, rows: list[dict[str, Any]]) -> str:
    names = sorted({n for row in rows for n in row["sources"]})
    sample = ", ".join(row["prefix"] for row in rows[:5]) + (f" e mais {len(rows) - 5}" if len(rows) > 5 else "")
    return (f"{len(rows)} route object(s) de {asn} so em {'/'.join(names)} e sem ROA: {sample}. "
            "Essas fontes nao conferem o dono do bloco; crie a ROA no RPKI")


def apply_accepted_no_roa(data: dict[str, Any], profile: "perfil.Profile | None") -> dict[str, Any]:
    """No painel do proprio AS, marca os prefixos sem ROA aceitos no perfil e tira o alerta deles."""
    accepted = profile.accepted_no_roa if profile is not None else {}
    if not accepted or data.get("asn") != f"AS{profile.local_asn}" or not isinstance(data.get("info"), dict):
        return data
    data = json.loads(json.dumps(data))  # nao mexe no objeto que esta em cache
    info = data["info"]
    for row in info.get("route_objects") or []:
        if row["prefix"] in accepted:
            row["accepted"] = accepted[row["prefix"]]
    for row in info.get("prefix_rows") or []:
        if row["prefix"] in accepted:
            row["accepted"] = accepted[row["prefix"]]
    info["weak_irr"] = [p for p in info.get("weak_irr") or [] if p not in accepted]
    old = own_weak_warning(info["asn"], [r for r in info.get("route_objects") or [] if r.get("weak")]) \
        if any(r.get("weak") for r in info.get("route_objects") or []) else None
    warnings = [w for w in info.get("warnings") or [] if w != old]
    still = [r for r in info.get("route_objects") or [] if r.get("weak") and r["prefix"] not in accepted]
    if old is not None and still:
        warnings.append(own_weak_warning(info["asn"], still))
    info["warnings"] = warnings
    info["accepted_no_roa"] = [{"prefix": p, "reason": r} for p, r in sorted(accepted.items())]
    return data


def api_asn_detail(payload: dict[str, Any], timeout: float) -> dict[str, Any]:
    """Segunda etapa da consulta de ASN: visibilidade por prefixo e nomes dos vizinhos.

    Muitas consultas pequenas ao RIPEstat; poucas em paralelo, porque ele segura
    quem manda rajada.
    """
    raw = str(payload.get("asn") or "").strip()
    if not re.fullmatch(r"(?:AS)?\d{1,10}", raw, re.I):
        raise ToolError("Informe um ASN, ex: AS64500")
    asn = normalize_asn(raw)
    prefixes: list[str] = []
    for item in (payload.get("prefixes") or [])[:ASN_INFO_MAX_DETAIL]:
        try:
            prefixes.append(str(ipaddress.ip_network(str(item), strict=False)))
        except ValueError:
            continue
    asns = [normalize_asn(a) for a in (payload.get("asns") or [])[:ASN_INFO_MAX_NAMES]
            if re.fullmatch(r"(?:AS)?\d{1,10}", str(a), re.I)]
    per_call = max(timeout, 20.0)

    def quiet(fn: Any) -> Any:
        try:
            return fn()
        except (ToolError, OSError, ValueError):
            return None

    def holder(a: str) -> str | None:
        """Nome do AS; None = o RIPEstat falhou duas vezes (diferente de AS sem nome, que e "")."""
        for _ in range(2):  # o RIPEstat recusa ou segura consultas quando recebe muitas de uma vez
            name = quiet(lambda: get_as_holder(a, per_call))
            if name is not None:
                return name
        return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        # Nomes primeiro: sao poucos e aparecem logo na tela de vizinhos.
        f_names = {a: pool.submit(holder, a) for a in asns}
        f_vis = {p: pool.submit(quiet, lambda p=p: get_prefix_visibility(p, per_call)) for p in prefixes}
        found = {a: f.result() for a, f in f_names.items()}
        visibility = {p: f.result() for p, f in f_vis.items()}
    return {
        "asn": asn,
        "visibility": visibility,
        "names": {a: name or "" for a, name in found.items()},
        "failed": {"visibility": sum(1 for v in visibility.values() if v is None),
                   "names": sum(1 for name in found.values() if name is None)},
    }


def api_lookup(payload: dict[str, Any], timeout: float, max_members: int) -> dict[str, Any]:
    asn = str(payload.get("asn") or "").strip()
    if not re.fullmatch(r"(?:AS)?\d{1,10}", asn, re.I):
        raise ToolError("Informe um ASN, ex: AS64500")
    session = str(payload.get("session_type") or "customer")
    data = collect_session_data(
        asn, timeout, as_set=(str(payload.get("as_set") or "").strip() or None),
        max_members=max_members, with_prefixes=needs_irr(session),
    )
    data["suggested_max_prefix"] = suggested_max_prefix(data)
    return data


DASHBOARD_DAYS = 365  # 2 anos de atividade levam ~60 s no RIPEstat; 1 ano leva ~8 s
DASHBOARD_TTL = 600.0  # segundos que o painel reaproveita os dados de um ASN
DASHBOARD_PARTIAL_TTL = 60.0  # resultado com fonte fora do ar: tenta de novo logo
_dashboard_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_dashboard_lock = threading.Lock()


def get_update_activity(asn: str, start: dt.date, days: int, timeout: float) -> list[int | None]:
    """Anuncios BGP por dia vistos pelo RIS (bgp-update-activity). None = dia sem amostra."""
    url = "https://stat.ripe.net/data/bgp-update-activity/data.json?" + urllib.parse.urlencode({
        "resource": asn, "starttime": start.isoformat() + "T00:00", "min_sampling_period": 86400,
        "max_samples": days + 5})
    by_day: dict[str, int] = {}
    for item in fetch_json(url, timeout).data.get("data", {}).get("updates") or []:
        if isinstance(item, dict) and isinstance(item.get("starttime"), str):
            count = item.get("announcements")
            by_day[item["starttime"][:10]] = count if isinstance(count, int) else 0
    return [by_day.get((start + dt.timedelta(days=i)).isoformat()) for i in range(days)]


def get_prefix_count_history(asn: str, timeout: float) -> dict[int, list[tuple[str, int]]]:
    """Pontos de mudanca da contagem de prefixos anunciados (prefix-count), por familia."""
    data = fetch_json(ripe_url("prefix-count", asn), timeout).data.get("data", {})
    out: dict[int, list[tuple[str, int]]] = {}
    for version in (4, 6):
        points = [(str(p["timestamp"])[:10], p["prefixes"]) for p in data.get(f"ipv{version}") or []
                  if isinstance(p, dict) and isinstance(p.get("prefixes"), int) and p.get("timestamp")]
        out[version] = sorted(points)
    return out


def daily_steps(points: list[tuple[str, int]], start: dt.date, days: int) -> list[int | None]:
    """Expande pontos de mudanca em um valor por dia (o ultimo ponto ate aquele dia)."""
    out: list[int | None] = []
    value: int | None = None
    index = 0
    for i in range(days):
        day = (start + dt.timedelta(days=i)).isoformat()
        while index < len(points) and points[index][0] <= day:
            value = points[index][1]
            index += 1
        out.append(value)
    return out


def api_dashboard(asn_value: str, timeout: float, max_members: int, today: dt.date | None = None) -> dict[str, Any]:
    """Visao geral de um ASN: series do RIPEstat (12 meses) + tudo de api_asn_info."""
    raw = str(asn_value or "").strip()
    if not re.fullmatch(r"(?:AS)?\d{1,10}", raw, re.I):
        raise ToolError("Informe um ASN, ex: AS64500")
    asn = normalize_asn(raw)
    today = today or dt.datetime.now(dt.timezone.utc).date()
    start = today - dt.timedelta(days=DASHBOARD_DAYS)  # o dia de hoje ainda nao fechou
    failed: list[str] = []
    per_call = max(timeout, 30.0)

    def guarded(label: str, fn: Any, default: Any) -> Any:
        try:
            return fn()
        except (ToolError, OSError, ValueError) as exc:
            failed.append(f"{label}: {exc}")
            return default

    with ThreadPoolExecutor(max_workers=3) as pool:
        f_up = pool.submit(guarded, "RIPEstat (atividade BGP)",
                           lambda: get_update_activity(asn, start, DASHBOARD_DAYS, per_call), None)
        f_pc = pool.submit(guarded, "RIPEstat (contagem de prefixos)",
                           lambda: get_prefix_count_history(asn, per_call), None)
        f_info = pool.submit(api_asn_info, {"asn": asn}, timeout, max_members)
        info = f_info.result()
        updates, counts = f_up.result(), f_pc.result()
    series: dict[str, list[int | None] | None] = {"updates": updates, "v4": None, "v6": None}
    changes: list[dict[str, Any]] = []
    if counts is not None:
        first = start.isoformat()
        for version in (4, 6):
            series[f"v{version}"] = daily_steps(counts[version], start, DASHBOARD_DAYS)
            before = None
            for day, value in counts[version]:
                if before is not None and value != before and day >= first:
                    changes.append({"date": day, "family": version, "before": before, "after": value})
                before = value
        changes.sort(key=lambda c: (c["date"], c["family"]))
    return {"available": True, "asn": asn, "start": start.isoformat(), "days": DASHBOARD_DAYS,
            "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "series": series, "changes": changes, "failed": failed, "info": info}


def cached_dashboard(asn_value: str, timeout: float, max_members: int, refresh: bool = False) -> dict[str, Any]:
    """api_dashboard com cache em memoria de DASHBOARD_TTL segundos por ASN."""
    key = normalize_asn(asn_value) if re.fullmatch(r"(?:AS)?\d{1,10}", str(asn_value).strip(), re.I) else ""
    with _dashboard_lock:  # uma montagem por vez: a pagina pode pedir de novo durante a primeira
        hit = _dashboard_cache.get(key)
        if hit and not refresh and time.monotonic() < hit[0]:
            return dict(hit[1], cached=True)
        data = api_dashboard(asn_value, timeout, max_members)
        info = data.get("info") or {}
        partial = bool(data.get("failed")) or any("indisponivel" in w for w in info.get("warnings") or [])
        _dashboard_cache[key] = (time.monotonic() + (DASHBOARD_PARTIAL_TTL if partial else DASHBOARD_TTL), data)
        return dict(data, cached=False)


_detail_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def cached_asn_detail(payload: dict[str, Any], timeout: float) -> dict[str, Any]:
    """api_asn_detail com o mesmo cache da Visao geral: 40-60 s de RIPEstat por consulta.

    payload["refresh"] (botao Buscar de novo) ignora o que esta guardado.
    """
    key = json.dumps([str(payload.get("asn") or "").upper(), payload.get("prefixes"), payload.get("asns")],
                     sort_keys=True)
    hit = _detail_cache.get(key)
    if hit and not payload.get("refresh") and time.monotonic() - hit[0] < DASHBOARD_TTL:
        return hit[1]
    data = api_asn_detail(payload, timeout)
    # Resultado parcial (visibilidade ou nome que o RIPEstat nao entregou) nao fica guardado.
    if not any(data.get("failed", {}).values()):
        if len(_detail_cache) > 64:
            _detail_cache.clear()
        _detail_cache[key] = (time.monotonic(), data)
    return data


def profile_summary(profile: "perfil.Profile | None") -> dict[str, Any] | None:
    if profile is None:
        return None
    return {"name": profile.name, "local_asn": profile.local_asn, "upstreams": sorted(profile.upstreams),
            "customer_id": profile.customer_id, "customer_base": profile.customer_base,
            "customers": sorted(set(profile.customers) | {n for names in profile.upstream_import_customers.values()
                                                         for n in names})}


def api_generate(payload: dict[str, Any], profile: "perfil.Profile | None" = None) -> dict[str, Any]:
    lookup = payload.get("lookup") or {}
    if not isinstance(lookup, dict):
        raise ToolError("lookup invalido")
    session = str(payload.get("session_type") or "customer")
    if needs_irr(session) and lookup.get("too_large"):
        raise ToolError("AS-SET grande demais para gerar prefix-list estatica")
    data = {
        "asn": lookup.get("asn"),
        "name": lookup.get("name"),
        "as_sets": [str(x) for x in lookup.get("as_sets") or []][:20],
        "prefixes_v4": [str(x) for x in lookup.get("prefixes_v4") or []] if needs_irr(session) else [],
        "prefixes_v6": [str(x) for x in lookup.get("prefixes_v6") or []] if needs_irr(session) else [],
        "members": [str(x) for x in lookup.get("members") or []][:5000],
    }
    return bgpgen.generate(build_spec(payload, data, profile))


def cmd_serve(args: argparse.Namespace) -> int:
    WebHandler.timeout_seconds = args.timeout
    WebHandler.max_members = args.max_members
    WebHandler.snapshot_path = args.snapshot
    WebHandler.doctor_ixbr = args.ixbr
    if args.profile:
        try:
            WebHandler.profile = perfil.Profile.load(args.profile)
        except bgpgen.SpecError as exc:
            raise ToolError(str(exc)) from exc
        print(f"Perfil do roteador: {WebHandler.profile.name} ({args.profile})", file=sys.stderr)
    try:
        server = ThreadingHTTPServer((args.host, args.port), WebHandler)
    except OSError as exc:
        raise ToolError(f"Nao foi possivel abrir {args.host}:{args.port}: {exc}") from exc
    shown = "localhost" if args.host in ("127.0.0.1", "0.0.0.0", "::") else args.host
    print(f"ASN Toolkit web em http://{shown}:{args.port}  (Ctrl+C para parar)", file=sys.stderr)
    if args.host not in ("127.0.0.1", "::1", "localhost"):
        print(
            color("Aviso: sem autenticacao. Exponha so em rede confiavel ou atras de um proxy com login.",
                  YELLOW, args.color),
            file=sys.stderr,
        )
    try:
        server.serve_forever()
    finally:
        server.server_close()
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

    gen = sub.add_parser(
        "gen-config", parents=[common],
        help="gera a configuracao BGP de uma sessao a partir do IRR (Huawei, Junos, IOS-XR, RouterOS, EOS, SR OS)",
    )
    gen.add_argument("asn", help="ASN do vizinho, ex: AS64500")
    gen.add_argument("--vendor", required=True, choices=list(bgpgen.VENDORS), help="fabricante do seu roteador")
    gen.add_argument("--type", default="customer", choices=list(bgpgen.SESSION_TYPES),
                     help="customer, peer, upstream ou ixrs (padrao: customer)")
    gen.add_argument("--local-asn", default=os.environ.get("ASN_TOOLKIT_LOCAL_ASN"),
                     help="seu ASN (ou variavel ASN_TOOLKIT_LOCAL_ASN; com --profile vem do perfil)")
    gen.add_argument("--profile", default=os.environ.get("ASN_TOOLKIT_PROFILE"),
                     help="perfil JSON do roteador (Junos): encaixa no padrao da caixa (env ASN_TOOLKIT_PROFILE)")
    gen.add_argument("--community-id", type=int,
                     help="com perfil: numero N da community do vizinho (LOCAL:base:N); cliente: a VLAN, "
                          "se o perfil usar customer_id=vlan; upstream: padrao o proximo livre")
    gen.add_argument("--neighbor-v4", help="IP IPv4 do vizinho")
    gen.add_argument("--neighbor-v6", help="IP IPv6 do vizinho")
    gen.add_argument("--md5", help="senha MD5 da sessao")
    gen.add_argument("--as-set", help="AS-SET a usar (padrao: o do PeeringDB)")
    gen.add_argument("--own-prefix", action="append",
                     default=[os.environ["ASN_TOOLKIT_OWN_PREFIXES"]] if os.environ.get("ASN_TOOLKIT_OWN_PREFIXES") else None,
                     help="seus blocos, separados por virgula; pode repetir (ou ASN_TOOLKIT_OWN_PREFIXES)")
    gen.add_argument("--export", default="full", choices=list(bgpgen.EXPORT_MODES),
                     help="o que anunciar para cliente: full, default ou partial (padrao: full)")
    gen.add_argument("--max-prefix-v4", type=int, help="limite de prefixos IPv4 (padrao: sugerido)")
    gen.add_argument("--max-prefix-v6", type=int, help="limite de prefixos IPv6 (padrao: sugerido)")
    gen.add_argument("--accept-default", action="store_true", help="upstream: aceitar rota default")
    gen.add_argument("--no-rpki", action="store_true", help="nao descartar rotas RPKI invalidas")
    gen.add_argument("--no-blackhole", action="store_true",
                     help="cliente: nao aceitar blackhole (community 65535:666, RFC 7999)")
    gen.add_argument("--shutdown", action="store_true",
                     help="gerar a sessao desativada (configura tudo, mas nao sobe; ex.: migracao)")
    gen.add_argument(
        "--name-prefix", default=os.environ.get("ASN_TOOLKIT_NAME_PREFIX", bgpgen.DEFAULT_OBJECT_PREFIX),
        help="prefixo opcional em todos os nomes, ex.: LAB (env ASN_TOOLKIT_NAME_PREFIX)",
    )
    gen.add_argument(
        "--short-name", default="",
        help="nome curto do vizinho nos objetos: BGP-<NOME>-v4, EXPORT-<NOME>-V4 (padrao AS<numero>)",
    )
    gen.add_argument(
        "--role-policies", choices=list(bgpgen.ROLE_POLICY_MODES), default="auto",
        help="Junos: criar ou usar as BGPVx-<TIPO>-IMPORT/FINAL existentes (auto: upstream usa as existentes)",
    )
    gen.add_argument(
        "--no-shared", action="store_true",
        help="omitir os objetos compartilhados (bogons, seus blocos...) ja aplicados no roteador",
    )
    gen.add_argument("--peer-name", help="descricao do vizinho (padrao: nome no PeeringDB)")
    gen.add_argument("--max-members", type=int, default=DEFAULT_MAX_SET_MEMBERS,
                     help=f"maximo de ASNs no AS-SET para gerar prefix-list (padrao: {DEFAULT_MAX_SET_MEMBERS})")
    gen.add_argument("--output", "-o", help="salva a configuracao no arquivo")
    gen.set_defaults(func=cmd_gen_config)

    serve = sub.add_parser("serve", parents=[common], help="abre o painel web (visao geral e gerador de configuracao)")
    serve.add_argument("--host", default="127.0.0.1", help="endereco de escuta (padrao: 127.0.0.1)")
    serve.add_argument("--port", type=int, default=8080, help="porta (padrao: 8080)")
    serve.add_argument("--profile", default=os.environ.get("ASN_TOOLKIT_PROFILE"),
                       help="perfil JSON do roteador (Junos) (env ASN_TOOLKIT_PROFILE)")
    serve.add_argument("--max-members", type=int, default=DEFAULT_MAX_SET_MEMBERS,
                       help=f"maximo de ASNs no AS-SET (padrao: {DEFAULT_MAX_SET_MEMBERS})")
    serve.add_argument("--snapshot", default=".asn-toolkit-last.json",
                       help="snapshot do check-meus-blocos mostrado no painel")
    serve.add_argument("--ixbr", default="sp", help="codigo IX.br usado no teste das fontes")
    serve.set_defaults(func=cmd_serve)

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
