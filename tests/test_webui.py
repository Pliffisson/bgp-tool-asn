import contextlib
import io
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import asn_toolkit as toolkit
from fakes import default_sources, patch_sources


class OverviewTest(unittest.TestCase):
    """Painel: le o snapshot salvo pelo check-meus-blocos, sem consultar a rede."""

    def setUp(self):
        patch_sources(self, default_sources())
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.snapshot = os.path.join(self.tmp, "snap.json")
        config = os.path.join(self.tmp, "meus-blocos.json")
        with open(config, "w", encoding="utf-8") as file:
            json.dump({"asn": "AS64500", "expected_upstreams": ["AS64510", "AS64512"],
                       "prefixes": [{"name": "Principal", "prefix": "203.0.113.0/24"}]}, file)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            toolkit.main(["check-meus-blocos", "--config", config, "--snapshot", self.snapshot, "--json"])

    def test_overview_from_real_snapshot(self):
        data = toolkit.api_overview(self.snapshot)
        self.assertTrue(data["available"])
        self.assertEqual((data["ipv4"], data["ipv6"]), (1, 0))
        self.assertEqual(data["upstreams"], ["AS64510", "AS64511"])
        row = data["results"][0]
        self.assertEqual(row["prefix"], "203.0.113.0/24")
        self.assertEqual(row["name"], "Principal")
        self.assertEqual(row["rpki"], "valid")
        self.assertEqual(row["severity"], "warning")
        self.assertTrue(row["upstream_alert"])
        self.assertEqual(row["upstreams"], [["AS64510", 4], ["AS64511", 1]])  # maior visibilidade primeiro
        self.assertIn("upstream inesperado (AS64511)", row["alerts"])

    def test_missing_snapshot(self):
        data = toolkit.api_overview(os.path.join(self.tmp, "nao-existe.json"))
        self.assertFalse(data["available"])

    def test_error_entries_and_bad_counts(self):
        with open(self.snapshot, "w", encoding="utf-8") as file:
            json.dump({"results": [
                {"entry": {"prefix": "2001:db8::/32"}, "error": "HTTP 500"},
                {"prefix": "198.51.100.0/24", "upstream_visibility": {"AS64510": "x"}},
            ]}, file)
        data = toolkit.api_overview(self.snapshot)
        self.assertEqual(data["results"][0]["severity"], "error")
        self.assertEqual(data["results"][1]["upstreams"], [])
        self.assertEqual((data["ipv4"], data["ipv6"]), (1, 1))


class WebRoutesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.snapshot = os.path.join(tmp.name, "snap.json")
        handler = type("Handler", (toolkit.WebHandler,), {"snapshot_path": self.snapshot,
                                                          "log_message": lambda *a: None})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=5) as res:
            return res.status, res.headers, res.read().decode()

    def test_page_has_both_views(self):
        _, _, body = self.get("/")
        self.assertIn('id="view-overview"', body)
        self.assertIn('id="view-generator"', body)
        self.assertIn('id="lookup-form"', body)

    def test_report_needs_snapshot(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.get("/api/report.md")
        self.assertEqual(ctx.exception.code, 404)

    def test_overview_and_report(self):
        with open(self.snapshot, "w", encoding="utf-8") as file:
            json.dump({"config": "x.json", "generated_at": "2026-12-16T10:00:00+00:00", "results": [
                {"prefix": "203.0.113.0/24", "expected_origin": "AS64500", "origins": ["AS64500"],
                 "rpki_status": "valid", "irr_status": "found", "severity": "ok", "alerts": [],
                 "upstream_visibility": {"AS64510": 2}}]}, file)
        _, _, body = self.get("/api/overview")
        self.assertEqual(json.loads(body)["results"][0]["rpki"], "valid")
        _, headers, report = self.get("/api/report.md")
        self.assertIn("attachment", headers["Content-Disposition"])
        self.assertIn("| 203.0.113.0/24 | AS64500 |", report)

    def test_doctor_route(self):
        patch_sources(self, default_sources())
        req = urllib.request.Request(self.base + "/api/doctor", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as res:
            data = json.loads(res.read())
        self.assertEqual([c["name"] for c in data["checks"]][0], "RIPEstat")
        self.assertIn("ok", data["checks"][0])


if __name__ == "__main__":
    unittest.main()
