import unittest
from unittest import mock

import asn_toolkit as toolkit
from fakes import FakeSources, default_sources, fixture_text, patch_sources


class FakeSocket:
    """Socket that hands out its payload a few bytes at a time."""

    def __init__(self, payload: bytes, chunk_size: int) -> None:
        self.payload = payload
        self.chunk_size = chunk_size
        self.sent = b""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def sendall(self, data: bytes) -> None:
        self.sent += data

    def shutdown(self, how: int) -> None:
        pass

    def recv(self, size: int) -> bytes:
        chunk, self.payload = self.payload[: self.chunk_size], self.payload[self.chunk_size:]
        return chunk


class WhoisQueryTest(unittest.TestCase):
    def test_reads_until_server_closes_connection(self):
        payload = fixture_text("radb_route.txt").encode()
        fake = FakeSocket(payload, chunk_size=7)
        with mock.patch.object(toolkit.socket, "create_connection", return_value=fake) as connect:
            raw = toolkit.whois_query("whois.example", "-T route 203.0.113.0/24\n", 5)
        connect.assert_called_once_with(("whois.example", 43), timeout=5)
        self.assertEqual(raw.encode(), payload)
        self.assertEqual(fake.sent, b"-T route 203.0.113.0/24\n")

    def test_stops_at_size_cap(self):
        fake = FakeSocket(b"x" * 100, chunk_size=10)
        with mock.patch.object(toolkit, "WHOIS_MAX_BYTES", 30), \
                mock.patch.object(toolkit.socket, "create_connection", return_value=fake):
            self.assertEqual(len(toolkit.whois_query("whois.example", "q\n", 5)), 30)


class IrrLookupTest(unittest.TestCase):
    def test_parses_route_objects(self):
        sources = patch_sources(self, FakeSources(whois=fixture_text("radb_route.txt")))
        result = toolkit.irr_lookup_route("203.0.113.0/24", 5)
        self.assertEqual(result["status"], "found")
        self.assertEqual(result["type"], "route")
        self.assertEqual(result["origins"], ["AS64500", "AS64999"])
        self.assertEqual(len(result["objects"]), 2)
        self.assertEqual(result["objects"][0], {"route": "203.0.113.0/24", "origin": "AS64500", "descr": "Example network",
                                                "mnt-by": "MAINT-EXAMPLE", "source": "RADB"})
        self.assertEqual(len(sources.urls), 1)  # uma consulta HTTPS, sem whois
        self.assertIn('objectClass: ["route"], ipExact: "203.0.113.0/24"', sources.urls[0])

    def test_ipv6_uses_route6(self):
        sources = patch_sources(self, FakeSources(whois="% no entries found\n"))
        result = toolkit.irr_lookup_route("2001:db8::/32", 5)
        self.assertEqual(result["status"], "not_found")
        self.assertEqual(result["type"], "route6")
        self.assertIn('objectClass: ["route6"], ipExact: "2001:db8::/32"', sources.urls[0])
        self.assertIn("RPSLRoute6", sources.urls[0])

    def test_rpki_pseudo_source_is_not_a_route_object(self):
        roa = {"rpslObjects": [{"source": "RPKI", "prefix": "203.0.113.0/24", "asn": 64500, "descr": None, "mntBy": None}]}
        with mock.patch.object(toolkit, "irr_graphql", return_value=roa):
            self.assertEqual(toolkit.irr_lookup_route("203.0.113.0/24", 5)["status"], "not_found")

    def test_network_failure_is_unknown(self):
        with mock.patch.object(toolkit, "irr_graphql", side_effect=toolkit.ToolError("Timeout ao consultar rr.ntt.net")):
            result = toolkit.irr_lookup_route("203.0.113.0/24", 5)
        self.assertEqual(result["status"], "unknown")
        self.assertIn("rr.ntt.net", result["reason"])


class RdapLookupTest(unittest.TestCase):
    def setUp(self):
        self.sources = patch_sources(self, FakeSources(json_routes={"/": {"ok": True}}))

    def test_endpoint_selection(self):
        cases = {
            "AS15169": "https://rdap.org/autnum/15169",
            "as15169": "https://rdap.org/autnum/15169",
            "15169": "https://rdap.org/autnum/15169",
            "8.8.8.0/24": "https://rdap.org/ip/8.8.8.0/24",
            "2001:db8::1": "https://rdap.org/ip/2001%3Adb8%3A%3A1",
        }
        for resource, url in cases.items():
            with self.subTest(resource=resource):
                toolkit.rdap_lookup(resource, 5)
                self.assertEqual(self.sources.urls[-1], url)


class IxBrTest(unittest.TestCase):
    def test_reads_asn_from_first_column(self):
        patch_sources(self, default_sources())
        self.assertEqual(toolkit.ix_br_participants("sp", 5), ["AS64510", "AS64512", "AS4200000001"])

    def test_page_without_table_returns_empty(self):
        patch_sources(self, FakeSources(text_routes={"ix.br": "<html><p>AS64500</p></html>"}))
        self.assertEqual(toolkit.ix_br_participants("sp", 5), [])


class DoctorTest(unittest.TestCase):
    def run_doctor(self, sources):
        import contextlib, io, json
        patch_sources(self, sources)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = toolkit.main(["doctor", "--json"])
        return code, {item["name"]: item for item in json.loads(out.getvalue())["checks"]}

    def healthy_sources(self):
        sources = default_sources()
        sources.json_routes.update({"/api/net": {"data": [{"id": 1}]}, "/autnum/": {"handle": "AS15169"}})
        return sources

    def test_all_sources_ok(self):
        code, checks = self.run_doctor(self.healthy_sources())
        self.assertEqual(code, 0)
        self.assertEqual({item["status"] for item in checks.values()}, {"OK"})
        self.assertEqual(checks["IX.br"]["detail"], "3 itens")

    def test_unreachable_irr_is_reported_as_failure(self):
        sources = self.healthy_sources()
        sources.irr_graphql = mock.Mock(side_effect=toolkit.ToolError("Falha de rede ao consultar rr.ntt.net: unreachable"))
        code, checks = self.run_doctor(sources)
        self.assertEqual(code, 2)
        self.assertEqual(checks["IRR (NTT)"]["status"], "FALHA")
        self.assertIn("unreachable", checks["IRR (NTT)"]["detail"])

    def test_empty_ixbr_page_is_reported_as_failure(self):
        sources = self.healthy_sources()
        sources.text_routes = {"ix.br": "<html></html>"}
        code, checks = self.run_doctor(sources)
        self.assertEqual(code, 2)
        self.assertEqual(checks["IX.br"]["status"], "FALHA")


class DoctorDeadlineTest(unittest.TestCase):
    def test_slow_source_fails_at_deadline_while_others_finish(self):
        import threading, time
        release = threading.Event()
        self.addCleanup(release.set)

        def check(name, timeout, ixbr):
            if name == "IX.br":
                release.wait(5)  # fonte que segura a conexao
            return {"ok": True}

        with mock.patch.object(toolkit, "doctor_check", side_effect=check):
            started = time.monotonic()
            ok, rows = toolkit.run_doctor(5, "sp", deadline=0.3)
            elapsed = time.monotonic() - started
        by_name = {row[0]: row for row in rows}
        self.assertFalse(ok)
        self.assertEqual([row[0] for row in rows], toolkit.DOCTOR_SOURCES)
        self.assertEqual(by_name["IX.br"][1], "FALHA")
        self.assertIn("sem resposta em", by_name["IX.br"][3])
        self.assertEqual(by_name["RIPEstat"][1], "OK")
        self.assertLess(elapsed, 2)  # em paralelo e cortado no prazo, nao esperou os 5 s

    def test_single_source_and_unknown_source(self):
        with mock.patch.object(toolkit, "doctor_check", return_value={"ok": True}) as check:
            ok, rows = toolkit.run_doctor(5, "sp", ["PeeringDB"])
        self.assertTrue(ok)
        self.assertEqual([row[0] for row in rows], ["PeeringDB"])
        self.assertEqual(check.call_count, 1)
        with self.assertRaises(toolkit.ToolError):
            toolkit.run_doctor(5, "sp", ["Inexistente"])


class RpkiTest(unittest.TestCase):
    def test_without_origin_is_unknown_and_offline(self):
        sources = patch_sources(self, FakeSources())
        self.assertEqual(toolkit.get_rpki_validation("203.0.113.0/24", None, 5)["status"], "unknown")
        self.assertEqual(sources.urls, [])

    def test_error_becomes_unknown(self):
        patch_sources(self, FakeSources())
        result = toolkit.get_rpki_validation("203.0.113.0/24", "AS64500", 5)
        self.assertEqual(result["status"], "unknown")
        self.assertIn("404", result["reason"])


if __name__ == "__main__":
    unittest.main()
