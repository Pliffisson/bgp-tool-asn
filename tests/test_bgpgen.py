"""Gerador de configuracao BGP e perfil do roteador. Somente ASNs/IPs de documentacao."""

import json
import os
import unittest

from asn_toolkit import bgpgen, perfil

EXAMPLE_PROFILE = os.path.join(os.path.dirname(__file__), "..", "examples", "perfil-exemplo.json")


def spec(vendor="junos", session_type="customer", **kw):
    base = dict(
        vendor=vendor, session_type=session_type, local_asn=64496, peer_asn=64511, short_name="NOVO",
        peer_name="Vizinho Teste", neighbor_v4="198.51.100.1", neighbor_v6="2001:db8::1",
        prefixes_v4=["192.0.2.0/24", "192.0.2.128/25"], prefixes_v6=["2001:db8:100::/40"],
        own_prefixes_v4=["203.0.113.0/24"], own_prefixes_v6=["2001:db8:f000::/36"],
    )
    base.update(kw)
    return bgpgen.SessionSpec(**base)


def commands(config):
    return [line for line in config.splitlines() if line and not line.startswith(("#", "!"))]


class GenericGeneratorTest(unittest.TestCase):
    def test_all_vendors_and_session_types_render(self):
        for vendor in bgpgen.VENDORS:
            for session_type in bgpgen.SESSION_TYPES:
                with self.subTest(vendor=vendor, session_type=session_type):
                    result = bgpgen.generate(spec(vendor, session_type))
                    config = result["config"]
                    for version in (4, 6):
                        self.assertIn(f"EXPORT-NOVO-V{version}", config)
                        self.assertIn(f"BGP-NOVO-v{version}", config)
                    self.assertTrue(result["apply_steps"])
                    self.assertIn("REVISE ANTES DE APLICAR", config)

    def test_covered_prefix_is_deduplicated(self):
        entries = bgpgen.build_entries(["192.0.2.0/24", "192.0.2.128/25", "10.0.0.0/25"], 4)
        self.assertEqual([str(e) for e in entries], ["192.0.2.0/24"])
        self.assertEqual(entries[0].high, 24)

    def test_huawei_overwrites_large_communities(self):
        config = bgpgen.generate(spec("huawei"))["config"]
        lines = [l for l in config.splitlines() if "apply large-community" in l]
        self.assertTrue(lines)
        self.assertTrue(all(l.endswith(" overwrite") for l in lines))

    def test_junos_as_path_ranges_use_brackets(self):
        config = bgpgen.generate(spec("junos"))["config"]
        self.assertIn('".* (0|23456|[64496-131071]|[4200000000-4294967295]) .*"', config)

    def test_junos_upstream_reuses_existing_role_policies(self):
        config = bgpgen.generate(spec("junos", "upstream"))["config"]
        self.assertIn("group BGP-NOVO-v4 import BGPV4-UPSTREAM-IMPORT", config)
        self.assertNotIn("policy-statement BGPV4-UPSTREAM-IMPORT", config)
        created = bgpgen.generate(spec("junos", "upstream", role_policies="create"))["config"]
        self.assertIn("policy-statement BGPV4-UPSTREAM-FINAL then accept", created)

    def test_iosxr_checklist_mentions_origin_validation(self):
        result = bgpgen.generate(spec("iosxr"))
        self.assertTrue(any("origin-as validation" in item for item in result["checklist"]))

    def test_without_shared_objects(self):
        config = bgpgen.generate(spec("junos", include_shared=False))["config"]
        self.assertNotIn("PARTE 1", config)
        self.assertNotIn("route-filter-list BGPV4-BOGONS ", config)

    def test_name_prefix_and_validation(self):
        config = bgpgen.generate(spec("iosxr", "peer", short_name="", name_prefix="lab"))["config"]
        self.assertIn("route-policy LAB-IMPORT-AS64511-V4", config)
        for bad in ("1AB", "A B", "X;Y"):
            with self.assertRaises(bgpgen.SpecError):
                bgpgen.generate(spec(name_prefix=bad))
        for bad in ("CLA;RO", "A" * 25, "-X"):
            with self.assertRaises(bgpgen.SpecError):
                bgpgen.generate(spec(short_name=bad))

    def test_routeros_is_split_for_safe_mode(self):
        many = [f"10.{i // 256}.{i % 256}.0/24" for i in range(200)]
        result = bgpgen.generate(spec("routeros", prefixes_v4=many))
        sizes, current = [], 0
        for line in result["config"].splitlines():
            if line.startswith("# ==== BLOCO"):
                sizes.append(current)
                current = 0
            elif line.startswith("/"):
                current += 1
        sizes.append(current)
        self.assertLessEqual(max(sizes), bgpgen.ROS_SAFE_MODE_BLOCK)
        self.assertGreater(len(sizes), 2)

    def test_shutdown_generates_disabled_session(self):
        expected = {
            "junos": ["deactivate protocols bgp group BGP-NOVO-v4", "deactivate protocols bgp group BGP-NOVO-v6"],
            "huawei": [" peer 198.51.100.1 ignore", " peer 2001:db8::1 ignore"],
            "iosxr": ["  shutdown"],
            "routeros": ["disabled=yes"],
            "eos": ["   neighbor 198.51.100.1 shutdown", "   neighbor 2001:db8::1 shutdown"],
            "sros": ['/configure router "Base" bgp group "BGP-NOVO-v4" admin-state disable'],
        }
        for vendor, lines in expected.items():
            with self.subTest(vendor=vendor):
                up = bgpgen.generate(spec(vendor))
                down = bgpgen.generate(spec(vendor, shutdown=True))
                for line in lines:
                    self.assertIn(line, down["config"])
                    self.assertNotIn(line, up["config"])
                self.assertIn("DESATIVADA", down["apply_steps"][-1])
                self.assertTrue(any("DESATIVADA" in w for w in down["warnings"]))
        steps = bgpgen.generate(spec("junos", shutdown=True))["apply_steps"][-1]
        self.assertIn("activate protocols bgp group BGP-NOVO-v4", steps)

    def test_eos_uses_asn_regex_mode_and_origin_validation(self):
        result = bgpgen.generate(spec("eos"))
        config = result["config"]
        self.assertIn("ip as-path access-list BGP-BOGON-ASNS permit _[64496-131071]_ any", config)
        self.assertIn("   match origin-as validity invalid", config)
        self.assertIn("   set large-community 64496:1:2", config)
        self.assertIn("   neighbor 198.51.100.1 maximum-routes 10 warning-limit 90 percent", config)
        self.assertIn("      no neighbor 2001:db8::1 activate", config)
        self.assertTrue(any(step.startswith("commit timer 00:10:00") for step in result["apply_steps"]))
        self.assertTrue(any("regex-mode" in item for item in result["checklist"]))
        ixrs = bgpgen.generate(spec("eos", "ixrs"))["config"]
        self.assertIn("   no neighbor 198.51.100.1 enforce-first-as", ixrs)

    def test_sros_enforce_first_as_never_resets_the_session(self):
        result = bgpgen.generate(spec("sros"))
        config = result["config"]
        group = '/configure router "Base" bgp group "BGP-NOVO-v4"'
        self.assertIn(f"{group} enforce-first-as true", config)
        self.assertIn(f"{group} error-handling update-fault-tolerance true", config)
        self.assertIn(f"{group} origin-validation ipv4 true", config)
        self.assertIn('entry 80 from origin-validation-state invalid', config)
        self.assertIn("route 192.0.2.1/32 route-type unicast blackhole admin-state enable", config)
        self.assertIn("commit confirmed 10", " ".join(result["apply_steps"]))
        ixrs = bgpgen.generate(spec("sros", "ixrs"))["config"]
        self.assertNotIn("enforce-first-as", ixrs)
        default = bgpgen.generate(spec("sros", export_mode="default"))["config"]
        self.assertIn(f"{group} send-default ipv4 true", default)

    def test_rejects_invalid_input(self):
        with self.assertRaises(bgpgen.SpecError):
            bgpgen.generate(spec(peer_asn=64496))  # iBGP
        with self.assertRaises(bgpgen.SpecError):
            bgpgen.generate(spec(neighbor_v4=None, neighbor_v6=None))
        with self.assertRaises(bgpgen.SpecError):
            bgpgen.generate(spec(md5="senha com espaco"))
        with self.assertRaises(bgpgen.SpecError):
            bgpgen.generate(spec(prefixes_v4=[]))  # cliente sem prefixo IPv4 no IRR


class ProfileTest(unittest.TestCase):
    def setUp(self):
        self.profile = perfil.Profile.load(EXAMPLE_PROFILE)

    def gen(self, session_type="customer", **kw):
        kw.setdefault("profile", self.profile)
        return bgpgen.generate(spec("junos", session_type, **kw))

    def test_new_upstream_follows_profile(self):
        result = self.gen("upstream")
        config = result["config"]
        self.assertIn("set policy-options community CM-UP-NOVO members large:64496:1000:3", config)
        self.assertIn("community CM-INTERNAS members large:64496:1000:3", config)
        self.assertIn("policy-statement BGPV4-TAG-NOVO term TAG then community add CM-UP-NOVO", config)
        self.assertIn("group BGP-NOVO-v4 import BGPV4-UPSTREAM-IMPORT", config)
        self.assertIn("group BGP-NOVO-v4 import BGPV4-UPSTREAM-FINAL", config)
        self.assertNotIn("policy-statement BGPV4-UPSTREAM-IMPORT ", config)
        # export do upstream novo: desvio, blocos, clientes e o term final, nessa ordem
        export = [l for l in commands(config) if "policy-statement EXPORT-NOVO-V4" in l]
        order = [l.split(" term ")[1].split()[0] for l in export]
        self.assertEqual(list(dict.fromkeys(order)), ["NAO-NOVO", "MEUS", "CLIENTES", "BLOQUEIA-TUDO"])
        self.assertIn("set policy-options community CM-NAO-NOVO members large:64496:3000:3", config)
        self.assertIn("EXPORT-NOVO-V4 term NAO-NOVO from community CM-NAO-NOVO", config)
        self.assertIn("insert policy-options policy-statement EXPORT-NOVO-V6 term NAO-NOVO before term MEUS", config)
        self.assertTrue(any("NAO-NOVO no BGPVx-TAG-<CLIENTE>" in i for i in self.gen("upstream")["checklist"]))

    def test_existing_upstream_exports_get_terms_before_final(self):
        config = self.gen("upstream")["config"]
        for up in ("OPERADORA1", "OPERADORA2"):
            for version in (4, 6):
                self.assertIn(
                    f"insert policy-options policy-statement EXPORT-{up}-V{version} term CLIENTES before term BLOQUEIA-TUDO",
                    config,
                )

    def test_upstream_with_custom_export_name(self):
        # community CM-UP-OPERADORA2, mas o EXPORT na caixa se chama EXPORT-OP2-Vx
        with open(EXAMPLE_PROFILE, encoding="utf-8") as file:
            data = json.load(file)
        data["upstreams"]["OPERADORA2"] = {"id": 2, "export": "EXPORT-OP2-V{v}"}
        profile = perfil.Profile.from_dict(data)
        self.assertEqual(profile.upstreams["OPERADORA2"], 2)
        config = self.gen(profile=profile)["config"]
        for version in (4, 6):
            self.assertIn(f"insert policy-options policy-statement EXPORT-OP2-V{version} term CLIENTES "
                          "before term BLOQUEIA-TUDO", config)
            self.assertIn(f"insert policy-options policy-statement EXPORT-OPERADORA1-V{version} term CLIENTES", config)
        self.assertNotIn("EXPORT-OPERADORA2-", config)
        # nova sessao com essa operadora usa o mesmo export
        config = self.gen("upstream", profile=profile, short_name="OPERADORA2")["config"]
        self.assertIn("neighbor 198.51.100.1 export EXPORT-OP2-V4", config)
        self.assertNotIn("EXPORT-OPERADORA2-", config)

    def test_upstream_export_must_have_family(self):
        with open(EXAMPLE_PROFILE, encoding="utf-8") as file:
            data = json.load(file)
        data["upstreams"]["OPERADORA2"] = {"id": 2, "export": "EXPORT-OP2"}
        with self.assertRaises(bgpgen.SpecError):
            perfil.Profile.from_dict(data)

    def test_customers_community_is_generic_value(self):
        # No Junos varios members = E logico: CM-CLIENTES tem um valor so.
        config = self.gen()["config"]
        members = [l for l in commands(config) if l.startswith("set policy-options community CM-CLIENTES ")]
        self.assertEqual(members, ["set policy-options community CM-CLIENTES members large:64496:2000:0"])
        self.assertIn("BGPV4-CLIENTE-FINAL term ACEITA then community add CM-CLIENTES", config)

    def test_new_customer(self):
        config = self.gen()["config"]
        self.assertIn("set policy-options prefix-list PL-V4-NOVO 192.0.2.0/24", config)
        self.assertNotIn("192.0.2.128/25", config)
        self.assertIn("community CM-NOVO members large:64496:2000:64511", config)
        self.assertIn("insert policy-options policy-statement BGPV4-UPSTREAM-IMPORT term NOVO before term BOGONS", config)
        self.assertIn("BGPV4-TAG-NOVO term PREFIXOS from prefix-list-filter PL-V4-NOVO orlonger", config)
        self.assertIn("BGPV4-CLIENTE-IMPORT term RPKI-INVALIDO from validation-database invalid", config)
        self.assertIn("BGPV4-CLIENTE-FINAL term ACEITA from route-filter 0.0.0.0/0 prefix-length-range /8-/24", config)
        self.assertIn("BGPV6-CLIENTE-FINAL term ACEITA from route-filter ::/0 prefix-length-range /16-/48", config)

    def test_known_customer_reuses_community_and_import_term(self):
        config = self.gen(short_name="CLIENTEA", community_id=None)["config"]
        self.assertNotIn("community CM-CLIENTEA members", config)
        self.assertIn("then community add CM-CLIENTEA", config)
        self.assertNotIn("term CLIENTEA before", config)

    def test_import_term_per_family(self):
        with open(EXAMPLE_PROFILE, encoding="utf-8") as file:
            data = json.load(file)
        data["upstream_import_customers"] = {"4": ["NOVO"], "6": []}
        profile = perfil.Profile.from_dict(data)
        config = self.gen(profile=profile)["config"]
        self.assertNotIn("BGPV4-UPSTREAM-IMPORT term NOVO before", config)
        self.assertIn("BGPV6-UPSTREAM-IMPORT term NOVO before term BOGONS", config)

    def test_customer_number_is_vlan_when_profile_says_so(self):
        with open(EXAMPLE_PROFILE, encoding="utf-8") as file:
            data = json.load(file)
        data["communities"]["customer_id"] = "vlan"
        profile = perfil.Profile.from_dict(data)
        with self.assertRaises(bgpgen.SpecError):
            self.gen(profile=profile)  # sem VLAN
        with self.assertRaises(bgpgen.SpecError):
            self.gen(profile=profile, community_id=5000)
        config = self.gen(profile=profile, community_id=300)["config"]
        self.assertIn("community CM-NOVO members large:64496:2000:300", config)
        # cliente ja cadastrado reaproveita a community, sem pedir VLAN
        config = self.gen(profile=profile, short_name="CLIENTEA")["config"]
        self.assertIn("then community add CM-CLIENTEA", config)
        # upstream continua automatico
        self.assertIn("large:64496:1000:3", self.gen("upstream", profile=profile)["config"])

    def test_default_export_uses_existing_policy(self):
        config = self.gen(export_mode="default")["config"]
        self.assertIn("neighbor 198.51.100.1 export BGPV4-CLIENTE-DEFAULT-OUT", config)

    def test_shutdown_deactivates_group(self):
        config = self.gen(export_mode="default", shutdown=True)["config"]
        for version in (4, 6):
            self.assertIn(f"deactivate protocols bgp group BGP-NOVO-v{version}", config)
        self.assertIn("ativar depois", config)
        self.assertIn(": activate protocols bgp group BGP-NOVO-v4 ; activate protocols bgp group BGP-NOVO-v6", config)
        self.assertNotIn("deactivate protocols", self.gen()["config"])

    def test_community_collision_and_scope(self):
        with self.assertRaises(bgpgen.SpecError):
            self.gen("upstream", community_id=1)
        with self.assertRaises(bgpgen.SpecError):
            self.gen(community_id=10)
        with self.assertRaises(bgpgen.SpecError):
            bgpgen.generate(spec("huawei", profile=self.profile))
        with self.assertRaises(bgpgen.SpecError):
            self.gen("peer")
        with self.assertRaises(bgpgen.SpecError):
            self.gen(local_asn=64500)

    def test_no_announce_terms_in_upstream_exports(self):
        config = self.gen()["config"]
        for up, number in (("OPERADORA1", 1), ("OPERADORA2", 2)):
            self.assertIn(f"set policy-options community CM-NAO-{up} members large:64496:3000:{number}", config)
            for version in (4, 6):
                ps = f"policy-statement EXPORT-{up}-V{version} term NAO-{up}"
                self.assertIn(f"set policy-options {ps} from community CM-NAO-{up}", config)
                self.assertIn(f"set policy-options {ps} then reject", config)
                self.assertIn(f"insert policy-options {ps} before term MEUS", config)

    def test_no_announce_uses_custom_export_name(self):
        with open(EXAMPLE_PROFILE, encoding="utf-8") as file:
            data = json.load(file)
        data["upstreams"]["OPERADORA2"] = {"id": 2, "export": "EXPORT-OP2-V{v}"}
        config = self.gen(profile=perfil.Profile.from_dict(data))["config"]
        self.assertIn("insert policy-options policy-statement EXPORT-OP2-V4 term NAO-OPERADORA2 before term MEUS", config)
        self.assertNotIn("EXPORT-OPERADORA2-", config)

    def test_new_customer_gets_deactivated_no_announce_terms(self):
        result = self.gen()
        lines = commands(result["config"])
        for version in (4, 6):
            tag = [l for l in lines if f"policy-statement BGPV{version}-TAG-NOVO term " in l]
            order = list(dict.fromkeys(l.split(" term ")[1].split()[0] for l in tag))
            self.assertLess(order.index("NAO-OPERADORA2"), order.index("PREFIXOS"))
            for up in ("OPERADORA1", "OPERADORA2"):
                term = f"BGPV{version}-TAG-NOVO term NAO-{up}"
                self.assertIn(f"set policy-options policy-statement {term} from prefix-list-filter PL-V{version}-NOVO orlonger", lines)
                self.assertIn(f"set policy-options policy-statement {term} then community add CM-NAO-{up}", lines)
                self.assertIn(f"deactivate policy-options policy-statement {term}", lines)
                # so marca: quem aceita continua sendo o PREFIXOS
                self.assertFalse([l for l in tag if f"term NAO-{up} then accept" in l or f"term NAO-{up} then next" in l])
        self.assertIn("activate policy-options policy-statement BGPVx-TAG-NOVO term NAO-<OPERADORA>", result["config"])

    def test_no_announce_is_optional(self):
        with open(EXAMPLE_PROFILE, encoding="utf-8") as file:
            data = json.load(file)
        del data["communities"]["no_announce_base"]
        profile = perfil.Profile.from_dict(data)
        for session_type in ("customer", "upstream"):
            config = self.gen(session_type, profile=profile)["config"]
            self.assertNotIn("NAO-", config)
            self.assertNotIn("deactivate", config)

    def test_no_announce_base_must_differ(self):
        with open(EXAMPLE_PROFILE, encoding="utf-8") as file:
            data = json.load(file)
        for base in (1000, 2000):
            data["communities"]["no_announce_base"] = base
            with self.assertRaises(bgpgen.SpecError):
                perfil.Profile.from_dict(data)

    def test_local_asn_comes_from_profile(self):
        result = self.gen(local_asn="")
        self.assertIn("ASN local: AS64496", result["config"])

    def test_invalid_profile(self):
        with open(EXAMPLE_PROFILE, encoding="utf-8") as file:
            data = json.load(file)
        data["own_prefix_list"] = "PL-SEM-FAMILIA"
        with self.assertRaises(bgpgen.SpecError):
            perfil.Profile.from_dict(data)
        data["own_prefix_list"] = "PL-V{v}-X;Y"
        with self.assertRaises(bgpgen.SpecError):
            perfil.Profile.from_dict(data)


if __name__ == "__main__":
    unittest.main()
