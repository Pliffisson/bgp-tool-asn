import unittest

import asn_toolkit as toolkit


class NormalizeAsnTest(unittest.TestCase):
    def test_accepts_common_spellings(self):
        for value in ("AS64500", "as64500", " 64500 ", 64500, "AS064500"):
            with self.subTest(value=value):
                self.assertEqual(toolkit.normalize_asn(value), "AS64500")

    def test_rejects_garbage(self):
        for value in ("", "AS", "ASX1", "64500a", "AS-SET-FOO"):
            with self.subTest(value=value):
                with self.assertRaises(toolkit.ToolError):
                    toolkit.normalize_asn(value)

    def test_parse_as_path(self):
        self.assertEqual(toolkit.parse_as_path("3333 AS64510 {64500}"), ["AS3333", "AS64510", "AS64500"])


class PrefixEntriesTest(unittest.TestCase):
    def test_entries_inherit_top_level_defaults(self):
        config = {
            "asn": "AS64500",
            "ixbr": "sp",
            "community": "65000",
            "expected_upstreams": ["64510"],
            "prefixes": ["203.0.113.0/24", {"prefix": "198.51.100.0/24", "origin": "AS64501", "ixbr": "rj"}],
        }
        first, second = toolkit.normalize_prefix_entries(config)
        self.assertEqual(first["origin"], "AS64500")
        self.assertEqual(first["expected_upstreams"], ["AS64510"])
        self.assertEqual(second["origin"], "AS64501")
        self.assertEqual(second["ixbr"], "rj")
        self.assertEqual(second["community"], "65000")
        self.assertEqual(second["expected_upstreams"], ["AS64510"])

    def test_invalid_configs(self):
        cases = [
            {},
            {"prefixes": []},
            {"prefixes": [42]},
            {"prefixes": [{"name": "sem prefixo"}]},
            {"prefixes": ["203.0.113.0/24"], "expected_upstreams": "AS64510"},
        ]
        for config in cases:
            with self.subTest(config=config):
                with self.assertRaises(toolkit.ToolError):
                    toolkit.normalize_prefix_entries(config)


class AlertsTest(unittest.TestCase):
    def test_worst_severity(self):
        self.assertEqual(toolkit.worst_severity([]), "ok")
        self.assertEqual(toolkit.worst_severity(["irr_route_object_ausente"]), "warning")
        self.assertEqual(toolkit.worst_severity(["upstream_inesperado:AS1", "rpki_invalid"]), "critical")
        self.assertEqual(toolkit.worst_severity(["algo_novo"]), "info")

    def test_expected_upstream_alerts(self):
        analysis = {"alerts": [], "upstream_visibility": {"AS64510": 4, "AS64511": 1}}
        toolkit.apply_expected_upstream_alerts(analysis, ["AS64510", "AS64512"])
        self.assertEqual(
            analysis["alerts"], ["upstream_inesperado:AS64511", "upstream_esperado_ausente:AS64512"]
        )

    def test_format_alerts_is_human_readable(self):
        text = toolkit.format_alerts(["rpki_invalid", "irr_origin_diferente:AS1,AS2"])
        self.assertEqual(text, "RPKI invalid; origem IRR diferente (AS1, AS2)")


if __name__ == "__main__":
    unittest.main()
