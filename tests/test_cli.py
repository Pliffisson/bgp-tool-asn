import contextlib
import io
import json
import os
import tempfile
import unittest

import asn_toolkit as toolkit
from fakes import default_sources, patch_sources


def run_cli(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = toolkit.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class ParserTest(unittest.TestCase):
    def setUp(self):
        self.parser = toolkit.build_parser()

    def test_global_options_before_subcommand_are_kept(self):
        args = self.parser.parse_args(["--json", "--timeout", "3", "--cache-ttl", "60", "doctor"])
        self.assertTrue(args.json)
        self.assertEqual(args.timeout, 3.0)
        self.assertEqual(args.cache_ttl, 60)

    def test_global_options_after_subcommand(self):
        args = self.parser.parse_args(["doctor", "--json", "--timeout", "4", "--no-color"])
        self.assertTrue(args.json)
        self.assertEqual(args.timeout, 4.0)
        self.assertFalse(args.color)

    def test_defaults(self):
        args = self.parser.parse_args(["doctor"])
        self.assertFalse(args.json)
        self.assertEqual(args.timeout, 12.0)
        self.assertEqual(args.cache_ttl, 0)
        self.assertEqual(args.cache_dir, ".asn-toolkit-cache")


class CheckMeusBlocosTest(unittest.TestCase):
    def setUp(self):
        self.sources = patch_sources(self, default_sources())
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.config = os.path.join(self.tmp, "meus-blocos.json")
        self.snapshot = os.path.join(self.tmp, "snap.json")
        with open(self.config, "w", encoding="utf-8") as file:
            json.dump(
                {
                    "asn": "AS64500",
                    "ixbr": "sp",
                    "expected_upstreams": ["AS64510", "AS64512"],
                    "prefixes": [{"name": "Principal", "prefix": "203.0.113.0/24"}],
                },
                file,
            )

    def check(self, *extra: str) -> tuple[int, str, str]:
        return run_cli("check-meus-blocos", "--config", self.config, "--snapshot", self.snapshot, *extra)

    def test_json_result(self):
        code, out, _ = self.check("--json")
        self.assertEqual(code, 0)
        result = json.loads(out)["results"][0]
        self.assertEqual(result["upstream_visibility"], {"AS64510": 4, "AS64511": 1})
        self.assertEqual(result["rpki"]["status"], "valid")
        self.assertEqual(result["irr"]["origins"], ["AS64500", "AS64999"])
        self.assertEqual(
            result["alerts"], ["upstream_inesperado:AS64511", "upstream_esperado_ausente:AS64512"]
        )
        self.assertEqual(result["severity"], "warning")
        self.assertEqual(result["paths"][0]["visibility"], 3)

    def test_fail_on_alert_exit_code(self):
        code, _, _ = self.check("--json", "--fail-on-alert")
        self.assertEqual(code, 2)

    def test_snapshot_is_saved(self):
        self.check("--json")
        with open(self.snapshot, encoding="utf-8") as file:
            snapshot = json.load(file)
        self.assertEqual(snapshot["results"][0]["upstreams"], ["AS64510", "AS64511"])

    def test_only_changes_reports_diff_without_diff_last(self):
        previous = {
            "results": [
                {
                    "prefix": "203.0.113.0/24",
                    "expected_origin": "AS64500",
                    "origins": ["AS64500"],
                    "rpki_status": "invalid",
                    "irr_status": "found",
                    "irr_origins": ["AS64500", "AS64999"],
                    "severity": "warning",
                    "alerts": ["upstream_inesperado:AS64511", "upstream_esperado_ausente:AS64512"],
                    "upstreams": ["AS64510", "AS64999"],
                }
            ]
        }
        with open(self.snapshot, "w", encoding="utf-8") as file:
            json.dump(previous, file)
        code, out, _ = self.check("--only-changes")
        self.assertEqual(code, 0)
        self.assertIn("rpki_status mudou de invalid para valid", out)
        self.assertIn("novos upstreams AS64511", out)
        self.assertIn("upstreams ausentes AS64999", out)
        self.assertNotIn("Sem mudancas", out)

    def test_only_changes_without_previous_snapshot(self):
        _, out, _ = self.check("--only-changes")
        self.assertIn("sem snapshot anterior", out)

    def test_reports_are_written_and_escaped(self):
        md = os.path.join(self.tmp, "out", "relatorio.md")
        html_path = os.path.join(self.tmp, "relatorio.html")
        self.check("--report", md, "--html-report", html_path, "--no-color")
        with open(md, encoding="utf-8") as file:
            self.assertIn("| 203.0.113.0/24 | AS64500 |", file.read())
        with open(html_path, encoding="utf-8") as file:
            content = file.read()
        self.assertIn('<tr class="warning">', content)
        self.assertIn("AS64510 (4)", content)

    def test_source_error_with_keep_going(self):
        broken = default_sources()
        broken.json_routes["/prefix-overview/"] = toolkit.ToolError("HTTP 500 ao consultar x")
        patch_sources(self, broken)
        code, out, _ = self.check("--json", "--keep-going", "--fail-on-alert")
        self.assertEqual(code, 2)
        self.assertIn("HTTP 500", json.loads(out)["results"][0]["error"])

    def test_missing_config_is_a_clean_error(self):
        code, _, err = run_cli("check-meus-blocos", "--config", os.path.join(self.tmp, "nao-existe.json"))
        self.assertEqual(code, 1)
        self.assertIn("nao encontrado", err)


class PrefixCommandTest(unittest.TestCase):
    def test_json_output(self):
        patch_sources(self, default_sources())
        code, out, _ = run_cli("prefix", "203.0.113.0/24", "--origin", "64500", "--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["expected_origin"], "AS64500")
        self.assertEqual(data["alerts"], [])
        self.assertEqual(data["upstream_visibility"], {"AS64510": 4, "AS64511": 1})

    def test_origin_mismatch_alerts(self):
        patch_sources(self, default_sources())
        _, out, _ = run_cli("--json", "prefix", "203.0.113.0/24", "--origin", "AS64666")
        alerts = json.loads(out)["alerts"]
        self.assertIn("origin_ripe_stat_diferente:AS64500", alerts)
        self.assertIn("as_path_com_origin_diferente", alerts)
        self.assertIn("irr_origin_diferente:AS64500,AS64999", alerts)


class PrometheusTest(unittest.TestCase):
    def test_metrics_from_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "snap.json")
            with open(path, "w", encoding="utf-8") as file:
                json.dump(
                    {
                        "results": [
                            {
                                "prefix": "203.0.113.0/24",
                                "expected_origin": 'AS64500"x',
                                "origins": ["AS64500"],
                                "severity": "critical",
                                "alerts": ["rpki_invalid"],
                                "upstreams": ["AS64510"],
                                "rpki_status": "invalid",
                            },
                            {"entry": {"prefix": "198.51.100.0/24"}, "error": "falhou"},
                        ]
                    },
                    file,
                )
            code, out, _ = run_cli("prometheus", "--snapshot", path)
        self.assertEqual(code, 0)
        labels = 'prefix="203.0.113.0/24",origin="AS64500\\"x"'
        self.assertIn(f"bgp_prefix_origin_ok{{{labels}}} 0", out)
        self.assertIn(f"bgp_prefix_severity{{{labels}}} 3", out)
        self.assertIn(f'bgp_prefix_rpki_status{{{labels},status="invalid"}} 1', out)
        self.assertNotIn("198.51.100.0/24", out)

    def test_missing_snapshot(self):
        code, _, err = run_cli("prometheus", "--snapshot", "/nao/existe.json")
        self.assertEqual(code, 1)
        self.assertIn("Snapshot nao encontrado", err)


if __name__ == "__main__":
    unittest.main()
