"""Gerador de configuracao de sessao BGP por fabricante.

Modulo sem acesso a rede: recebe os dados ja coletados (prefixos do IRR,
ASNs, limites) e devolve a configuracao em texto. A politica e montada uma
vez de forma neutra (o que aceitar, o que marcar, o que anunciar) e cada
fabricante so traduz essa politica para a sua sintaxe.

Boas praticas aplicadas (RFC 7454, RFC 8212, MANRS):
- politica explicita de entrada e saida, com negacao no final;
- bloqueio de bogons, de rotas mais especificas que /24 e /48, de ASNs
  privados/reservados no AS-PATH e de rotas RPKI invalidas;
- bloqueio dos proprios blocos recebidos de volta;
- cliente e peer: so o que esta registrado no IRR;
- marcacao da origem da rota com large community (sobrescreve as large
  communities recebidas, para ninguem injetar a marcacao de cliente);
- anuncio para peer/upstream/IX apenas dos proprios blocos e das rotas de
  clientes;
- max-prefix com alerta em 90% e senha MD5 opcional;
- cliente: AS-PATH so com ASNs do cone dele, comecando pelo ASN do vizinho
  (first-AS), e sem grandes operadoras no caminho (vazamento de rota);
- cliente: blackhole (RFC 7999) - rota dentro dos blocos do cliente com a
  community 65535:666 e descartada localmente e marcada no-export.

Nomes seguem o padrao de operacao: uma sessao por familia (BGP-<NOME>-v4),
EXPORT-<NOME>-V4 e, no Junos, import em cadeia
BGPV4-<TIPO>-IMPORT -> BGPV4-TAG-<NOME> -> BGPV4-<TIPO>-FINAL.

A configuracao gerada nao e aplicada em lugar nenhum: deve ser revisada
antes de ir para o roteador.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field

VENDORS = {
    "huawei": "Huawei VRP",
    "junos": "Juniper Junos",
    "iosxr": "Cisco IOS-XR",
    "routeros": "MikroTik RouterOS v7",
    "eos": "Arista EOS",
    "sros": "Nokia SR OS (MD-CLI)",
}

SESSION_TYPES = {
    "customer": "Cliente de transito",
    "peer": "Peering bilateral",
    "upstream": "Upstream (operadora)",
    "ixrs": "IX / Route Server",
}

EXPORT_MODES = {
    "full": "full table",
    "default": "somente rota default",
    "partial": "proprios blocos + rotas de clientes",
}

# Papel do vizinho nos nomes compartilhados (BGPV4-<PAPEL>-IMPORT).
ROLE_NAME = {"customer": "CLIENTE", "peer": "PEER", "upstream": "UPSTREAM", "ixrs": "IX"}

# Politicas de papel do Junos: criar ou usar as que ja existem no roteador.
ROLE_POLICY_MODES = {
    "auto": "upstream usa as existentes; demais tipos criam",
    "create": "criar BGPVx-<TIPO>-IMPORT/FINAL",
    "reuse": "usar BGPVx-<TIPO>-IMPORT/FINAL que ja existem",
}

# Marcacao de origem (large community LOCAL:1:N) e local-preference por tipo.
ORIGIN_TAG = {"customer": 2, "peer": 3, "upstream": 4, "ixrs": 5}
LOCAL_PREF = {"customer": 200, "peer": 150, "ixrs": 140, "upstream": 100}

MAX_LEN = {4: 24, 6: 48}

# Max-prefix padrao quando nao ha numero melhor (full table em dez/2026 com folga).
DEFAULT_MAX_PREFIX = {
    "upstream": {4: 1_200_000, 6: 300_000},
    "ixrs": {4: 300_000, 6: 100_000},
}

BOGONS_V4 = [
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16",
    "172.16.0.0/12", "192.0.0.0/24", "192.0.2.0/24", "192.88.99.0/24", "192.168.0.0/16",
    "198.18.0.0/15", "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/4", "240.0.0.0/4",
]
BOGONS_V6 = [
    "::/8", "100::/64", "2001:2::/48", "2001:10::/28", "2001:db8::/32", "2002::/16",
    "3ffe::/16", "fc00::/7", "fe80::/10", "fec0::/10", "ff00::/8",
]

# ASNs que nunca deveriam aparecer num AS-PATH publico: AS_TRANS, documentacao,
# privados e reservados (RFC 5398, 6996, 7300).
BOGON_ASN_RANGES = [(0, 0), (23456, 23456), (64496, 131071), (4200000000, 4294967295)]
# Mesmo conjunto como regex de texto (Huawei e IOS-XR), sem quantificadores {n}.
BOGON_ASN_REGEX = (
    "_(0|23456|6449[6-9]|64[5-9][0-9][0-9]|6[5-9][0-9][0-9][0-9]|[7-9][0-9][0-9][0-9][0-9]"
    "|1[0-2][0-9][0-9][0-9][0-9]|130[0-9][0-9][0-9]|1310[0-6][0-9]|13107[01]"
    "|4[2-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9])_"
)

# Grandes operadoras (transit-free) que nunca deveriam aparecer no AS-PATH de
# uma rota recebida de cliente: se aparecem, e vazamento (NLNOG BGP Filter Guide).
TRANSIT_ASNS = [174, 701, 1299, 2914, 3257, 3320, 3356, 3491, 4134, 5511, 6453, 6461, 6762, 6830, 7018, 12956]

# Ate quantos ASNs do cone do cliente entram no filtro de AS-PATH. Acima disso a
# expressao fica grande demais para manter: so o first-AS e conferido.
MAX_CONE_ASNS = 20

# Blackhole (RFC 7999): community que o cliente manda e proximo salto de descarte
# para quem nao tem 'next-hop discard' na politica (Huawei: rota estatica para NULL0).
BLACKHOLE_COMMUNITY = "65535:666"
BLACKHOLE_TAG = 666  # large community LOCAL:1:666 marca a rota como blackhole de cliente
DISCARD_NEXT_HOP = {4: "192.0.2.1", 6: "100::1"}

# Prefixo opcional em todos os nomes (ex.: LAB), para testar sem tocar nos nomes reais.
DEFAULT_OBJECT_PREFIX = ""
_OBJECT_PREFIX_OK = re.compile(r"[A-Z][A-Z0-9_]{0,15}")
# Nome curto do vizinho usado nos nomes de objetos (OPERADORA1, CLIENTE-X).
_SHORT_NAME_OK = re.compile(r"[A-Z0-9][A-Z0-9_-]{0,23}")

# Safe Mode do RouterOS guarda no maximo 100 acoes; passando disso ele sai do
# modo SEM desfazer. Blocos de ate 80 comandos deixam folga.
ROS_SAFE_MODE_BLOCK = 80

_SAFE_TEXT = re.compile(r"[^A-Za-z0-9 ._-]")
# Sem '?' (abre a ajuda no Huawei/IOS-XR ao colar), '$', '[', ';' (interpretados
# pelo RouterOS), aspas, espaco, '#' e '!' (comentario).
_MD5_OK = re.compile(r"[A-Za-z0-9._@%+=:,/^~*-]{1,80}")


class SpecError(ValueError):
    """Entrada invalida para gerar a configuracao."""


@dataclass
class SessionSpec:
    vendor: str
    session_type: str
    local_asn: int
    peer_asn: int
    peer_name: str = ""
    neighbor_v4: str | None = None
    neighbor_v6: str | None = None
    md5: str | None = None
    prefixes_v4: list[str] = field(default_factory=list)
    prefixes_v6: list[str] = field(default_factory=list)
    own_prefixes_v4: list[str] = field(default_factory=list)
    own_prefixes_v6: list[str] = field(default_factory=list)
    max_prefix_v4: int | None = None
    max_prefix_v6: int | None = None
    export_mode: str = "full"
    accept_default: bool = False
    rpki: bool = True
    as_set: str | None = None
    # Nome curto do vizinho nos objetos (BGP-<NOME>-v4); vazio = AS<numero>.
    short_name: str = ""
    # Prefixo opcional em todos os nomes (ex.: LAB).
    name_prefix: str = DEFAULT_OBJECT_PREFIX
    # False quando os objetos compartilhados (bogons, seus blocos...) ja estao no roteador.
    include_shared: bool = True
    # Junos: auto | create | reuse (ver ROLE_POLICY_MODES).
    role_policies: str = "auto"
    # Perfil do roteador (perfil.Profile): encaixa no padrao que ja existe na caixa.
    profile: object | None = None
    # Numero da community do vizinho no perfil (LOCAL:<base>:N); vazio = automatico.
    community_id: int | None = None
    # ASNs do cone do vizinho (membros do AS-SET ou so o proprio ASN).
    cone_asns: list[int] = field(default_factory=list)
    # Cliente: aceitar blackhole (RFC 7999) dentro dos blocos dele.
    blackhole: bool = True
    # Sessao configurada mas desligada (ex.: migracao do cliente para esta caixa).
    shutdown: bool = False


@dataclass
class Entry:
    """Um prefixo aceito com faixa de tamanho: network ge low le high."""

    network: ipaddress.IPv4Network | ipaddress.IPv6Network
    low: int
    high: int

    @property
    def version(self) -> int:
        return self.network.version

    @property
    def addr(self) -> str:
        return str(self.network.network_address)

    @property
    def length(self) -> int:
        return self.network.prefixlen

    def __str__(self) -> str:
        return str(self.network)


@dataclass
class Plan:
    """Politica neutra de fabricante, ja validada."""

    spec: SessionSpec
    nome: str
    accept: dict[int, list[Entry]]
    own: dict[int, list[Entry]]
    bogons: dict[int, list[Entry]]
    max_prefix: dict[int, int | None]
    neighbors: dict[int, str]
    tag: str
    local_pref: int
    warnings: list[str]
    reuse_role_policies: bool
    # Cliente: ASNs permitidos no AS-PATH (None = so first-AS, cone grande demais).
    cone: list[int] | None = None
    # Cliente: recusa grandes operadoras no AS-PATH.
    rejects_transit: bool = False

    # ---- nomes ----
    def n(self, name: str) -> str:
        prefix = self.spec.name_prefix
        return f"{prefix}-{name}" if prefix else name

    @property
    def role(self) -> str:
        return ROLE_NAME[self.spec.session_type]

    def shared(self, kind: str, version: int) -> str:
        """Lista compartilhada por familia: BGPV4-BOGONS, BGPV6-MEUS-BLOCOS..."""
        return self.n(f"BGPV{version}-{kind}")

    @property
    def bogon_asns(self) -> str:
        return self.n("BGP-BOGON-ASNS")

    @property
    def transit_asns(self) -> str:
        return self.n("BGP-TRANSITO-ASNS")

    @property
    def aspath_name(self) -> str:
        return self.n(f"BGP-ASPATH-{self.nome}")

    @property
    def blackhole_community(self) -> str:
        return self.n("BGP-BLACKHOLE")

    @property
    def blackhole_mark(self) -> str:
        """Junos: communities aplicadas a rota de blackhole (65535:666 + no-export + marca)."""
        return self.n("BGP-BLACKHOLE-MARCA")

    @property
    def blackhole_tag(self) -> str:
        return f"{self.spec.local_asn}:1:{BLACKHOLE_TAG}"

    def blackhole_list(self, version: int) -> str:
        return self.n(f"BGPV{version}-BLACKHOLE-{self.nome}")

    @property
    def accepts_blackhole(self) -> bool:
        return self.spec.session_type == "customer" and self.spec.blackhole

    @property
    def filters_aspath(self) -> bool:
        return self.spec.session_type == "customer"

    @property
    def customer_community(self) -> str:
        return self.n("BGP-ROTAS-CLIENTES")

    @property
    def origin_community(self) -> str:
        return self.n(f"BGP-ORIGEM-{self.role}")

    def session(self, version: int) -> str:
        return self.n(f"BGP-{self.nome}-v{version}")

    def irr_list(self, version: int) -> str:
        return self.n(f"BGPV{version}-PREFIXOS-{self.nome}")

    def import_policy(self, version: int) -> str:
        return self.n(f"IMPORT-{self.nome}-V{version}")

    def export_policy(self, version: int) -> str:
        return self.n(f"EXPORT-{self.nome}-V{version}")

    def tag_policy(self, version: int) -> str:
        return self.n(f"BGPV{version}-TAG-{self.nome}")

    def role_import(self, version: int) -> str:
        return self.n(f"BGPV{version}-{self.role}-IMPORT")

    def role_final(self, version: int) -> str:
        return self.n(f"BGPV{version}-{self.role}-FINAL")

    # ---- politica ----
    @property
    def filters_by_irr(self) -> bool:
        return self.spec.session_type in {"customer", "peer"}

    @property
    def exports_full(self) -> bool:
        return self.spec.session_type == "customer" and self.spec.export_mode == "full"

    @property
    def exports_default(self) -> bool:
        return self.spec.session_type == "customer" and self.spec.export_mode == "default"

    @property
    def rejects_default(self) -> bool:
        return not (self.spec.session_type == "upstream" and self.spec.accept_default)

    @property
    def families(self) -> list[int]:
        return sorted(self.neighbors)


def clean_text(value: str, limit: int = 60) -> str:
    """Texto seguro para descricao/nomes: nada de aspas, quebras de linha ou ';'."""
    return _SAFE_TEXT.sub("", value or "").strip()[:limit]


def short_name(value: str) -> str:
    """'Operadora S.A.' -> 'OPERADORA-S-A'."""
    return re.sub(r"[^A-Z0-9_]+", "-", (value or "").upper()).strip("-")[:24].strip("-")


def parse_asn(value: str | int, label: str) -> int:
    text = str(value).strip().upper().removeprefix("AS")
    if not text.isdigit():
        raise SpecError(f"{label} invalido: {value!r}")
    number = int(text)
    if not 1 <= number <= 4294967294:
        raise SpecError(f"{label} fora da faixa: {value!r}")
    return number


def is_bogon_asn(asn: int) -> bool:
    return any(low <= asn <= high for low, high in BOGON_ASN_RANGES)


def parse_neighbor(value: str | None, version: int) -> str | None:
    if not value or not str(value).strip():
        return None
    try:
        address = ipaddress.ip_address(str(value).strip())
    except ValueError as exc:
        raise SpecError(f"IP do vizinho invalido: {value!r}") from exc
    if address.version != version:
        raise SpecError(f"{value} nao e um endereco IPv{version}")
    return str(address)


def build_entries(prefixes: list[str], version: int, warnings: list[str] | None = None,
                  label: str = "", exact_max: bool = False) -> list[Entry]:
    """Normaliza prefixos em entradas 'ge len le /24 (/48)'.

    Descarta o que for invalido, de outra familia ou mais especifico que o
    limite, e remove prefixos ja cobertos por um menor (a entrada do menor ja
    aceita os mais especificos ate o limite). Nao agrega prefixos vizinhos:
    isso aceitaria um bloco maior que nao esta registrado.
    """
    max_len = MAX_LEN[version]
    networks: set[ipaddress.IPv4Network | ipaddress.IPv6Network] = set()
    too_specific = invalid = 0
    for raw in prefixes:
        try:
            network = ipaddress.ip_network(str(raw).strip(), strict=False)
        except ValueError:
            invalid += 1
            continue
        if network.version != version:
            continue
        if network.prefixlen > max_len:
            too_specific += 1
            continue
        networks.add(network)
    if warnings is not None and label:
        if too_specific:
            warnings.append(f"{label}: {too_specific} prefixo(s) IPv{version} mais especifico(s) que /{max_len} ignorado(s)")
        if invalid:
            warnings.append(f"{label}: {invalid} prefixo(s) invalido(s) ignorado(s)")

    ordered = sorted(networks, key=lambda net: (net.prefixlen, int(net.network_address)))
    kept: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for network in ordered:
        if not any(network.subnet_of(parent) for parent in kept):  # type: ignore[arg-type]
            kept.append(network)
    kept.sort(key=lambda net: (int(net.network_address), net.prefixlen))
    return [Entry(net, net.prefixlen, net.prefixlen if exact_max else max_len) for net in kept]


def bogon_entries(version: int) -> list[Entry]:
    source = BOGONS_V4 if version == 4 else BOGONS_V6
    full = 32 if version == 4 else 128
    return [Entry(ipaddress.ip_network(p), ipaddress.ip_network(p).prefixlen, full) for p in source]


def suggest_max_prefix(session_type: str, version: int, irr_count: int, peeringdb_count: int | None) -> int:
    """Limite sugerido: o maior entre IRR e PeeringDB, com 20% de folga."""
    if session_type in DEFAULT_MAX_PREFIX:
        base = DEFAULT_MAX_PREFIX[session_type][version]
        return max(base, int((peeringdb_count or 0) * 1.2))
    reference = max(irr_count, peeringdb_count or 0)
    return max(10, int(reference * 1.2) + 5)


def build_plan(spec: SessionSpec) -> Plan:
    if spec.vendor not in VENDORS:
        raise SpecError(f"Fabricante desconhecido: {spec.vendor}. Use: {', '.join(VENDORS)}")
    if spec.session_type not in SESSION_TYPES:
        raise SpecError(f"Tipo de sessao desconhecido: {spec.session_type}. Use: {', '.join(SESSION_TYPES)}")
    if spec.export_mode not in EXPORT_MODES:
        raise SpecError(f"Modo de anuncio desconhecido: {spec.export_mode}. Use: {', '.join(EXPORT_MODES)}")
    if spec.role_policies not in ROLE_POLICY_MODES:
        raise SpecError(f"Modo de politicas de papel desconhecido: {spec.role_policies}. Use: {', '.join(ROLE_POLICY_MODES)}")
    spec.local_asn = parse_asn(spec.local_asn, "ASN local")
    spec.peer_asn = parse_asn(spec.peer_asn, "ASN do vizinho")
    if spec.local_asn == spec.peer_asn:
        raise SpecError("ASN local e do vizinho sao iguais: isso seria uma sessao iBGP")
    if spec.md5 and not _MD5_OK.fullmatch(spec.md5):
        raise SpecError(
            "Senha MD5 invalida: use ate 80 caracteres entre letras, numeros e . _ @ % + = : , / ^ ~ * -"
        )
    spec.name_prefix = (spec.name_prefix or "").strip().upper().rstrip("-")
    if spec.name_prefix and not _OBJECT_PREFIX_OK.fullmatch(spec.name_prefix):
        raise SpecError(
            "Prefixo de nomes invalido: comece com letra e use ate 16 caracteres entre letras, numeros e _"
        )
    nome = (spec.short_name or "").strip().upper().replace(" ", "-")
    if nome and not _SHORT_NAME_OK.fullmatch(nome):
        raise SpecError("Nome curto invalido: use ate 24 caracteres entre letras, numeros, - e _ (ex.: OPERADORA1)")
    nome = nome or f"AS{spec.peer_asn}"
    spec.short_name = nome

    warnings: list[str] = []
    if is_bogon_asn(spec.peer_asn):
        warnings.append(f"AS{spec.peer_asn} e privado/reservado: confira o ASN do vizinho")

    neighbors = {}
    for version, value in ((4, spec.neighbor_v4), (6, spec.neighbor_v6)):
        parsed = parse_neighbor(value, version)
        if parsed:
            neighbors[version] = parsed
    if not neighbors:
        raise SpecError("Informe pelo menos um IP do vizinho (IPv4 ou IPv6)")

    label = "Prefixos do vizinho"
    accept = {
        4: build_entries(spec.prefixes_v4, 4, warnings, label),
        6: build_entries(spec.prefixes_v6, 6, warnings, label),
    }
    own = {
        4: build_entries(spec.own_prefixes_v4, 4, warnings, "Seus blocos"),
        6: build_entries(spec.own_prefixes_v6, 6, warnings, "Seus blocos"),
    }
    bogons = {4: bogon_entries(4), 6: bogon_entries(6)}

    session = spec.session_type
    if session in {"customer", "peer"}:
        for version in neighbors:
            if not accept[version]:
                raise SpecError(
                    f"Nenhum prefixo IPv{version} do vizinho no IRR: a sessao recusaria tudo. "
                    f"Peca para o cliente registrar route{'6' if version == 6 else ''} objects ou "
                    f"remova o IP IPv{version} do vizinho."
                )
        for version in (4, 6):
            for entry in accept[version]:
                if any(entry.network.overlaps(b.network) for b in bogons[version]):
                    warnings.append(f"{entry} esta registrado no IRR mas e bogon: sera recusado pelo filtro de bogons")
                if any(entry.network.overlaps(o.network) for o in own[version]):
                    warnings.append(f"{entry} sobrepoe seus blocos: sera recusado (confira o IRR do vizinho)")

    if not (own[4] or own[6]):
        exports_own = not (session == "customer" and spec.export_mode in {"full", "default"})
        warnings.append(
            "Nenhum bloco proprio informado: nao ha filtro contra seus prefixos recebidos de volta"
            + (" e a sessao so anunciara rotas de clientes" if exports_own else "")
        )

    max_prefix: dict[int, int | None] = {}
    for version in (4, 6):
        given = spec.max_prefix_v4 if version == 4 else spec.max_prefix_v6
        # Base: rotas registradas no IRR (cada entrada pode virar varias rotas ate /24 ou /48).
        registered = len({str(p).strip() for p in (spec.prefixes_v4 if version == 4 else spec.prefixes_v6)})
        max_prefix[version] = int(given) if given else suggest_max_prefix(session, version, registered, None)

    if session == "ixrs":
        warnings.append(
            "Route server nao insere o proprio ASN no AS-PATH: confirme que a checagem de first-AS "
            "esta desativada para este vizinho"
        )

    cone: list[int] | None = None
    rejects_transit = False
    if session == "customer":
        cone_set = {spec.peer_asn}
        for value in spec.cone_asns or []:
            try:
                cone_set.add(parse_asn(value, "ASN do cone"))
            except SpecError:
                continue
        others = sorted(cone_set - {spec.peer_asn})
        if len(cone_set) <= MAX_CONE_ASNS:
            cone = [spec.peer_asn] + others
        else:
            warnings.append(
                f"Cone com {len(cone_set)} ASNs (limite {MAX_CONE_ASNS}): o filtro de AS-PATH so confere "
                f"que o caminho comeca com AS{spec.peer_asn}; o filtro de prefixos continua valendo"
            )
        leaked = sorted(cone_set & set(TRANSIT_ASNS))
        if leaked:
            warnings.append(
                "Grande operadora no cone do cliente (" + ", ".join(f"AS{a}" for a in leaked)
                + "): filtro de operadoras no AS-PATH nao aplicado a esta sessao"
            )
        else:
            rejects_transit = True

    if spec.shutdown:
        warnings.append("Sessao gerada DESATIVADA: configura tudo, mas nao sobe. "
                        "O comando para ativar esta nos passos de aplicacao")

    reuse = spec.role_policies == "reuse" or (spec.role_policies == "auto" and session == "upstream")
    if reuse and spec.vendor == "junos" and spec.accept_default:
        warnings.append("Rota default do upstream: quem decide e a sua politica de IMPORT existente")

    return Plan(
        spec=spec,
        nome=nome,
        accept=accept,
        own=own,
        bogons=bogons,
        max_prefix=max_prefix,
        neighbors=neighbors,
        tag=f"{spec.local_asn}:1:{ORIGIN_TAG[session]}",
        local_pref=LOCAL_PREF[session],
        warnings=warnings,
        reuse_role_policies=reuse and spec.vendor == "junos",
        cone=cone,
        rejects_transit=rejects_transit,
    )


# ---------------------------------------------------------------------------
# AS-PATH do cliente (regex por fabricante)
# ---------------------------------------------------------------------------


def junos_cone_regex(plan: Plan) -> str:
    """Junos casa ASNs inteiros e ancora a expressao no caminho todo."""
    peer = plan.spec.peer_asn
    if plan.cone is None:
        return f'"{peer} .*"'
    if plan.cone == [peer]:
        return f'"{peer}+"'
    return f'"{peer} ({"|".join(map(str, plan.cone))})*"'


def text_cone_regex(plan: Plan) -> str:
    """Huawei e IOS-XR: regex sobre o texto do caminho ('_' = separador)."""
    peer = plan.spec.peer_asn
    if plan.cone is None:
        return f"^{peer}_"
    if plan.cone == [peer]:
        return f"^{peer}(_{peer})*$"
    return f"^{peer}(_({'|'.join(map(str, plan.cone))}))*$"


def junos_transit_regex() -> str:
    return f'".* ({"|".join(map(str, TRANSIT_ASNS))}) .*"'


TRANSIT_TEXT_REGEX = f"_({'|'.join(map(str, TRANSIT_ASNS))})_"


# ---------------------------------------------------------------------------
# Cabecalho, partes e checklist (comum aos fabricantes)
# ---------------------------------------------------------------------------


def summary_lines(plan: Plan, comment: str) -> list[str]:
    spec = plan.spec
    name = clean_text(spec.peer_name) or "-"
    lines = [
        f"{comment} ASN Toolkit - {SESSION_TYPES[spec.session_type]} - {VENDORS[spec.vendor]}",
        f"{comment} Vizinho: AS{spec.peer_asn} ({name})" + (f" AS-SET {clean_text(spec.as_set or '')}" if spec.as_set else ""),
        f"{comment} ASN local: AS{spec.local_asn}",
        f"{comment} Prefixos aceitos: {len(plan.accept[4])} IPv4 / {len(plan.accept[6])} IPv6"
        if plan.filters_by_irr else f"{comment} Aceita qualquer prefixo valido (sem filtro por IRR)",
        f"{comment} Marcacao de origem: large community {plan.tag}, local-preference {plan.local_pref}",
    ]
    if spec.session_type == "customer":
        if plan.cone is None:
            lines.append(f"{comment} AS-PATH: comeca com AS{spec.peer_asn} (cone grande demais para listar)")
        else:
            lines.append(f"{comment} AS-PATH: comeca com AS{spec.peer_asn} e so tem ASNs do cone ({len(plan.cone)})")
        if plan.accepts_blackhole:
            lines.append(f"{comment} Blackhole: aceita {BLACKHOLE_COMMUNITY} dentro dos blocos do cliente "
                         "(descarte local, no-export)")
        lines.append(f"{comment} Anuncio para o cliente: {EXPORT_MODES[spec.export_mode]}")
    else:
        lines.append(f"{comment} Anuncio: seus blocos + rotas marcadas como cliente ({spec.local_asn}:1:2)")
    for version in plan.families:
        if spec.vendor == "junos":
            chain = f"{plan.role_import(version)} -> {plan.tag_policy(version)} -> {plan.role_final(version)}"
        else:
            chain = plan.import_policy(version)
        lines.append(f"{comment} IPv{version}: {plan.session(version)}  import {chain}  export {plan.export_policy(version)}")
    lines.append(f"{comment} REVISE ANTES DE APLICAR. Nada aqui foi aplicado no roteador.")
    return lines


def check_pattern(plan: Plan) -> str:
    """Regex com os nomes que nao podem existir antes de colar."""
    names = [plan.nome]
    if plan.spec.include_shared:
        names.append(plan.shared("BOGONS", 4))
        if plan.spec.vendor == "junos" and not plan.reuse_role_policies:
            names.append(plan.n(f"BGPV4-{plan.role}-IMPORT"))
    return "|".join(names)


def name_check_command(plan: Plan) -> str:
    """Comando para conferir se os nomes gerados ja existem no roteador."""
    pattern = check_pattern(plan)
    return {
        "huawei": f"display current-configuration | include {pattern}",
        "junos": f'show configuration | display set | match "{pattern}"',
        "iosxr": f"show running-config | include {pattern}",
        "routeros": f'/routing/filter/rule print count-only where chain~"{pattern}"',
        "eos": f'show running-config | grep -E "{pattern}"',
        # MD-CLI: entre apostrofos o padrao e regex (ERE); entre aspas seria texto literal.
        "sros": f"admin show configuration | match '{pattern}'",
    }[plan.spec.vendor]


def activate_commands(plan: Plan) -> list[str]:
    """Comandos que ligam a sessao gerada desativada (shutdown)."""
    vendor = plan.spec.vendor
    if vendor == "junos":
        return [f"activate protocols bgp group {plan.session(v)}" for v in plan.families]
    if vendor == "huawei":
        return [f"bgp {plan.spec.local_asn}"] + [f" undo peer {plan.neighbors[v]} ignore" for v in plan.families]
    if vendor == "iosxr":
        return [f"router bgp {plan.spec.local_asn}"] + [
            f" neighbor {plan.neighbors[v]} no shutdown" for v in plan.families]
    if vendor == "eos":
        return [f"router bgp {plan.spec.local_asn}"] + [
            f" no neighbor {plan.neighbors[v]} shutdown" for v in plan.families]
    if vendor == "sros":
        return [f'/configure router "Base" bgp group "{plan.session(v)}" admin-state enable' for v in plan.families]
    return [f"/routing/bgp/connection enable [find name={plan.session(v)}]" for v in plan.families]


def apply_steps(plan: Plan) -> list[str]:
    """Como aplicar com rollback automatico, conforme a documentacao do fabricante."""
    steps = _apply_steps(plan)
    if plan.spec.shutdown:
        steps.append("a sessao entra DESATIVADA. Para ativar depois (ex.: na janela de migracao), "
                     "com o mesmo cuidado de rollback: " + " ; ".join(c.strip() for c in activate_commands(plan)))
    return steps


def _apply_steps(plan: Plan) -> list[str]:
    ip = next(iter(plan.neighbors.values()))
    vendor = plan.spec.vendor
    if vendor == "huawei":
        return [
            "system-view (modo de duas fases: nada vale ate o commit)",
            "cole a configuracao",
            "commit trial 600  -> aplica e desfaz sozinho em 10 min se nao for confirmado",
            f"verifique: display bgp peer {ip} verbose",
            "tudo certo: commit   |   problema: abort trial (desfaz na hora)",
        ]
    if vendor == "junos":
        return [
            "configure private",
            "load set terminal  -> cole a configuracao -> Ctrl+D",
            "show | compare  e  commit check",
            "commit confirmed 10  -> desfaz sozinho em 10 min se nao for confirmado",
            f"verifique: run show bgp neighbor {ip}",
            "tudo certo: commit   |   problema: rollback 1 + commit (ou espere o prazo)",
        ]
    if vendor == "iosxr":
        return [
            "configure",
            "cole a configuracao e confira com show configuration",
            "commit confirmed 300  -> desfaz sozinho em 5 min se nao for confirmado",
            f"verifique: show bgp neighbor {ip}",
            "tudo certo: commit   |   problema: espere o prazo; depois de confirmado: rollback configuration last 1",
        ]
    if vendor == "eos":
        name = plan.session(plan.families[0])
        return [
            f"configure session {name}  (sessao de configuracao: nada vale ate o commit)",
            "cole a configuracao e confira com show session-config diffs",
            "commit timer 00:10:00  -> aplica e desfaz sozinho em 10 min se nao for confirmado",
            f"verifique: show ip bgp neighbors {ip}" if ":" not in ip else f"verifique: show ipv6 bgp peers {ip}",
            f"tudo certo: configure session {name} commit (confirma)   |   problema: espere o prazo (desfaz sozinho)",
        ]
    if vendor == "sros":
        return [
            "edit-config private  (candidata so sua: nada vale ate o commit)",
            "cole a configuracao (linhas /configure em formato flat) e confira com compare",
            "commit confirmed 10  -> aplica e desfaz sozinho em 10 min se nao for aceito",
            f"verifique: show router bgp neighbor {ip}",
            "tudo certo: commit confirmed accept   |   problema: commit confirmed cancel (desfaz na hora)",
        ]
    return [
        f"backup antes: /export file=antes-{plan.session(plan.families[0])}",
        "Ctrl+X para entrar em Safe Mode",
        f"cole UM bloco por vez (ate {ROS_SAFE_MODE_BLOCK} comandos): o Safe Mode guarda no maximo 100 acoes "
        "e, se passar, sai SEM desfazer",
        "verifique: /routing/bgp/session print",
        "tudo certo: Ctrl+X de novo (sai e mantem)   |   problema: Ctrl+D (desfaz e sai)",
        "se a conexao cair em Safe Mode o RouterOS desfaz sozinho (pode levar ~9 min)",
    ]


def header_lines(plan: Plan, comment: str) -> list[str]:
    lines = summary_lines(plan, comment)
    lines.append(comment)
    lines.append(f"{comment} Antes de colar, confira que estes nomes ainda nao existem (deve voltar vazio):")
    lines.append(f"{comment}   {name_check_command(plan)}")
    lines.append(comment)
    lines.append(f"{comment} Como aplicar com rollback:")
    for number, step in enumerate(apply_steps(plan), start=1):
        lines.append(f"{comment}   {number}. {step}")
    return lines


def shared_names(plan: Plan) -> list[str]:
    families = "/".join(f"V{v}" for v in (4, 6))
    names = [plan.n(f"BGP{families}-BOGONS"), plan.bogon_asns]
    if plan.own[4] or plan.own[6]:
        names.append(plan.n(f"BGP{families}-MEUS-BLOCOS"))
    if plan.spec.vendor != "routeros":
        names += [plan.customer_community, plan.blackhole_community]
    elif plan.rejects_transit:
        names.append(plan.transit_asns)
    if plan.spec.vendor in {"huawei", "iosxr", "eos", "sros"}:
        names += [plan.n(f"BGP{families}-MUITO-ESPECIFICO"), plan.n(f"BGP{families}-DEFAULT")]
    if plan.spec.vendor == "sros":
        names += [plan.origin_community, plan.blackhole_mark]
    if plan.spec.vendor == "junos":
        names.append(plan.origin_community)
        if not plan.reuse_role_policies:
            names += [plan.n(f"BGP{families}-{plan.role}-IMPORT"), plan.n(f"BGP{families}-{plan.role}-FINAL")]
    return names


def compose(plan: Plan, comment: str, shared: list[str], session: list[str], blank: str) -> list[str]:
    out = header_lines(plan, comment)
    out.append(blank)
    if plan.spec.include_shared:
        out.append(f"{comment} ==== PARTE 1: OBJETOS COMPARTILHADOS (uma vez por roteador) ====")
        out.append(f"{comment} Usados por todas as sessoes deste tipo. Se ja existem, pule esta parte.")
        out += shared
        out.append(blank)
        out.append(f"{comment} ==== PARTE 2: SESSAO {plan.nome} (AS{plan.spec.peer_asn}) ====")
    else:
        out.append(f"{comment} Objetos compartilhados omitidos; precisam ja existir no roteador:")
        out.append(f"{comment}   {', '.join(shared_names(plan))}")
        out.append(blank)
        out.append(f"{comment} ==== SESSAO {plan.nome} (AS{plan.spec.peer_asn}) ====")
    out += session
    return out


def checklist(plan: Plan) -> list[str]:
    """Pre-requisitos que a configuracao assume e o operador precisa garantir."""
    spec = plan.spec
    items = [f"Nenhum objeto com os nomes gerados ja existe no roteador (confira com: {name_check_command(plan)})"]
    if plan.reuse_role_policies:
        names = ", ".join(f"{plan.role_import(v)} e {plan.role_final(v)}" for v in plan.families)
        items.append(
            f"Suas politicas {names} ja existem e a IMPORT ja recusa bogons, /25+ e /49+, seus blocos, "
            "ASNs privados e RPKI invalido: o gerador so as referencia e nao sabe o que tem nelas"
        )
        items.append(
            f"{plan.tag_policy(plan.families[0])} usa 'community set': apaga communities que a sua IMPORT "
            "tenha marcado antes; se ela marca, ajuste a TAG"
        )
    if spec.rpki:
        items.append("Sessao RPKI (RTR) configurada e sincronizada no roteador; sem ela nenhuma rota e marcada como invalida")
        if spec.vendor == "iosxr":
            items.append(
                "IOS-XR: validacao de origem ligada em cada address-family (bgp origin-as validation enable "
                "nas versoes que exigem); sem ela validation-state is invalid nunca casa e nada e descartado"
            )
        if spec.vendor == "routeros":
            items.append("RouterOS: /routing/rpki com group=RPKI apontando para o seu validador")
        if spec.vendor == "eos":
            items.append(
                "EOS: validacao de origem ligada em router bgp (rpki cache <nome> e rpki origin-validation / ebgp local); "
                "sem ela match origin-as validity invalid nunca casa e nada e descartado"
            )
        if spec.vendor == "sros":
            items.append(
                "SR OS: rpki-session configurada em router \"Base\" origin-validation; o group ja liga "
                "origin-validation ipv4/ipv6 (padrao e desligado)"
            )
    if plan.filters_aspath:
        if spec.vendor == "huawei":
            items.append("Huawei: check-first-as ligado no bgp (padrao); confira que nao ha 'undo check-first-as'")
        elif spec.vendor == "iosxr":
            items.append("IOS-XR: enforce-first-as ligado (padrao); confira que nao ha 'bgp enforce-first-as disable'")
        elif spec.vendor == "eos":
            items.append(
                "EOS: regex de AS-PATH no modo asn (padrao do EOS); confira que nao ha 'ip as-path regex-mode string' "
                "(show running-config | include regex-mode deve voltar vazio)"
            )
        elif spec.vendor == "routeros":
            items.append(
                "RouterOS: teste o filtro de AS-PATH antes com /routing/filter/test-as-path-regexp "
                f"(ex.: caminho {spec.peer_asn} {spec.peer_asn}) e confira as rotas recebidas depois de subir"
            )
        items.append(
            "Cliente com cliente novo (ASN fora do AS-SET) tera as rotas recusadas pelo filtro de AS-PATH: "
            "peca para atualizar o AS-SET e gere de novo"
        )
    items += blackhole_checklist(plan)
    items.append("Seus blocos presentes na tabela BGP (network/static/aggregate) para serem anunciados")
    if plan.exports_default:
        items.append("Rota default disponivel para originar ao cliente")
    items.append("Mesmos limites e MD5 combinados com o outro lado")
    if spec.vendor != "iosxr":
        items.append(
            "Atualizando uma sessao que ja existe: remova antes as listas e politicas antigas dela; "
            "colar de novo so acrescenta e entradas que sairam do IRR continuariam aceitas"
        )
    if spec.vendor == "eos":
        items.append("EOS: max-prefix derruba a sessao ao passar do limite e ela nao volta sozinha "
                     "(clear ip bgp <vizinho> depois de resolver)")
    if spec.vendor == "sros":
        items.append("SR OS: o max-prefix conta depois da IMPORT (post-import) e religa a sessao em 30 min")
        items.append("SR OS: a marcacao de origem usa community replace: apaga as communities (padrao e large) "
                     "que o vizinho mandou, como o 'community set' do Junos")
    if spec.vendor == "routeros" and spec.include_shared:
        items.append("RouterOS: colar a parte 1 de novo DUPLICA as regras compartilhadas; aplique-a so uma vez")
    items.append("Aplicar fora do horario de pico, com rollback automatico, e acompanhar a sessao e as rotas recebidas")
    return items


def blackhole_checklist(plan: Plan) -> list[str]:
    spec = plan.spec
    items: list[str] = []
    if plan.accepts_blackhole:
        items.append(
            f"Blackhole: o descarte fica so na sua rede (no-export). Para a operadora descartar tambem, "
            f"use a community de blackhole de cada uma; combine com o cliente que ele marca {BLACKHOLE_COMMUNITY}"
        )
        if spec.vendor == "huawei":
            items.append(
                f"Huawei: o blackhole usa next-hop {DISCARD_NEXT_HOP[4]} / {DISCARD_NEXT_HOP[6]} com rota estatica "
                "para NULL0 (parte 1); confira que esses enderecos nao sao usados na caixa"
            )
        if spec.vendor in {"eos", "sros"}:
            items.append(
                f"{VENDORS[spec.vendor].split(' (')[0]}: o blackhole usa next-hop {DISCARD_NEXT_HOP[4]} / "
                f"{DISCARD_NEXT_HOP[6]} com rota estatica de descarte (parte 1); confira que esses enderecos "
                "nao sao usados na caixa"
            )
        if spec.vendor == "sros":
            items.append(f"SR OS: confira que o next-hop do blackhole resolve pela rota estatica "
                         f"(show router route-table {DISCARD_NEXT_HOP[4]})")
        if spec.vendor == "junos":
            v = plan.families[0]
            items.append(
                f"Junos, group que ja existe: {plan.blackhole_list(v)} tem que ser o PRIMEIRO import ('set' poe no fim); "
                f"use insert protocols bgp group <GROUP> import {plan.blackhole_list(v)} before <primeiro import atual>"
            )
        if spec.vendor == "routeros":
            items.append(
                "RouterOS: teste o blackhole antes (rota de teste com 65535:666 deve aparecer como blackhole e "
                "nao sair para outras sessoes)"
            )
    if spec.session_type == "customer" and plan.exports_full:
        items.append(f"Full table para o cliente: rotas com {BLACKHOLE_COMMUNITY} nao sao anunciadas para ele")
    return items


# ---------------------------------------------------------------------------
# Huawei VRP (NE40E / NE8000)
# ---------------------------------------------------------------------------


def _huawei_kw(version: int) -> tuple[str, str]:
    """(comando da lista, palavra do if-match)."""
    return ("ip ip-prefix", "ip-prefix") if version == 4 else ("ip ipv6-prefix", "ipv6 address prefix-list")


def _huawei_prefix_lines(name: str, entries: list[Entry], version: int, start: int = 10) -> list[str]:
    command = _huawei_kw(version)[0]
    lines = []
    for index, entry in enumerate(entries, start=0):
        addr = entry.addr if version == 4 else entry.addr.upper()
        lines.append(
            f"{command} {name} index {start + index * 10} permit {addr} {entry.length} "
            f"greater-equal {entry.low} less-equal {entry.high}"
        )
    return lines


def render_huawei(plan: Plan) -> str:
    spec = plan.spec
    shared: list[str] = []
    for version in (4, 6):
        cmd = _huawei_kw(version)[0]
        zero = "0.0.0.0" if version == 4 else "::"
        full = 32 if version == 4 else 128
        shared += _huawei_prefix_lines(plan.shared("BOGONS", version), plan.bogons[version], version)
        shared.append(
            f"{cmd} {plan.shared('MUITO-ESPECIFICO', version)} index 10 permit {zero} 0 "
            f"greater-equal {MAX_LEN[version] + 1} less-equal {full}"
        )
        shared.append(f"{cmd} {plan.shared('DEFAULT', version)} index 10 permit {zero} 0")
        if plan.own[version]:
            shared += _huawei_prefix_lines(plan.shared("MEUS-BLOCOS", version), plan.own[version], version)
    shared.append(f"ip as-path-filter {plan.bogon_asns} index 10 permit {BOGON_ASN_REGEX}")
    shared.append(f"ip large-community-filter basic {plan.customer_community} index 10 permit {spec.local_asn}:1:2")
    shared.append(f"ip community-filter basic {plan.blackhole_community} index 10 permit {BLACKHOLE_COMMUNITY}")
    if plan.accepts_blackhole:
        shared.append(f"ip route-static {DISCARD_NEXT_HOP[4]} 255.255.255.255 NULL0 description BLACKHOLE")
        shared.append(f"ipv6 route-static {DISCARD_NEXT_HOP[6]} 128 NULL0 description BLACKHOLE")
    shared.append("#")

    out: list[str] = []
    if plan.filters_aspath:
        out.append("# ---- AS-PATH do cliente ----")
        out.append(f"ip as-path-filter {plan.aspath_name} index 10 permit {text_cone_regex(plan)}")
        if plan.rejects_transit:
            out.append(f"ip as-path-filter {plan.transit_asns} index 10 permit {TRANSIT_TEXT_REGEX}")
    for version in plan.families:
        _, kw = _huawei_kw(version)
        out.append(f"# ---- IPv{version} ----")
        if plan.filters_by_irr:
            out += _huawei_prefix_lines(plan.irr_list(version), plan.accept[version], version)
        policy = plan.import_policy(version)
        node = 10
        if plan.accepts_blackhole:
            full = 32 if version == 4 else 128
            out += _huawei_prefix_lines(plan.blackhole_list(version),
                                        [Entry(e.network, e.length, full) for e in plan.accept[version]], version)
            # node 5: antes das recusas (um /32 cairia no filtro de muito especifico).
            out.append(f"route-policy {policy} permit node 5")
            out.append(f" if-match community-filter {plan.blackhole_community}")
            out.append(f" if-match {kw} {plan.blackhole_list(version)}")
            out.append(f" if-match as-path-filter {plan.aspath_name}")
            out.append(f" apply community {BLACKHOLE_COMMUNITY} no-export")
            out.append(f" apply large-community {plan.blackhole_tag} overwrite")
            out.append(f" apply {'ip-address' if version == 4 else 'ipv6'} next-hop {DISCARD_NEXT_HOP[version]}")

        def deny(match: str) -> None:
            nonlocal node
            out.append(f"route-policy {policy} deny node {node}")
            out.append(f" {match}")
            node += 10

        deny(f"if-match {kw} {plan.shared('BOGONS', version)}")
        deny(f"if-match {kw} {plan.shared('MUITO-ESPECIFICO', version)}")
        if plan.rejects_default:
            deny(f"if-match {kw} {plan.shared('DEFAULT', version)}")
        if plan.own[version]:
            deny(f"if-match {kw} {plan.shared('MEUS-BLOCOS', version)}")
        deny(f"if-match as-path-filter {plan.bogon_asns}")
        if plan.rejects_transit:
            deny(f"if-match as-path-filter {plan.transit_asns}")
        if spec.rpki:
            deny("if-match rpki origin-as-validation invalid")
        # 'overwrite' substitui as large communities recebidas: ninguem consegue
        # se passar por cliente mandando a marcacao.
        out.append(f"route-policy {policy} permit node {node}")
        if plan.filters_by_irr:
            out.append(f" if-match {kw} {plan.irr_list(version)}")
        if plan.filters_aspath:
            out.append(f" if-match as-path-filter {plan.aspath_name}")
        out.append(f" apply local-preference {plan.local_pref}")
        out.append(f" apply large-community {plan.tag} overwrite")
        out.append("# demais rotas: negadas (deny implicito no fim da route-policy)")

        export = plan.export_policy(version)
        if plan.exports_full:
            out.append(f"route-policy {export} deny node 5")
            out.append(f" if-match community-filter {plan.blackhole_community}")
            out.append(f"route-policy {export} permit node 10")
        elif plan.exports_default:
            out.append(f"route-policy {export} deny node 10")
            out.append("# so a default (default-route-advertise abaixo) e anunciada")
        else:
            node = 10
            if plan.own[version]:
                out.append(f"route-policy {export} permit node {node}")
                out.append(f" if-match {kw} {plan.shared('MEUS-BLOCOS', version)}")
                node += 10
            out.append(f"route-policy {export} permit node {node}")
            out.append(f" if-match large-community-filter {plan.customer_community}")
        out.append("#")

    out.append("# ---- sessao ----")
    out.append(f"bgp {spec.local_asn}")
    description = clean_text(spec.peer_name) or f"AS{spec.peer_asn}"
    for version in plan.families:
        ip = plan.neighbors[version]
        out.append(f" peer {ip} as-number {spec.peer_asn}")
        out.append(f" peer {ip} description {plan.session(version)} {description}")
        if spec.md5:
            out.append(f" peer {ip} password cipher {spec.md5}")
        if spec.shutdown:
            out.append(f" peer {ip} ignore")
    for version in plan.families:
        ip = plan.neighbors[version]
        out.append(f" {'ipv4-family unicast' if version == 4 else 'ipv6-family unicast'}")
        if spec.rpki:
            out.append("  prefix origin-validation enable")
        out.append(f"  peer {ip} enable")
        out.append(f"  peer {ip} route-policy {plan.import_policy(version)} import")
        out.append(f"  peer {ip} route-policy {plan.export_policy(version)} export")
        out.append(f"  peer {ip} route-limit {plan.max_prefix[version]} 90 idle-timeout 30")
        if plan.exports_default:
            out.append(f"  peer {ip} default-route-advertise")
    out.append("#")
    return "\n".join(compose(plan, "#", shared, out, "#")) + "\n"


# ---------------------------------------------------------------------------
# Juniper Junos (formato set)
# ---------------------------------------------------------------------------


def junos_bogon_asn_regex() -> str:
    """AS-PATH regex do Junos: opera sobre ASNs inteiros; faixas entre colchetes."""
    terms = [str(a) if a == b else f"[{a}-{b}]" for a, b in BOGON_ASN_RANGES]
    return f'".* ({"|".join(terms)}) .*"'


def render_junos(plan: Plan) -> str:
    spec = plan.spec
    po = "set policy-options"
    shared: list[str] = []
    for version in (4, 6):
        for entry in plan.bogons[version]:
            shared.append(f"{po} route-filter-list {plan.shared('BOGONS', version)} {entry} orlonger")
        for entry in plan.own[version]:
            shared.append(f"{po} route-filter-list {plan.shared('MEUS-BLOCOS', version)} {entry} orlonger")
    shared.append(f"{po} as-path {plan.bogon_asns} {junos_bogon_asn_regex()}")
    shared.append(f"{po} community {plan.customer_community} members large:{spec.local_asn}:1:2")
    shared.append(f"{po} community {plan.origin_community} members large:{plan.tag}")
    shared.append(f"{po} community {plan.blackhole_community} members {BLACKHOLE_COMMUNITY}")

    if not plan.reuse_role_policies:
        # Politicas por papel: IMPORT so recusa (sem acao final, segue para a TAG);
        # FINAL aceita o que a TAG deixou passar.
        for version in (4, 6):
            full = 32 if version == 4 else 128
            zero = "0.0.0.0/0" if version == 4 else "::/0"
            ps = f"{po} policy-statement {plan.role_import(version)}"
            shared.append("")
            shared.append(f"{ps} term BOGONS from route-filter-list {plan.shared('BOGONS', version)}")
            shared.append(f"{ps} term BOGONS then reject")
            shared.append(f"{ps} term MUITO-ESPECIFICO from route-filter {zero} prefix-length-range /{MAX_LEN[version] + 1}-/{full}")
            shared.append(f"{ps} term MUITO-ESPECIFICO then reject")
            if plan.rejects_default:
                shared.append(f"{ps} term DEFAULT from route-filter {zero} exact")
                shared.append(f"{ps} term DEFAULT then reject")
            if plan.own[version]:
                shared.append(f"{ps} term MEUS-BLOCOS from route-filter-list {plan.shared('MEUS-BLOCOS', version)}")
                shared.append(f"{ps} term MEUS-BLOCOS then reject")
            shared.append(f"{ps} term BOGON-ASNS from as-path {plan.bogon_asns}")
            shared.append(f"{ps} term BOGON-ASNS then reject")
            if spec.rpki:
                shared.append(f"{ps} term RPKI-INVALIDO from validation-database invalid")
                shared.append(f"{ps} term RPKI-INVALIDO then reject")
            shared.append(f"{po} policy-statement {plan.role_final(version)} then accept")

    out: list[str] = []
    if plan.filters_aspath:
        out.append("# ---- AS-PATH do cliente ----")
        out.append(f"{po} as-path {plan.aspath_name} {junos_cone_regex(plan)}")
        if plan.rejects_transit:
            out.append(f"{po} as-path {plan.transit_asns} {junos_transit_regex()}")
        if plan.accepts_blackhole:
            out.append(f"{po} community {plan.blackhole_mark} members "
                       f"[ {BLACKHOLE_COMMUNITY} no-export large:{plan.blackhole_tag} ]")
        out.append("")
    for version in plan.families:
        out.append(f"# ---- IPv{version} ----")
        if plan.filters_by_irr:
            for entry in plan.accept[version]:
                match = "exact" if entry.length == entry.high else f"upto /{entry.high}"
                out.append(f"{po} route-filter-list {plan.irr_list(version)} {entry} {match}")
        # TAG: marca local-pref e origem e segue para a FINAL. 'community set'
        # substitui as communities recebidas (inclusive large): ninguem consegue
        # se passar por cliente mandando a marcacao.
        ps = f"{po} policy-statement {plan.tag_policy(version)}"
        term = f"{ps} term PREFIXOS" if plan.filters_by_irr else f"{ps} term MARCAR"
        if plan.rejects_transit:
            out.append(f"{ps} term TRANSITO-ASNS from as-path {plan.transit_asns}")
            out.append(f"{ps} term TRANSITO-ASNS then reject")
        if plan.filters_by_irr:
            out.append(f"{term} from route-filter-list {plan.irr_list(version)}")
        if plan.filters_aspath:
            out.append(f"{term} from as-path {plan.aspath_name}")
        out.append(f"{term} then local-preference {plan.local_pref}")
        out.append(f"{term} then community set {plan.origin_community}")
        out.append(f"{term} then next policy")
        if plan.filters_by_irr:
            out.append(f"{ps} then reject")

        if plan.accepts_blackhole:
            # Primeira politica do import: um /32 de blackhole cairia no filtro de muito especifico.
            for entry in plan.accept[version]:
                out.append(f"{po} route-filter-list {plan.blackhole_list(version)} {entry} orlonger")
            ps = f"{po} policy-statement {plan.blackhole_list(version)}"
            out.append(f"{ps} term BLACKHOLE from community {plan.blackhole_community}")
            out.append(f"{ps} term BLACKHOLE from route-filter-list {plan.blackhole_list(version)}")
            out.append(f"{ps} term BLACKHOLE from as-path {plan.aspath_name}")
            out.append(f"{ps} term BLACKHOLE then community set {plan.blackhole_mark}")
            out.append(f"{ps} term BLACKHOLE then next-hop discard")
            out.append(f"{ps} term BLACKHOLE then accept")

        ps = f"{po} policy-statement {plan.export_policy(version)}"
        zero = "0.0.0.0/0" if version == 4 else "::/0"
        if plan.exports_full:
            out.append(f"{ps} term BLACKHOLE from community {plan.blackhole_community}")
            out.append(f"{ps} term BLACKHOLE then reject")
            out.append(f"{ps} term TUDO from protocol [ bgp static aggregate ]")
            out.append(f"{ps} term TUDO then accept")
        elif plan.exports_default:
            out.append(f"{ps} term DEFAULT from route-filter {zero} exact")
            out.append(f"{ps} term DEFAULT then accept")
        else:
            if plan.own[version]:
                out.append(f"{ps} term MEUS-BLOCOS from route-filter-list {plan.shared('MEUS-BLOCOS', version)}")
                out.append(f"{ps} term MEUS-BLOCOS then accept")
            out.append(f"{ps} term CLIENTES from community {plan.customer_community}")
            out.append(f"{ps} term CLIENTES then accept")
        out.append(f"{ps} then reject")
        out.append("")

    out.append("# ---- sessao ----")
    out.append(f"# ASN local em routing-options autonomous-system {spec.local_asn}")
    description = clean_text(spec.peer_name) or f"AS{spec.peer_asn}"
    for version in plan.families:
        ip = plan.neighbors[version]
        group = f"set protocols bgp group {plan.session(version)}"
        out.append(f"{group} type external")
        out.append(f"{group} peer-as {spec.peer_asn}")
        if plan.filters_aspath:
            out.append(f"{group} enforce-first-as")
        if plan.accepts_blackhole:
            out.append(f"{group} import {plan.blackhole_list(version)}")
        out.append(f"{group} import {plan.role_import(version)}")
        out.append(f"{group} import {plan.tag_policy(version)}")
        out.append(f"{group} import {plan.role_final(version)}")
        if spec.md5:
            out.append(f'{group} authentication-key "{spec.md5}"')
        out.append(f'{group} neighbor {ip} description "{description}"')
        out.append(f"{group} neighbor {ip} export {plan.export_policy(version)}")
        out.append(
            f"{group} neighbor {ip} family {'inet' if version == 4 else 'inet6'} unicast prefix-limit "
            f"maximum {plan.max_prefix[version]} teardown 90 idle-timeout 30"
        )
        if spec.shutdown:
            out.append(f"deactivate protocols bgp group {plan.session(version)}")
    return "\n".join(compose(plan, "#", shared, out, "")) + "\n"


# ---------------------------------------------------------------------------
# Cisco IOS-XR
# ---------------------------------------------------------------------------


def _xr_prefix_set(name: str, entries: list[Entry]) -> list[str]:
    lines = [f"prefix-set {name}"]
    items = []
    for entry in entries:
        if entry.low == entry.high == entry.length:
            items.append(f"  {entry}")
        elif entry.low == entry.length:
            items.append(f"  {entry} le {entry.high}")
        else:
            items.append(f"  {entry} ge {entry.low} le {entry.high}")
    lines.append(",\n".join(items))
    lines.append("end-set")
    lines.append("!")
    return lines


def render_iosxr(plan: Plan) -> str:
    spec = plan.spec
    shared: list[str] = []
    for version in (4, 6):
        zero = "0.0.0.0/0" if version == 4 else "::/0"
        shared += _xr_prefix_set(plan.shared("BOGONS", version), plan.bogons[version])
        if plan.own[version]:
            shared += _xr_prefix_set(plan.shared("MEUS-BLOCOS", version), plan.own[version])
        shared += [f"prefix-set {plan.shared('MUITO-ESPECIFICO', version)}", f"  {zero} ge {MAX_LEN[version] + 1}", "end-set", "!"]
        shared += [f"prefix-set {plan.shared('DEFAULT', version)}", f"  {zero}", "end-set", "!"]
    shared += [f"as-path-set {plan.bogon_asns}", f"  ios-regex '{BOGON_ASN_REGEX}'", "end-set", "!"]
    shared += [f"large-community-set {plan.customer_community}", f"  {spec.local_asn}:1:2", "end-set", "!"]
    shared += [f"community-set {plan.blackhole_community}", f"  {BLACKHOLE_COMMUNITY}", "end-set", "!"]

    out: list[str] = []
    if plan.filters_aspath:
        out += [f"as-path-set {plan.aspath_name}", f"  ios-regex '{text_cone_regex(plan)}'", "end-set", "!"]
        if plan.rejects_transit:
            out += [f"as-path-set {plan.transit_asns}", f"  ios-regex '{TRANSIT_TEXT_REGEX}'", "end-set", "!"]
    for version in plan.families:
        if plan.filters_by_irr:
            out += _xr_prefix_set(plan.irr_list(version), plan.accept[version])
        if plan.accepts_blackhole:
            full = 32 if version == 4 else 128
            out += _xr_prefix_set(plan.blackhole_list(version),
                                  [Entry(e.network, e.length, full) for e in plan.accept[version]])
        # validation-state so funciona em politica de entrada.
        out.append(f"route-policy {plan.import_policy(version)}")
        if plan.accepts_blackhole:
            # antes das recusas: um /32 de blackhole cairia no filtro de muito especifico.
            out.append(
                f"  if community matches-any {plan.blackhole_community} and destination in "
                f"{plan.blackhole_list(version)} and as-path in {plan.aspath_name} then\n"
                f"    set community ({BLACKHOLE_COMMUNITY}, no-export)\n"
                f"    set large-community ({plan.blackhole_tag})\n"
                "    set next-hop discard\n    done\n  endif"
            )
        out.append(f"  if destination in {plan.shared('BOGONS', version)} then\n    drop\n  endif")
        out.append(f"  if destination in {plan.shared('MUITO-ESPECIFICO', version)} then\n    drop\n  endif")
        if plan.rejects_default:
            out.append(f"  if destination in {plan.shared('DEFAULT', version)} then\n    drop\n  endif")
        if plan.own[version]:
            out.append(f"  if destination in {plan.shared('MEUS-BLOCOS', version)} then\n    drop\n  endif")
        out.append(f"  if as-path in {plan.bogon_asns} then\n    drop\n  endif")
        if plan.rejects_transit:
            out.append(f"  if as-path in {plan.transit_asns} then\n    drop\n  endif")
        if spec.rpki:
            out.append("  if validation-state is invalid then\n    drop\n  endif")
        actions = f"    set local-preference {plan.local_pref}\n    set large-community ({plan.tag})\n    done"
        if plan.filters_by_irr:
            cond = f"destination in {plan.irr_list(version)}"
            if plan.filters_aspath:
                cond += f" and as-path in {plan.aspath_name}"
            out.append(f"  if {cond} then\n{actions}\n  endif")
            out.append("  drop")
        else:
            out.append(actions.replace("    ", "  "))
        out.append("end-policy")
        out.append("!")

        out.append(f"route-policy {plan.export_policy(version)}")
        if plan.exports_full:
            out.append(f"  if community matches-any {plan.blackhole_community} then\n    drop\n  endif")
            out.append("  pass")
        elif plan.exports_default:
            out.append("  # a default sai por default-originate; nada mais e anunciado")
            out.append("  drop")
        else:
            if plan.own[version]:
                out.append(f"  if destination in {plan.shared('MEUS-BLOCOS', version)} then\n    done\n  endif")
            out.append(f"  if large-community matches-any {plan.customer_community} then\n    done\n  endif")
            out.append("  drop")
        out.append("end-policy")
        out.append("!")

    description = clean_text(spec.peer_name) or f"AS{spec.peer_asn}"
    out.append(f"router bgp {spec.local_asn}")
    if spec.rpki:
        out.append(" ! RPKI: nas versoes que exigem, ligue a validacao em cada address-family:")
        for version in plan.families:
            out.append(f" !   address-family {'ipv4' if version == 4 else 'ipv6'} unicast / bgp origin-as validation enable")
    for version in plan.families:
        ip = plan.neighbors[version]
        out.append(f" neighbor {ip}")
        out.append(f"  remote-as {spec.peer_asn}")
        out.append(f"  description {plan.session(version)} {description}")
        if spec.md5:
            out.append(f"  password clear {spec.md5}")
        if spec.shutdown:
            out.append("  shutdown")
        out.append(f"  address-family {'ipv4' if version == 4 else 'ipv6'} unicast")
        out.append(f"   route-policy {plan.import_policy(version)} in")
        out.append(f"   route-policy {plan.export_policy(version)} out")
        out.append(f"   maximum-prefix {plan.max_prefix[version]} 90 restart 30")
        if plan.exports_default:
            out.append("   default-originate")
        out.append("  !")
        out.append(" !")
    out.append("!")
    return "\n".join(compose(plan, "!", shared, out, "!")) + "\n"


# ---------------------------------------------------------------------------
# MikroTik RouterOS v7
# ---------------------------------------------------------------------------


def _ros_range(entry: Entry) -> str:
    if entry.low == entry.high:
        return f"dst in {entry} && dst-len == {entry.high}"
    return f"dst in {entry} && dst-len >= {entry.low} && dst-len <= {entry.high}"


def ros_blocks(lines: list[str], size: int = ROS_SAFE_MODE_BLOCK) -> list[list[str]]:
    """Divide em blocos de ate `size` comandos (comentarios nao contam)."""
    blocks: list[list[str]] = [[]]
    count = 0
    for line in lines:
        is_command = bool(line) and not line.startswith("#")
        if is_command and count == size:
            blocks.append([])
            count = 0
        blocks[-1].append(line)
        count += is_command
    return [block for block in blocks if any(line and not line.startswith("#") for line in block)]


def render_routeros(plan: Plan) -> str:
    """Comandos com caminho completo, para poder dividir em blocos do Safe Mode."""
    spec = plan.spec
    num, rule = "/routing/filter/num-list add", "/routing/filter/rule add"
    shared: list[str] = []
    for low, high in BOGON_ASN_RANGES:
        shared.append(f'{num} list={plan.bogon_asns} range={low if low == high else f"{low}-{high}"}')
    if plan.rejects_transit:
        for asn in TRANSIT_ASNS:
            shared.append(f"{num} list={plan.transit_asns} range={asn}")
    for version in (4, 6):
        for entry in plan.bogons[version]:
            shared.append(f'{rule} chain={plan.shared("BOGONS", version)} rule="if (dst in {entry}) {{ reject }}"')
        for entry in plan.own[version]:
            shared.append(f'{rule} chain={plan.shared("MEUS-BLOCOS", version)} rule="if (dst in {entry}) {{ reject }}"')

    session: list[str] = []
    aspath = ""
    if plan.filters_aspath:
        # v7 casa ASNs inteiros: ^ e $ sao inicio/fim do caminho, + vale por ASN.
        session.append("# ---- AS-PATH do cliente ----")
        aspath = f" && bgp-as-path ^{spec.peer_asn}"
        if plan.cone is not None:
            for asn in plan.cone:
                session.append(f"{num} list={plan.aspath_name} range={asn}")
            aspath += f" && bgp-as-path ^[[:{plan.aspath_name}:]]+\\$"
    for version in plan.families:
        chain = plan.import_policy(version)
        session.append(f"# ---- IPv{version}: entrada ----")
        if plan.accepts_blackhole:
            # antes das recusas: um /32 de blackhole cairia no filtro de muito especifico.
            for entry in plan.accept[version]:
                session.append(
                    f'{rule} chain={chain} rule="if (bgp-communities includes {BLACKHOLE_COMMUNITY} && '
                    f'dst in {entry}{aspath}) {{ set blackhole yes; set bgp-communities {BLACKHOLE_COMMUNITY},no-export; '
                    f'set bgp-large-communities {plan.blackhole_tag}; accept }}"'
                )
        if spec.rpki:
            session.append(f'{rule} chain={chain} rule="rpki-verify RPKI"')
            session.append(f'{rule} chain={chain} rule="if (rpki invalid) {{ reject }}"')
        session.append(f'{rule} chain={chain} rule="jump {plan.shared("BOGONS", version)}"')
        if plan.own[version]:
            session.append(f'{rule} chain={chain} rule="jump {plan.shared("MEUS-BLOCOS", version)}"')
        session.append(f'{rule} chain={chain} rule="if (dst-len > {MAX_LEN[version]}) {{ reject }}"')
        if plan.rejects_default:
            session.append(f'{rule} chain={chain} rule="if (dst-len == 0) {{ reject }}"')
        session.append(f'{rule} chain={chain} rule="if (bgp-as-path [[:{plan.bogon_asns}:]]) {{ reject }}"')
        if plan.rejects_transit:
            session.append(f'{rule} chain={chain} rule="if (bgp-as-path [[:{plan.transit_asns}:]]) {{ reject }}"')
        actions = f"set bgp-local-pref {plan.local_pref}; set bgp-large-communities {plan.tag}; accept"
        if plan.filters_by_irr:
            for entry in plan.accept[version]:
                session.append(f'{rule} chain={chain} rule="if ({_ros_range(entry)}{aspath}) {{ {actions} }}"')
            session.append(f'{rule} chain={chain} rule="reject"')
        else:
            session.append(f'{rule} chain={chain} rule="{actions}"')

        chain = plan.export_policy(version)
        session.append(f"# ---- IPv{version}: saida ----")
        if plan.exports_full:
            session.append(f'{rule} chain={chain} rule="if (bgp-communities includes {BLACKHOLE_COMMUNITY}) {{ reject }}"')
            session.append(f'{rule} chain={chain} rule="accept"')
        elif plan.exports_default:
            session.append(f'{rule} chain={chain} rule="reject"')
            session.append("# a default sai por output.default-originate=always")
        else:
            for entry in plan.own[version]:
                session.append(f'{rule} chain={chain} rule="if (dst in {entry}) {{ accept }}"')
            session.append(f'{rule} chain={chain} rule="if (bgp-large-communities includes {spec.local_asn}:1:2) {{ accept }}"')
            session.append(f'{rule} chain={chain} rule="reject"')

    # A conexao vem por ultimo: as chains ja estao completas quando ela sobe.
    session.append("# ---- sessao ----")
    for version in plan.families:
        parts = [
            f"/routing/bgp/connection add name={plan.session(version)}",
            f"as={spec.local_asn}",
            "local.role=ebgp",
            f"remote.address={plan.neighbors[version]}",
            f"remote.as={spec.peer_asn}",
            f"address-families={'ip' if version == 4 else 'ipv6'}",
            f"input.filter={plan.import_policy(version)}",
            f"output.filter-chain={plan.export_policy(version)}",
            f"input.limit-process-routes-ipv{version}={plan.max_prefix[version]}",
        ]
        if spec.md5:
            parts.append(f'tcp-md5-key="{spec.md5}"')
        if plan.exports_default:
            parts.append("output.default-originate=always")
        if spec.shutdown:
            parts.append("disabled=yes")
        description = clean_text(spec.peer_name)
        if description:
            parts.append(f'comment="{description}"')
        session.append(" ".join(parts))

    parts = [("PARTE 1: OBJETOS COMPARTILHADOS (uma vez por roteador)", shared)] if spec.include_shared else []
    parts.append((f"SESSAO {plan.nome} (AS{spec.peer_asn})", session))
    blocks = [(title, block) for title, lines in parts for block in ros_blocks(lines)]

    out = header_lines(plan, "#")
    if not spec.include_shared:
        out.append("#")
        out.append("# Objetos compartilhados omitidos; precisam ja existir no roteador:")
        out.append(f"#   {', '.join(shared_names(plan))}")
    else:
        out.append("#")
        out.append("# A parte 1 serve a todas as sessoes; colar de novo DUPLICA as regras.")
    for number, (title, block) in enumerate(blocks, start=1):
        commands = sum(1 for line in block if line and not line.startswith("#"))
        out.append("")
        out.append(f"# ==== BLOCO {number} de {len(blocks)} - {title} - {commands} comando(s) ====")
        out.append("# Ctrl+X (Safe Mode), cole este bloco, confira e Ctrl+X de novo para manter")
        out += block
    if len(blocks) > 1:
        plan.warnings.append(
            f"RouterOS: configuracao dividida em {len(blocks)} blocos de ate {ROS_SAFE_MODE_BLOCK} comandos. "
            "Aplique um bloco por Safe Mode: com mais de 100 acoes o Safe Mode sai sem desfazer"
        )
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------
# Arista EOS
# ---------------------------------------------------------------------------
# Sintaxe conferida no NLNOG BGP Filter Guide (exemplos EOS) e nos templates do
# Arista AVD (eos_cli_config_gen). Regex de AS-PATH no modo asn, o padrao do EOS:
# cada numero e um ASN inteiro e '[a-b]' e faixa de ASNs.


def _eos_prefix_list(name: str, entries: list[Entry], version: int) -> list[str]:
    lines = [f"{'ip' if version == 4 else 'ipv6'} prefix-list {name}"]
    for index, entry in enumerate(entries, start=1):
        line = f"   seq {index * 10} permit {entry}"
        if entry.low > entry.length:
            line += f" ge {entry.low}"
        if entry.high > entry.length:
            line += f" le {entry.high}"
        lines.append(line)
    lines.append("!")
    return lines


def _eos_bogon_asn_lines(name: str) -> list[str]:
    lines = []
    for low, high in BOGON_ASN_RANGES:
        term = str(low) if low == high else f"[{low}-{high}]"
        lines.append(f"ip as-path access-list {name} permit _{term}_ any")
    return lines


def render_eos(plan: Plan) -> str:
    spec = plan.spec
    shared: list[str] = []
    for version in (4, 6):
        zero = "0.0.0.0/0" if version == 4 else "::/0"
        full = 32 if version == 4 else 128
        shared += _eos_prefix_list(plan.shared("BOGONS", version), plan.bogons[version], version)
        if plan.own[version]:
            shared += _eos_prefix_list(plan.shared("MEUS-BLOCOS", version), plan.own[version], version)
        too_specific = Entry(ipaddress.ip_network(zero), MAX_LEN[version] + 1, full)
        shared += _eos_prefix_list(plan.shared("MUITO-ESPECIFICO", version), [too_specific], version)
        shared += _eos_prefix_list(plan.shared("DEFAULT", version), [Entry(ipaddress.ip_network(zero), 0, 0)], version)
    shared += _eos_bogon_asn_lines(plan.bogon_asns) + ["!"]
    shared += [f"ip large-community-list {plan.customer_community} permit {spec.local_asn}:1:2", "!"]
    shared += [f"ip community-list {plan.blackhole_community} permit {BLACKHOLE_COMMUNITY}", "!"]
    if plan.accepts_blackhole:
        shared += [f"ip route {DISCARD_NEXT_HOP[4]}/32 Null0 name BLACKHOLE",
                   f"ipv6 route {DISCARD_NEXT_HOP[6]}/128 Null0 name BLACKHOLE", "!"]

    out: list[str] = []
    if plan.filters_aspath:
        out += [f"ip as-path access-list {plan.aspath_name} permit {text_cone_regex(plan)} any", "!"]
        if plan.rejects_transit:
            out += [f"ip as-path access-list {plan.transit_asns} permit {TRANSIT_TEXT_REGEX} any", "!"]
    for version in plan.families:
        ip_kw = "ip" if version == 4 else "ipv6"
        match_prefix = f"match {ip_kw} address prefix-list"
        if plan.filters_by_irr:
            out += _eos_prefix_list(plan.irr_list(version), plan.accept[version], version)
        if plan.accepts_blackhole:
            full = 32 if version == 4 else 128
            out += _eos_prefix_list(plan.blackhole_list(version),
                                    [Entry(e.network, e.length, full) for e in plan.accept[version]], version)

        name = plan.import_policy(version)
        seq = 0

        def entry(kind: str, *body: str) -> None:
            nonlocal seq
            seq += 10
            out.extend([f"route-map {name} {kind} {seq}", *[f"   {line}" for line in body], "!"])

        if plan.accepts_blackhole:
            # antes das recusas: um /32 de blackhole cairia no filtro de muito especifico.
            entry("permit",
                  f"match community {plan.blackhole_community}",
                  f"{match_prefix} {plan.blackhole_list(version)}",
                  f"match as-path {plan.aspath_name}",
                  f"set community {BLACKHOLE_COMMUNITY} no-export",
                  f"set large-community {plan.blackhole_tag}",
                  f"set {ip_kw} next-hop {DISCARD_NEXT_HOP[version]}")
        entry("deny", f"{match_prefix} {plan.shared('BOGONS', version)}")
        entry("deny", f"{match_prefix} {plan.shared('MUITO-ESPECIFICO', version)}")
        if plan.rejects_default:
            entry("deny", f"{match_prefix} {plan.shared('DEFAULT', version)}")
        if plan.own[version]:
            entry("deny", f"{match_prefix} {plan.shared('MEUS-BLOCOS', version)}")
        entry("deny", f"match as-path {plan.bogon_asns}")
        if plan.rejects_transit:
            entry("deny", f"match as-path {plan.transit_asns}")
        if spec.rpki:
            entry("deny", "match origin-as validity invalid")
        # set large-community sem 'additive' substitui as large communities recebidas.
        actions = [f"set local-preference {plan.local_pref}", f"set large-community {plan.tag}"]
        if plan.filters_by_irr:
            matches = [f"{match_prefix} {plan.irr_list(version)}"]
            if plan.filters_aspath:
                matches.append(f"match as-path {plan.aspath_name}")
            entry("permit", *matches, *actions)  # o resto cai no deny implicito do route-map
        else:
            entry("permit", *actions)

        name = plan.export_policy(version)
        seq = 0
        if plan.exports_full:
            entry("deny", f"match community {plan.blackhole_community}")
            entry("permit")
        elif plan.exports_default:
            out.append("! a default sai por default-originate; nada mais e anunciado")
            entry("deny")
        else:
            if plan.own[version]:
                entry("permit", f"{match_prefix} {plan.shared('MEUS-BLOCOS', version)}")
            entry("permit", f"match large-community {plan.customer_community}")

    description = clean_text(spec.peer_name) or f"AS{spec.peer_asn}"
    out.append(f"router bgp {spec.local_asn}")
    for version in plan.families:
        ip = plan.neighbors[version]
        out.append(f"   neighbor {ip} remote-as {spec.peer_asn}")
        out.append(f"   neighbor {ip} description {plan.session(version)} {description}")
        if spec.md5:
            out.append(f"   neighbor {ip} password 0 {spec.md5}")
        if spec.session_type == "ixrs":
            out.append(f"   no neighbor {ip} enforce-first-as")
        else:
            out.append(f"   neighbor {ip} enforce-first-as")
        out.append(f"   neighbor {ip} maximum-routes {plan.max_prefix[version]} warning-limit 90 percent")
        if spec.shutdown:
            out.append(f"   neighbor {ip} shutdown")
    for version in plan.families:
        out.append(f"   address-family {'ipv4' if version == 4 else 'ipv6'}")
        for other in plan.families:
            ip = plan.neighbors[other]
            if other != version:
                # uma familia por sessao: o vizinho da outra familia nao troca rotas aqui.
                out.append(f"      no neighbor {ip} activate")
                continue
            out.append(f"      neighbor {ip} activate")
            out.append(f"      neighbor {ip} route-map {plan.import_policy(version)} in")
            out.append(f"      neighbor {ip} route-map {plan.export_policy(version)} out")
            if plan.exports_default:
                out.append(f"      neighbor {ip} default-originate always")
    out.append("!")
    return "\n".join(compose(plan, "!", shared, out, "!")) + "\n"


# ---------------------------------------------------------------------------
# Nokia SR OS (MD-CLI, formato flat)
# ---------------------------------------------------------------------------
# Sintaxe conferida na referencia de comandos MD-CLI (policy-options e router bgp)
# e no NLNOG BGP Filter Guide. AS-PATH: cada termo e um ASN e a expressao casa o
# caminho todo (como no Junos), sem ^ e $.

_SROS_NO_EXPORT = "65535:65281"  # NO_EXPORT (RFC 1997) pelo valor: vale em qualquer versao


def _sros_prefix_list(name: str, entries: list[Entry]) -> list[str]:
    base = f'/configure policy-options prefix-list "{name}" prefix'
    lines = []
    for entry in entries:
        if entry.low == entry.high == entry.length:
            lines.append(f"{base} {entry} type exact")
        else:
            lines.append(f"{base} {entry} type range start-length {entry.low} end-length {entry.high}")
    return lines


def render_sros(plan: Plan) -> str:
    spec = plan.spec
    po = "/configure policy-options"
    shared: list[str] = []
    for version in (4, 6):
        zero = "0.0.0.0/0" if version == 4 else "::/0"
        full = 32 if version == 4 else 128
        shared += [f'{po} prefix-list "{plan.shared("BOGONS", version)}" prefix {e} type longer'
                   for e in plan.bogons[version]]
        if plan.own[version]:
            shared += _sros_prefix_list(plan.shared("MEUS-BLOCOS", version), plan.own[version])
        shared += _sros_prefix_list(plan.shared("MUITO-ESPECIFICO", version),
                                    [Entry(ipaddress.ip_network(zero), MAX_LEN[version] + 1, full)])
        shared += _sros_prefix_list(plan.shared("DEFAULT", version), [Entry(ipaddress.ip_network(zero), 0, 0)])
    terms = "|".join(str(low) if low == high else f"[{low}-{high}]" for low, high in BOGON_ASN_RANGES)
    shared.append(f'{po} as-path "{plan.bogon_asns}" expression ".* ({terms}) .*"')
    shared.append(f'{po} community "{plan.customer_community}" member "{spec.local_asn}:1:2"')
    shared.append(f'{po} community "{plan.origin_community}" member "{plan.tag}"')
    shared.append(f'{po} community "{plan.blackhole_community}" member "{BLACKHOLE_COMMUNITY}"')
    if plan.accepts_blackhole:
        for member in (BLACKHOLE_COMMUNITY, _SROS_NO_EXPORT, plan.blackhole_tag):
            shared.append(f'{po} community "{plan.blackhole_mark}" member "{member}"')
        shared.append(f'/configure router "Base" static-routes route {DISCARD_NEXT_HOP[4]}/32 '
                      "route-type unicast blackhole admin-state enable")
        shared.append(f'/configure router "Base" static-routes route {DISCARD_NEXT_HOP[6]}/128 '
                      "route-type unicast blackhole admin-state enable")

    out: list[str] = []
    if plan.filters_aspath:
        out.append(f'{po} as-path "{plan.aspath_name}" expression {junos_cone_regex(plan)}')
        if plan.rejects_transit:
            out.append(f'{po} as-path "{plan.transit_asns}" expression {junos_transit_regex()}')
    for version in plan.families:
        if plan.filters_by_irr:
            out += _sros_prefix_list(plan.irr_list(version), plan.accept[version])
        if plan.accepts_blackhole:
            full = 32 if version == 4 else 128
            out += _sros_prefix_list(plan.blackhole_list(version),
                                     [Entry(e.network, e.length, full) for e in plan.accept[version]])

        pol = f'{po} policy-statement "{plan.import_policy(version)}"'
        number = 0

        def entry(froms: list[str], actions: list[str]) -> None:
            nonlocal number
            number += 10
            out.extend(f"{pol} entry {number} from {f}" for f in froms)
            out.extend(f"{pol} entry {number} action {a}" for a in actions)

        if plan.accepts_blackhole:
            # antes das recusas: um /32 de blackhole cairia no filtro de muito especifico.
            entry([f'prefix-list ["{plan.blackhole_list(version)}"]',
                   f'community name "{plan.blackhole_community}"',
                   f'as-path name "{plan.aspath_name}"'],
                  ["action-type accept", f'community replace ["{plan.blackhole_mark}"]',
                   f"next-hop {DISCARD_NEXT_HOP[version]}"])
        reject = ["action-type reject"]
        entry([f'prefix-list ["{plan.shared("BOGONS", version)}"]'], reject)
        entry([f'prefix-list ["{plan.shared("MUITO-ESPECIFICO", version)}"]'], reject)
        if plan.rejects_default:
            entry([f'prefix-list ["{plan.shared("DEFAULT", version)}"]'], reject)
        if plan.own[version]:
            entry([f'prefix-list ["{plan.shared("MEUS-BLOCOS", version)}"]'], reject)
        entry([f'as-path name "{plan.bogon_asns}"'], reject)
        if plan.rejects_transit:
            entry([f'as-path name "{plan.transit_asns}"'], reject)
        if spec.rpki:
            entry(["origin-validation-state invalid"], reject)
        # community replace troca TODAS as communities recebidas (padrao e large) pela marca de origem.
        actions = ["action-type accept", f"local-preference {plan.local_pref}",
                   f'community replace ["{plan.origin_community}"]']
        if plan.filters_by_irr:
            froms = [f'prefix-list ["{plan.irr_list(version)}"]']
            if plan.filters_aspath:
                froms.append(f'as-path name "{plan.aspath_name}"')
            entry(froms, actions)
            out.append(f"{pol} default-action action-type reject")
        else:
            out.extend(f"{pol} default-action {a}" for a in actions)

        pol = f'{po} policy-statement "{plan.export_policy(version)}"'
        number = 0
        if plan.exports_full:
            entry([f'community name "{plan.blackhole_community}"'], reject)
            entry(["protocol name [bgp]"], ["action-type accept"])
        elif plan.exports_default:
            out.append("# a default sai por send-default; nada mais e anunciado")
        else:
            if plan.own[version]:
                entry([f'prefix-list ["{plan.shared("MEUS-BLOCOS", version)}"]'], ["action-type accept"])
            entry([f'community name "{plan.customer_community}"'], ["action-type accept"])
        out.append(f"{pol} default-action action-type reject")

    description = clean_text(spec.peer_name) or f"AS{spec.peer_asn}"
    for version in plan.families:
        family = "ipv4" if version == 4 else "ipv6"
        group = f'/configure router "Base" bgp group "{plan.session(version)}"'
        out.append(f"# ---- IPv{version}: sessao ----")
        if spec.shutdown:
            out.append(f"{group} admin-state disable")
        out += [
            f"{group} type external",
            f"{group} peer-as {spec.peer_asn}",
            f'{group} description "{description}"',
            f"{group} family {family} true",
            f'{group} import policy ["{plan.import_policy(version)}"]',
            f'{group} export policy ["{plan.export_policy(version)}"]',
            f"{group} prefix-limit {family} maximum {plan.max_prefix[version]} threshold 90 idle-timeout 30 post-import true",
        ]
        if spec.md5:
            out.append(f'{group} authentication-key "{spec.md5}"')
        if spec.session_type != "ixrs":
            # padrao e false; sem update-fault-tolerance uma rota fora da regra derruba a sessao.
            out.append(f"{group} enforce-first-as true")
            out.append(f"{group} error-handling update-fault-tolerance true")
        if spec.rpki:
            out.append(f"{group} origin-validation {family} true")
        if plan.exports_default:
            out.append(f"{group} send-default {family} true")
        out.append(f'/configure router "Base" bgp neighbor "{plan.neighbors[version]}" group "{plan.session(version)}"')
    return "\n".join(compose(plan, "#", shared, out, "#")) + "\n"


RENDERERS = {
    "huawei": render_huawei,
    "junos": render_junos,
    "iosxr": render_iosxr,
    "routeros": render_routeros,
    "eos": render_eos,
    "sros": render_sros,
}


def generate(spec: SessionSpec) -> dict:
    """Valida, monta a politica e renderiza. Retorna config, avisos e checklist."""
    profile = spec.profile
    if profile is not None:
        try:
            from . import perfil
        except ImportError:  # executado como script
            import perfil  # type: ignore[no-redef]
        perfil.validate(spec)
        if not str(spec.local_asn or "").strip():
            spec.local_asn = profile.local_asn  # type: ignore[attr-defined]
    plan = build_plan(spec)
    if profile is not None:
        if plan.spec.local_asn != profile.local_asn:  # type: ignore[attr-defined]
            raise SpecError(f"ASN local AS{plan.spec.local_asn} diferente do perfil (AS{profile.local_asn})")  # type: ignore[attr-defined]
        # Com perfil os seus blocos vem da prefix-list do roteador.
        plan.warnings[:] = [w for w in plan.warnings if not w.startswith("Nenhum bloco proprio")]
        config = perfil.render(plan, profile)  # type: ignore[arg-type]
        items = perfil.checklist(plan, profile)  # type: ignore[arg-type]
    else:
        config = RENDERERS[spec.vendor](plan)
        items = checklist(plan)
    return {
        "vendor": spec.vendor,
        "vendor_name": VENDORS[spec.vendor],
        "session_type": spec.session_type,
        "session_name": SESSION_TYPES[spec.session_type],
        "config": config,
        "warnings": plan.warnings,
        "checklist": items,
        "profile": getattr(profile, "name", None),
        "apply_steps": apply_steps(plan),
        "short_name": plan.nome,
        "name_prefix": spec.name_prefix,
        "reuse_role_policies": plan.reuse_role_policies,
        "accepted": {"ipv4": len(plan.accept[4]), "ipv6": len(plan.accept[6])},
        "max_prefix": {"ipv4": plan.max_prefix[4], "ipv6": plan.max_prefix[6]},
    }
