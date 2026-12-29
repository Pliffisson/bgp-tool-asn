"""Perfil do roteador: gera a configuracao Junos encaixada no que ja existe na caixa.

O perfil (JSON local, fora do repositorio) diz quais listas, communities e
politicas o roteador ja tem e como elas se chamam. Com ele, a sessao nova
reaproveita o padrao da caixa em vez de criar objetos paralelos:

- upstream novo: CM-UP-<NOME> (LOCAL:1000:N) + BGPVx-TAG-<NOME> +
  EXPORT-<NOME>-Vx + group com import UPSTREAM-IMPORT -> TAG -> UPSTREAM-FINAL;
- cliente novo: PL-Vx-<NOME> do IRR, CM-<NOME> (LOCAL:2000:N), recusa da lista
  do cliente na UPSTREAM-IMPORT, group com import
  CLIENTE-IMPORT -> TAG -> CLIENTE-FINAL;
- uma vez por caixa: CM-CLIENTES (LOCAL:2000:0) e os terms que fazem os EXPORTs
  das operadoras ja cadastradas anunciarem seus blocos e os clientes;
- com communities.no_announce_base: CM-NAO-<OPERADORA> (LOCAL:3000:N, o mesmo N
  da operadora) e um term NAO-<OPERADORA> antes do term dos blocos em cada EXPORT,
  que recusa a rota marcada. Cliente novo sai com um term NAO-<OPERADORA> por
  operadora no BGPVx-TAG-<NOME>, desativado: 'activate' tira o cliente dela.

No Junos uma community com varios members so casa se a rota tiver TODOS eles.
Por isso CM-CLIENTES e um valor generico (2000:0, como CM-UPSTREAM e 1000:0)
aplicado a toda rota de cliente, e nao uma lista de clientes.
"""

from __future__ import annotations

import ipaddress
import json
import re
from dataclasses import dataclass, field

try:
    from . import bgpgen
except ImportError:  # executado como script
    import bgpgen  # type: ignore[no-redef]

_NAME_OK = re.compile(r"[A-Za-z0-9_-]{1,64}")
SUPPORTED = {"customer", "upstream"}


def _name(value: object, key: str, template: bool = False) -> str:
    text = str(value or "").strip()
    probe = text.replace("{v}", "4") if template else text
    if not _NAME_OK.fullmatch(probe) or (template and "{v}" not in text):
        hint = " (use {v} no lugar da familia, ex.: PL-V{v}-MEUS)" if template else ""
        raise bgpgen.SpecError(f"Perfil: '{key}' invalido: {text!r}{hint}")
    return text


def _per_family(value: object, key: str) -> dict[int, list[str]]:
    """Lista unica (vale para IPv4 e IPv6) ou {"4": [...], "6": [...]}."""
    if isinstance(value, dict):
        raw = {4: value.get("4") or [], 6: value.get("6") or []}
    else:
        raw = {4: value or [], 6: value or []}
    if not all(isinstance(items, list) for items in raw.values()):
        raise bgpgen.SpecError(f"Perfil: '{key}' deve ser uma lista ou {{\"4\": [...], \"6\": [...]}}")
    return {version: [_name(x, key).upper() for x in items] for version, items in raw.items()}


def _choice(value: object, key: str, options: tuple[str, ...]) -> str:
    text = str(value or "").strip().lower()
    if text not in options:
        raise bgpgen.SpecError(f"Perfil: '{key}' deve ser {' ou '.join(options)}")
    return text


def _int(value: object, key: str, low: int = 0, high: int = 4294967295) -> int:
    try:
        number = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise bgpgen.SpecError(f"Perfil: '{key}' deve ser numero") from exc
    if not low <= number <= high:
        raise bgpgen.SpecError(f"Perfil: '{key}' fora da faixa {low}-{high}")
    return number


def _accepted(value: object) -> dict[str, str]:
    """{"prefixo": "motivo"} -> prefixos normalizados; motivo obrigatorio para lembrar o porque."""
    if not value:
        return {}
    if not isinstance(value, dict):
        raise bgpgen.SpecError("Perfil: 'accepted_no_roa' deve ser {\"prefixo\": \"motivo\"}")
    out: dict[str, str] = {}
    for prefix, reason in value.items():
        try:
            net = ipaddress.ip_network(str(prefix).strip(), strict=True)
        except ValueError as exc:
            raise bgpgen.SpecError(f"Perfil: accepted_no_roa: prefixo invalido '{prefix}'") from exc
        if not str(reason or "").strip():
            raise bgpgen.SpecError(f"Perfil: accepted_no_roa: informe o motivo de {prefix}")
        out[str(net)] = str(reason).strip()[:200]
    return out


def _upstreams(value: dict) -> tuple[dict[str, int], dict[str, str]]:
    """{"NOME": numero} ou {"NOME": {"id": numero, "export": "EXPORT-X-V{v}"}}."""
    ids: dict[str, int] = {}
    exports: dict[str, str] = {}
    for key, item in value.items():
        nome = _name(key, "upstreams").upper()
        if isinstance(item, dict):
            ids[nome] = _int(item.get("id"), f"upstreams.{key}.id", 1)
            if item.get("export"):
                exports[nome] = _name(item["export"], f"upstreams.{key}.export", True)
        else:
            ids[nome] = _int(item, f"upstreams.{key}", 1)
    return ids, exports


@dataclass
class Profile:
    name: str
    local_asn: int
    own_prefix_list: str
    own_term: str
    bogons_list: str
    as_bogons_group: str
    as_path_long: str | None
    extra_reject_lists: list[str]
    upstream_import: str
    upstream_final: str
    upstream_import_customer_before: str
    upstream_import_customers: dict[int, list[str]]
    export_final_term: str
    customer_import: str
    customer_final: str
    customer_default_export: str | None
    internal_communities: str
    customers_community: str
    customers_community_id: int
    upstream_community_prefix: str
    customer_community_prefix: str
    upstream_base: int
    customer_base: int
    # Numero N do cliente em LOCAL:<customer_base>:N: "vlan" (informado, 1-4094) ou "asn" (ASN do cliente).
    customer_id: str
    upstreams: dict[str, int]
    customers: dict[str, dict] = field(default_factory=dict)
    lengths: dict[int, tuple[int, int]] = field(default_factory=lambda: {4: (8, 24), 6: (16, 48)})
    # Prefixos proprios sem ROA por motivo conhecido (ex.: bloco alugado cujo dono nao emite ROA):
    # o painel deixa de alertar e mostra o motivo. Nao entra em nenhuma config gerada.
    accepted_no_roa: dict[str, str] = field(default_factory=dict)
    # Nome do EXPORT da operadora quando foge de EXPORT-<NOME>-V{v} (ex.: community CM-UP-OPERADORA3,
    # export EXPORT-OP3-V4). No JSON: "upstreams": {"OPERADORA3": {"id": 3, "export": "EXPORT-OP3-V{v}"}}.
    upstream_exports: dict[str, str] = field(default_factory=dict)
    # Desvio por operadora: rota com LOCAL:<no_announce_base>:N nao vai para a operadora N.
    # None (padrao) desliga: o gerador nao cria CM-NAO-* nem os terms NAO-*.
    no_announce_base: int | None = None
    no_announce_prefix: str = "CM-NAO-"

    # ---- carga ----
    @classmethod
    def from_dict(cls, data: dict) -> "Profile":
        if not isinstance(data, dict):
            raise bgpgen.SpecError("Perfil: o arquivo deve ser um objeto JSON")
        comm = data.get("communities") or {}
        upstreams = data.get("upstreams") or {}
        if not isinstance(upstreams, dict):
            raise bgpgen.SpecError("Perfil: 'upstreams' deve ser {\"NOME\": numero}")
        upstream_ids, upstream_exports = _upstreams(upstreams)
        customers = data.get("customers") or {}
        lengths = {}
        for version, default in ((4, (8, 24)), (6, (16, 48))):
            pair = (data.get("lengths") or {}).get(str(version), default)
            lengths[version] = (_int(pair[0], f"lengths.{version}", 0, 128), _int(pair[1], f"lengths.{version}", 0, 128))
        profile = cls(
            name=str(data.get("name") or "perfil"),
            local_asn=bgpgen.parse_asn(data.get("local_asn", ""), "Perfil: local_asn"),
            own_prefix_list=_name(data.get("own_prefix_list"), "own_prefix_list", True),
            own_term=_name(data.get("own_term"), "own_term"),
            bogons_list=_name(data.get("bogons_list"), "bogons_list", True),
            as_bogons_group=_name(data.get("as_bogons_group"), "as_bogons_group"),
            as_path_long=_name(data["as_path_long"], "as_path_long") if data.get("as_path_long") else None,
            extra_reject_lists=[_name(x, "extra_reject_lists", True) for x in data.get("extra_reject_lists") or []],
            upstream_import=_name(data.get("upstream_import"), "upstream_import", True),
            upstream_final=_name(data.get("upstream_final"), "upstream_final", True),
            upstream_import_customer_before=_name(
                data.get("upstream_import_customer_before"), "upstream_import_customer_before"),
            upstream_import_customers=_per_family(data.get("upstream_import_customers"), "upstream_import_customers"),
            export_final_term=_name(data.get("export_final_term"), "export_final_term"),
            customer_import=_name(data.get("customer_import"), "customer_import", True),
            customer_final=_name(data.get("customer_final"), "customer_final", True),
            customer_default_export=(_name(data["customer_default_export"], "customer_default_export", True)
                                     if data.get("customer_default_export") else None),
            internal_communities=_name(comm.get("internal"), "communities.internal"),
            customers_community=_name(comm.get("customers"), "communities.customers"),
            customers_community_id=_int(comm.get("customers_id", 0), "communities.customers_id"),
            upstream_community_prefix=_name(comm.get("upstream_prefix"), "communities.upstream_prefix"),
            customer_community_prefix=_name(comm.get("customer_prefix"), "communities.customer_prefix"),
            upstream_base=_int(comm.get("upstream_base"), "communities.upstream_base"),
            customer_base=_int(comm.get("customer_base"), "communities.customer_base"),
            customer_id=_choice(comm.get("customer_id", "asn"), "communities.customer_id", ("vlan", "asn")),
            upstreams=upstream_ids,
            upstream_exports=upstream_exports,
            customers={
                _name(k, "customers").upper(): {
                    "community": _name(v.get("community"), f"customers.{k}.community"),
                    "id": _int(v.get("id"), f"customers.{k}.id", 1),
                }
                for k, v in customers.items()
            },
            lengths=lengths,
            accepted_no_roa=_accepted(data.get("accepted_no_roa")),
            no_announce_base=(_int(comm["no_announce_base"], "communities.no_announce_base")
                              if comm.get("no_announce_base") is not None else None),
            no_announce_prefix=_name(comm.get("no_announce_prefix") or "CM-NAO-", "communities.no_announce_prefix"),
        )
        if profile.upstream_base == profile.customer_base:
            raise bgpgen.SpecError("Perfil: upstream_base e customer_base precisam ser diferentes")
        if profile.no_announce_base in (profile.upstream_base, profile.customer_base):
            raise bgpgen.SpecError("Perfil: no_announce_base precisa ser diferente de upstream_base e customer_base")
        return profile

    @classmethod
    def load(cls, path: str) -> "Profile":
        try:
            with open(path, encoding="utf-8") as file:
                data = json.load(file)
        except OSError as exc:
            raise bgpgen.SpecError(f"Perfil: nao consegui ler {path}: {exc.strerror}") from exc
        except json.JSONDecodeError as exc:
            raise bgpgen.SpecError(f"Perfil: JSON invalido em {path}: linha {exc.lineno}") from exc
        return cls.from_dict(data)

    # ---- nomes ----
    @staticmethod
    def v(template: str, version: int) -> str:
        return template.replace("{v}", str(version))

    def upstream_export(self, nome: str, version: int) -> str:
        template = self.upstream_exports.get(nome)
        return self.v(template, version) if template else f"EXPORT-{nome}-V{version}"

    def large(self, base: int, number: int) -> str:
        return f"large:{self.local_asn}:{base}:{number}"

    def no_announce(self, nome: str, number: int) -> tuple[str, str] | None:
        """(nome, valor) da community 'nao anunciar para a operadora', ou None se desligado."""
        if self.no_announce_base is None:
            return None
        return f"{self.no_announce_prefix}{nome}", self.large(self.no_announce_base, number)


# ---------------------------------------------------------------------------
# Validacao e geracao
# ---------------------------------------------------------------------------


def community_for(profile: Profile, plan: bgpgen.Plan) -> tuple[str, int, bool]:
    """(nome, numero, ja_existe) da community do vizinho."""
    nome, spec = plan.nome, plan.spec
    if spec.session_type == "upstream":
        if nome in profile.upstreams:
            return f"{profile.upstream_community_prefix}{nome}", profile.upstreams[nome], True
        used = set(profile.upstreams.values())
        number = spec.community_id or (max(used, default=0) + 1)
        if number in used:
            raise bgpgen.SpecError(f"{profile.upstream_base}:{number} ja e de outra operadora no perfil")
        return f"{profile.upstream_community_prefix}{nome}", number, False
    if nome in profile.customers:
        known = profile.customers[nome]
        return known["community"], known["id"], True
    used = {c["id"] for c in profile.customers.values()} | {profile.customers_community_id}
    if profile.customer_id == "vlan":
        if not spec.community_id:
            raise bgpgen.SpecError(
                f"Informe a VLAN do cliente: ela vira a community {profile.customer_base}:<VLAN>")
        if not 1 <= spec.community_id <= 4094:
            raise bgpgen.SpecError("VLAN do cliente deve estar entre 1 e 4094")
    number = spec.community_id or spec.peer_asn
    if number in used:
        raise bgpgen.SpecError(f"{profile.customer_base}:{number} ja e de outro cliente no perfil")
    return f"{profile.customer_community_prefix}{nome}", number, False


def render(plan: bgpgen.Plan, profile: Profile) -> str:
    spec = plan.spec
    po = "set policy-options"
    ipo = "insert policy-options"
    customer = spec.session_type == "customer"
    comm_name, comm_id, comm_exists = community_for(profile, plan)
    base = profile.customer_base if customer else profile.upstream_base
    nome = plan.nome
    families = plan.families

    # ---------------- parte 1: uma vez por caixa ----------------
    shared: list[str] = [
        f"{po} community {profile.customers_community} members "
        f"{profile.large(profile.customer_base, profile.customers_community_id)}",
        f"{po} community {profile.internal_communities} members "
        f"{profile.large(profile.customer_base, profile.customers_community_id)}",
    ]
    for up in sorted(profile.upstreams):
        mark = profile.no_announce(up, profile.upstreams[up])
        if mark:
            shared.append(f"{po} community {mark[0]} members {mark[1]}")
        for version in (4, 6):
            ps = f"{po} policy-statement {profile.upstream_export(up, version)}"
            shared.append(f"{ps} term {profile.own_term} from prefix-list {profile.v(profile.own_prefix_list, version)}")
            shared.append(f"{ps} term {profile.own_term} then accept")
            shared.append(f"{ps} term CLIENTES from community {profile.customers_community}")
            shared.append(f"{ps} term CLIENTES then accept")
            ips = f"{ipo} policy-statement {profile.upstream_export(up, version)}"
            shared.append(f"{ips} term {profile.own_term} before term {profile.export_final_term}")
            shared.append(f"{ips} term CLIENTES before term {profile.export_final_term}")
            shared += _no_announce_export(profile, up, profile.upstreams[up], version)
    if customer:
        for version in (4, 6):
            low, high = profile.lengths[version]
            zero = "0.0.0.0/0" if version == 4 else "::/0"
            ps = f"{po} policy-statement {profile.v(profile.customer_import, version)}"
            shared.append("")
            shared.append(f"{ps} term LIMPA-COMMUNITIES then community delete {profile.internal_communities}")
            rejects = [(profile.own_term, profile.own_prefix_list)] + [
                (re.sub(r"^PL-V\{v\}-", "", name).replace("{v}", "") or "LISTA", name)
                for name in profile.extra_reject_lists
            ] + [("BOGONS", profile.bogons_list)]
            for term, lst in rejects:
                shared.append(f"{ps} term {term} from prefix-list-filter {profile.v(lst, version)} orlonger")
                shared.append(f"{ps} term {term} then reject")
            shared.append(f"{ps} term ASN-BOGON from as-path-group {profile.as_bogons_group}")
            shared.append(f"{ps} term ASN-BOGON then reject")
            if profile.as_path_long:
                shared.append(f"{ps} term AS-PATH-LONGO from as-path {profile.as_path_long}")
                shared.append(f"{ps} term AS-PATH-LONGO then reject")
            if spec.rpki:
                shared.append(f"{ps} term RPKI-INVALIDO from validation-database invalid")
                shared.append(f"{ps} term RPKI-INVALIDO then reject")
            ps = f"{po} policy-statement {profile.v(profile.customer_final, version)}"
            shared.append(f"{ps} term ACEITA from route-filter {zero} prefix-length-range /{low}-/{high}")
            shared.append(f"{ps} term ACEITA then community add {profile.customers_community}")
            shared.append(f"{ps} term ACEITA then local-preference {plan.local_pref}")
            shared.append(f"{ps} term ACEITA then accept")
            shared.append(f"{ps} term REJEITA then reject")

    # ---------------- parte 2: a sessao ----------------
    out: list[str] = []
    if not comm_exists:
        out.append(f"{po} community {comm_name} members {profile.large(base, comm_id)}")
        out.append(f"{po} community {profile.internal_communities} members {profile.large(base, comm_id)}")
    up_mark = None if customer else profile.no_announce(nome, comm_id)
    if up_mark and not comm_exists:
        out.append(f"{po} community {up_mark[0]} members {up_mark[1]}")

    if customer:
        # AS-PATH do cliente: comeca com o ASN dele e so tem ASNs do cone;
        # sem grandes operadoras no caminho. 'set' repetido nao duplica no Junos.
        out.append(f"{po} as-path {plan.aspath_name} {bgpgen.junos_cone_regex(plan)}")
        if plan.rejects_transit:
            out.append(f"{po} as-path {plan.transit_asns} {bgpgen.junos_transit_regex()}")
        if plan.accepts_blackhole:
            # 'community set' troca tudo o que o cliente mandou: 65535:666 + no-export + marca de blackhole.
            out.append(f"{po} community {plan.blackhole_community} members {bgpgen.BLACKHOLE_COMMUNITY}")
            out.append(f"{po} community {plan.blackhole_mark} members "
                       f"[ {bgpgen.BLACKHOLE_COMMUNITY} no-export large:{plan.blackhole_tag} ]")
        lists = {}
        for version in (4, 6):
            if plan.accept[version]:
                lists[version] = f"PL-V{version}-{nome}"
                for entry in plan.accept[version]:
                    out.append(f"{po} prefix-list {lists[version]} {entry}")
        # Nao aceitar os prefixos do cliente vindos de operadora.
        for version, lst in lists.items():
            if nome not in profile.upstream_import_customers[version]:
                ps = f"policy-statement {profile.v(profile.upstream_import, version)}"
                out.append(f"{po} {ps} term {nome} from prefix-list-filter {lst} orlonger")
                out.append(f"{po} {ps} term {nome} then reject")
                out.append(f"{ipo} {ps} term {nome} before term {profile.upstream_import_customer_before}")

    for version in families:
        out.append("")
        out.append(f"# ---- IPv{version} ----")
        ps = f"{po} policy-statement BGPV{version}-TAG-{nome}"
        if customer and plan.accepts_blackhole:
            # Primeira politica do import: um /32 cairia nos filtros da CLIENTE-IMPORT.
            bh = f"{po} policy-statement {plan.blackhole_list(version)}"
            out.append(f"{bh} term BLACKHOLE from community {plan.blackhole_community}")
            out.append(f"{bh} term BLACKHOLE from prefix-list-filter PL-V{version}-{nome} orlonger")
            out.append(f"{bh} term BLACKHOLE from as-path {plan.aspath_name}")
            out.append(f"{bh} term BLACKHOLE then community set {plan.blackhole_mark}")
            out.append(f"{bh} term BLACKHOLE then next-hop discard")
            out.append(f"{bh} term BLACKHOLE then accept")
        if customer:
            if plan.rejects_transit:
                out.append(f"{ps} term TRANSITO-ASNS from as-path {plan.transit_asns}")
                out.append(f"{ps} term TRANSITO-ASNS then reject")
            # Desvio: um term por operadora, desativado. So marca (sem accept): PREFIXOS segue validando.
            for up in sorted(profile.upstreams):
                mark = profile.no_announce(up, profile.upstreams[up])
                if mark:
                    out.append(f"{ps} term NAO-{up} from prefix-list-filter PL-V{version}-{nome} orlonger")
                    out.append(f"{ps} term NAO-{up} then community add {mark[0]}")
            out.append(f"{ps} term PREFIXOS from prefix-list-filter PL-V{version}-{nome} orlonger")
            out.append(f"{ps} term PREFIXOS from as-path {plan.aspath_name}")
            out.append(f"{ps} term PREFIXOS then community add {comm_name}")
            out.append(f"{ps} term PREFIXOS then next policy")
            out.append(f"{ps} then reject")
            for up in sorted(profile.upstreams):
                if profile.no_announce(up, profile.upstreams[up]):
                    out.append(f"deactivate policy-options policy-statement BGPV{version}-TAG-{nome} term NAO-{up}")
        else:
            out.append(f"{ps} term TAG then community add {comm_name}")

        export = f"EXPORT-{nome}-V{version}" if customer else profile.upstream_export(nome, version)
        ps = f"{po} policy-statement {export}"
        own = f"{ps} term {profile.own_term} from prefix-list {profile.v(profile.own_prefix_list, version)}"
        if customer and plan.exports_default and profile.customer_default_export:
            export = profile.v(profile.customer_default_export, version)
        elif customer and plan.exports_default:
            zero = "0.0.0.0/0" if version == 4 else "::/0"
            out.append(f"{ps} term DEFAULT from route-filter {zero} exact")
            out.append(f"{ps} term DEFAULT then accept")
            out.append(f"{ps} term {profile.export_final_term} then reject")
        else:
            if up_mark and not comm_exists:
                out += _no_announce_export(profile, nome, comm_id, version)
            out.append(own)
            out.append(f"{ps} term {profile.own_term} then accept")
            if customer and plan.exports_full:
                out.append(f"{ps} term BLACKHOLE from community {plan.blackhole_community}")
                out.append(f"{ps} term BLACKHOLE then reject")
                out.append(f"{ps} term TUDO from protocol bgp")
                out.append(f"{ps} term TUDO then accept")
            else:
                out.append(f"{ps} term CLIENTES from community {profile.customers_community}")
                out.append(f"{ps} term CLIENTES then accept")
            out.append(f"{ps} term {profile.export_final_term} then reject")

        group = f"set protocols bgp group BGP-{nome}-v{version}"
        imports = (profile.customer_import, profile.customer_final) if customer else (
            profile.upstream_import, profile.upstream_final)
        out.append(f"{group} type external")
        out.append(f"{group} peer-as {spec.peer_asn}")
        if customer:
            out.append(f"{group} enforce-first-as")
        if customer and plan.accepts_blackhole:
            out.append(f"{group} import {plan.blackhole_list(version)}")
        out.append(f"{group} import {profile.v(imports[0], version)}")
        out.append(f"{group} import BGPV{version}-TAG-{nome}")
        out.append(f"{group} import {profile.v(imports[1], version)}")
        if spec.md5:
            out.append(f'{group} authentication-key "{spec.md5}"')
        ip = plan.neighbors[version]
        description = bgpgen.clean_text(spec.peer_name) or f"AS{spec.peer_asn}"
        out.append(f'{group} neighbor {ip} description "{description}"')
        out.append(f"{group} neighbor {ip} export {export}")
        out.append(
            f"{group} neighbor {ip} family {'inet' if version == 4 else 'inet6'} unicast prefix-limit "
            f"maximum {plan.max_prefix[version]} teardown 90 idle-timeout 30"
        )
        if spec.shutdown:
            out.append(f"deactivate protocols bgp group BGP-{nome}-v{version}")

    # ---------------- cabecalho ----------------
    head = [
        f"# ASN Toolkit - {bgpgen.SESSION_TYPES[spec.session_type]} - Juniper Junos - perfil {profile.name}",
        f"# Vizinho: AS{spec.peer_asn} ({bgpgen.clean_text(spec.peer_name) or '-'})"
        + (f" AS-SET {bgpgen.clean_text(spec.as_set or '')}" if spec.as_set else ""),
        f"# ASN local: AS{spec.local_asn}",
    ]
    if customer:
        head.append(f"# Prefixos aceitos: {len(plan.accept[4])} IPv4 / {len(plan.accept[6])} IPv6 (PL-Vx-{nome})")
    if customer:
        cone = (f"so ASNs do cone ({len(plan.cone)})" if plan.cone is not None
                else "cone grande demais para listar")
        head.append(f"# AS-PATH: comeca com AS{spec.peer_asn}, {cone}"
                    + (", sem grandes operadoras" if plan.rejects_transit else ""))
        if plan.accepts_blackhole:
            head.append(f"# Blackhole: aceita {bgpgen.BLACKHOLE_COMMUNITY} dentro de PL-Vx-{nome} "
                        "(next-hop discard, no-export)")
    head.append(f"# Community: {comm_name} = {profile.large(base, comm_id)}" + (" (ja existe)" if comm_exists else " (nova)"))
    if up_mark:
        head.append(f"# Nao anunciar para {nome}: marque a rota com {up_mark[0]} = {up_mark[1]}")
    if customer and profile.no_announce_base is not None and profile.upstreams:
        head.append(f"# Tirar {nome} de uma operadora: activate policy-options policy-statement "
                    f"BGPVx-TAG-{nome} term NAO-<OPERADORA> (sai desativado)")
    for version in families:
        imports = (profile.customer_import, profile.customer_final) if customer else (
            profile.upstream_import, profile.upstream_final)
        first = f"{plan.blackhole_list(version)} -> " if customer and plan.accepts_blackhole else ""
        head.append(
            f"# IPv{version}: BGP-{nome}-v{version}  import {first}{profile.v(imports[0], version)} -> "
            f"BGPV{version}-TAG-{nome} -> {profile.v(imports[1], version)}"
        )
    head.append("# REVISE ANTES DE APLICAR. Nada aqui foi aplicado no roteador.")
    head.append("#")
    head.append("# Antes de colar, confira que estes nomes ainda nao existem (deve voltar vazio):")
    head.append(f'#   show configuration | display set | match "{nome}"')
    head.append("#")
    head.append("# Como aplicar com rollback:")
    for number, step in enumerate(bgpgen.apply_steps(plan), start=1):
        head.append(f"#   {number}. {step}")
    head.append("")

    result = list(head)
    if spec.include_shared:
        ups = ", ".join(sorted(profile.upstreams)) or "nenhuma"
        result.append("# ==== PARTE 1: UMA VEZ POR CAIXA ====")
        result.append(f"# Cria {profile.customers_community} e faz os EXPORTs das operadoras ({ups}) anunciarem")
        result.append(f"# {profile.own_term} e as rotas de clientes. A CAIXA PASSA A ANUNCIAR SEUS BLOCOS.")
        if customer:
            result.append("# Tambem cria as politicas de cliente (IMPORT/FINAL). Ja aplicou? Pule esta parte.")
        result += shared
        result.append("")
        result.append(f"# ==== PARTE 2: SESSAO {nome} (AS{spec.peer_asn}) ====")
    else:
        result.append(f"# ==== SESSAO {nome} (AS{spec.peer_asn}) ====")
    result += out
    return "\n".join(result) + "\n"


def _no_announce_export(profile: Profile, nome: str, number: int, version: int) -> list[str]:
    """Term NAO-<OPERADORA> no EXPORT dela: recusa a rota marcada, antes do term dos blocos."""
    mark = profile.no_announce(nome, number)
    if not mark:
        return []
    export = profile.upstream_export(nome, version)
    ps = f"policy-statement {export} term NAO-{nome}"
    return [
        f"set policy-options {ps} from community {mark[0]}",
        f"set policy-options {ps} then reject",
        f"insert policy-options {ps} before term {profile.own_term}",
    ]


def checklist(plan: bgpgen.Plan, profile: Profile) -> list[str]:
    spec = plan.spec
    customer = spec.session_type == "customer"
    comm_name, comm_id, comm_exists = community_for(profile, plan)
    base = profile.customer_base if customer else profile.upstream_base
    items = [f'Nenhum objeto com {plan.nome} ja existe (confira com: show configuration | display set | match "{plan.nome}")']
    if not comm_exists:
        key = "customers" if customer else "upstreams"
        value = f'{{"community": "{comm_name}", "id": {comm_id}}}' if customer else str(comm_id)
        items.append(f'Depois de aplicar, registre no perfil: "{key}": {{"{plan.nome}": {value}}} '
                     f"({profile.large(base, comm_id)} fica reservado)")
    missing = [str(v) for v in (4, 6) if plan.accept[v] and plan.nome not in profile.upstream_import_customers[v]]
    if customer and missing:
        items.append(f'Depois de aplicar, acrescente "{plan.nome}" em upstream_import_customers (IPv{"/IPv".join(missing)}) no perfil')
    if customer:
        items.append(
            "Cliente com cliente novo (ASN fora do AS-SET) tera as rotas recusadas pelo filtro de AS-PATH: "
            "peca para atualizar o AS-SET e gere de novo"
        )
    if customer:
        items += [i for i in bgpgen.blackhole_checklist(plan) if "Huawei" not in i and "RouterOS" not in i]
    if spec.rpki and customer:
        items.append("Sessao RPKI (RTR) configurada e sincronizada no roteador; sem ela nenhuma rota e marcada como invalida")
    if not customer:
        items.append(
            f"{profile.v(profile.upstream_import, 4)} nao recusa RPKI invalido hoje: considere um term "
            "'from validation-database invalid then reject' antes de entrar em producao"
        )
    if customer and plan.exports_default and profile.customer_default_export:
        items.append(f"{profile.v(profile.customer_default_export, 4)} existe e anuncia a default que voce quer para o cliente")
    if profile.no_announce_base is not None:
        if customer:
            items.append(f"Terms NAO-<OPERADORA> do BGPVx-TAG-{plan.nome} saem desativados; antes de ativar um, "
                         "confira que o cliente continua anunciado para outra operadora")
        elif not comm_exists:
            items.append(f"Clientes ja existentes nao tem o term NAO-{plan.nome} no BGPVx-TAG-<CLIENTE>: "
                         "crie a mao se precisar tirar algum deles desta operadora")
    items.append("Os comandos 'insert' movem terms dentro da politica: confira a ordem com show | compare antes do commit")
    items.append("Mesmos limites e MD5 combinados com o outro lado")
    items.append("Aplicar fora do horario de pico, com commit confirmed, e acompanhar a sessao e as rotas recebidas")
    return items


def validate(spec: bgpgen.SessionSpec) -> None:
    if spec.vendor != "junos":
        raise bgpgen.SpecError("O perfil do roteador so vale para Juniper Junos")
    if spec.session_type not in SUPPORTED:
        raise bgpgen.SpecError("Com perfil, por enquanto so cliente de transito e upstream")
