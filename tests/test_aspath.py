"""Filtro de AS-PATH do cliente: cone, first-AS e grandes operadoras."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from asn_toolkit import bgpgen, perfil  # noqa: E402

EXAMPLE_PROFILE = os.path.join(os.path.dirname(__file__), "..", "examples", "perfil-exemplo.json")


def spec(vendor="junos", session_type="customer", cone=(64500, 64501), **extra):
    base = dict(
        vendor=vendor, session_type=session_type, local_asn=64496, peer_asn=64500, peer_name="Cliente",
        neighbor_v4="192.0.2.1", prefixes_v4=["198.18.0.0/24"], own_prefixes_v4=["198.51.100.0/24"],
        short_name="CLI", cone_asns=list(cone),
    )
    if session_type in {"upstream", "ixrs"}:
        base["prefixes_v4"] = []
    base.update(extra)
    return bgpgen.SessionSpec(**base)


class ConeTest(unittest.TestCase):
    def test_cone_starts_with_peer_and_is_sorted(self):
        plan = bgpgen.build_plan(spec(cone=[64510, 64501, 64500]))
        self.assertEqual(plan.cone, [64500, 64501, 64510])
        self.assertTrue(plan.rejects_transit)

    def test_peer_always_in_cone(self):
        plan = bgpgen.build_plan(spec(cone=[]))
        self.assertEqual(plan.cone, [64500])

    def test_large_cone_keeps_only_first_as(self):
        plan = bgpgen.build_plan(spec(cone=range(64500, 64500 + bgpgen.MAX_CONE_ASNS + 1)))
        self.assertIsNone(plan.cone)
        self.assertTrue(any("Cone com" in w for w in plan.warnings))
        self.assertEqual(bgpgen.junos_cone_regex(plan), '"64500 .*"')
        self.assertEqual(bgpgen.text_cone_regex(plan), "^64500_")

    def test_transit_in_cone_disables_transit_filter(self):
        plan = bgpgen.build_plan(spec(cone=[64500, 3356]))
        self.assertFalse(plan.rejects_transit)
        self.assertTrue(any("AS3356" in w for w in plan.warnings))

    def test_regexes(self):
        plan = bgpgen.build_plan(spec())
        self.assertEqual(bgpgen.junos_cone_regex(plan), '"64500 (64500|64501)*"')
        self.assertEqual(bgpgen.text_cone_regex(plan), "^64500(_(64500|64501))*$")
        single = bgpgen.build_plan(spec(cone=[]))
        self.assertEqual(bgpgen.junos_cone_regex(single), '"64500+"')
        self.assertEqual(bgpgen.text_cone_regex(single), "^64500(_64500)*$")

    def test_only_customer_sessions(self):
        for kind in ("peer", "upstream", "ixrs"):
            config = bgpgen.generate(spec(session_type=kind))["config"]
            self.assertNotIn("BGP-ASPATH", config, kind)
            self.assertNotIn("TRANSITO", config, kind)
            self.assertNotIn("enforce-first-as", config, kind)


class RenderTest(unittest.TestCase):
    def test_junos(self):
        config = bgpgen.generate(spec())["config"]
        self.assertIn('as-path BGP-ASPATH-CLI "64500 (64500|64501)*"', config)
        self.assertIn("term PREFIXOS from as-path BGP-ASPATH-CLI", config)
        self.assertIn("term TRANSITO-ASNS from as-path BGP-TRANSITO-ASNS", config)
        self.assertIn("group BGP-CLI-v4 enforce-first-as", config)
        # recusa de operadora vem antes do term que aceita
        self.assertLess(config.index("term TRANSITO-ASNS then reject"), config.index("term PREFIXOS from"))

    def test_huawei(self):
        config = bgpgen.generate(spec(vendor="huawei"))["config"]
        self.assertIn("ip as-path-filter BGP-ASPATH-CLI index 10 permit ^64500(_(64500|64501))*$", config)
        self.assertIn(" if-match as-path-filter BGP-ASPATH-CLI", config)
        self.assertIn(" if-match as-path-filter BGP-TRANSITO-ASNS", config)

    def test_iosxr(self):
        config = bgpgen.generate(spec(vendor="iosxr"))["config"]
        self.assertIn("ios-regex '^64500(_(64500|64501))*$'", config)
        self.assertIn("and as-path in BGP-ASPATH-CLI then", config)
        self.assertIn("if as-path in BGP-TRANSITO-ASNS then", config)

    def test_routeros(self):
        config = bgpgen.generate(spec(vendor="routeros"))["config"]
        self.assertIn("num-list add list=BGP-ASPATH-CLI range=64501", config)
        self.assertIn(r"bgp-as-path ^64500 && bgp-as-path ^[[:BGP-ASPATH-CLI:]]+\$", config)
        self.assertIn("num-list add list=BGP-TRANSITO-ASNS range=174", config)

    def test_routeros_large_cone_checks_first_as_only(self):
        config = bgpgen.generate(spec(vendor="routeros", cone=range(64500, 64530)))["config"]
        self.assertIn("bgp-as-path ^64500)", config)
        self.assertNotIn("BGP-ASPATH-CLI", config)


class ProfileTest(unittest.TestCase):
    def test_profile_customer(self):
        profile = perfil.Profile.load(EXAMPLE_PROFILE)
        config = bgpgen.generate(spec(local_asn=profile.local_asn, profile=profile, community_id=456))["config"]
        self.assertIn('as-path BGP-ASPATH-CLI "64500 (64500|64501)*"', config)
        self.assertIn("term PREFIXOS from as-path BGP-ASPATH-CLI", config)
        self.assertIn("term TRANSITO-ASNS then reject", config)
        self.assertIn("group BGP-CLI-v4 enforce-first-as", config)

    def test_profile_upstream_untouched(self):
        profile = perfil.Profile.load(EXAMPLE_PROFILE)
        config = bgpgen.generate(spec(session_type="upstream", local_asn=profile.local_asn, profile=profile))["config"]
        self.assertNotIn("enforce-first-as", config)
        self.assertNotIn("BGP-ASPATH", config)

class BlackholeTest(unittest.TestCase):
    """RFC 7999: 65535:666 dentro dos blocos do cliente, antes das recusas, no-export."""

    def test_junos_first_import_and_discard(self):
        config = bgpgen.generate(spec(neighbor_v6="2001:db8::1", prefixes_v6=["2001:db8:100::/48"]))["config"]
        self.assertIn("route-filter-list BGPV4-BLACKHOLE-CLI 198.18.0.0/24 orlonger", config)
        self.assertIn("term BLACKHOLE from community BGP-BLACKHOLE", config)
        self.assertIn("term BLACKHOLE then next-hop discard", config)
        self.assertIn("members [ 65535:666 no-export large:64496:1:666 ]", config)
        group = [l for l in config.splitlines() if l.startswith("set protocols bgp group BGP-CLI-v4 import")]
        self.assertEqual(group[0], "set protocols bgp group BGP-CLI-v4 import BGPV4-BLACKHOLE-CLI")
        self.assertIn("BGPV6-BLACKHOLE-CLI", config)

    def test_full_export_drops_blackholes(self):
        for vendor in bgpgen.VENDORS:
            config = bgpgen.generate(spec(vendor=vendor, export_mode="full"))["config"]
            self.assertIn("65535:666", config, vendor)
        junos = bgpgen.generate(spec(export_mode="full"))["config"]
        self.assertLess(junos.index("EXPORT-CLI-V4 term BLACKHOLE then reject"), junos.index("EXPORT-CLI-V4 term TUDO"))

    def test_huawei_node_before_rejects(self):
        config = bgpgen.generate(spec(vendor="huawei"))["config"]
        self.assertIn("route-policy IMPORT-CLI-V4 permit node 5", config)
        self.assertIn("greater-equal 24 less-equal 32", config)
        self.assertIn("apply ip-address next-hop 192.0.2.1", config)
        self.assertIn("ip route-static 192.0.2.1 255.255.255.255 NULL0", config)

    def test_iosxr_and_routeros(self):
        xr = bgpgen.generate(spec(vendor="iosxr"))["config"]
        self.assertIn("set next-hop discard", xr)
        self.assertLess(xr.index("set next-hop discard"), xr.index("if destination in BGPV4-BOGONS"))
        ros = bgpgen.generate(spec(vendor="routeros"))["config"]
        self.assertIn("bgp-communities includes 65535:666 && dst in 198.18.0.0/24", ros)
        self.assertIn("set blackhole yes", ros)

    def test_disabled(self):
        config = bgpgen.generate(spec(blackhole=False))["config"]
        self.assertNotIn("BGPV4-BLACKHOLE-CLI", config)
        self.assertNotIn("next-hop discard", config)

    def test_only_customer(self):
        for kind in ("peer", "upstream", "ixrs"):
            config = bgpgen.generate(spec(session_type=kind))["config"]
            self.assertNotIn("next-hop discard", config, kind)

    def test_profile(self):
        profile = perfil.Profile.load(EXAMPLE_PROFILE)
        result = bgpgen.generate(spec(local_asn=profile.local_asn, profile=profile, community_id=456))
        config = result["config"]
        self.assertIn("term BLACKHOLE from prefix-list-filter PL-V4-CLI orlonger", config)
        group = [l for l in config.splitlines() if l.startswith("set protocols bgp group BGP-CLI-v4 import")]
        self.assertEqual(group[0], "set protocols bgp group BGP-CLI-v4 import BGPV4-BLACKHOLE-CLI")
        self.assertTrue(any("Blackhole" in item for item in result["checklist"]))


if __name__ == "__main__":
    unittest.main()
