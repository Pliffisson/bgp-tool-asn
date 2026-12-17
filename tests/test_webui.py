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
from unittest import mock

from fakes import FakeSources, default_sources, patch_sources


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

    def test_doctor_route_tests_one_source(self):
        patch_sources(self, default_sources())
        meta = json.loads(urllib.request.urlopen(self.base + "/api/meta", timeout=5).read())
        self.assertIn("IX.br", meta["doctor_sources"])
        req = urllib.request.Request(self.base + "/api/doctor", data=b'{"source": "IX.br"}', method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as res:
            data = json.loads(res.read())
        self.assertEqual([c["name"] for c in data["checks"]], ["IX.br"])
        bad = urllib.request.Request(self.base + "/api/doctor", data=b'{"source": "X"}', method="POST",
                                     headers={"Content-Type": "application/json"})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(bad, timeout=5)
        self.assertEqual(ctx.exception.code, 400)


def fake_irr(query, timeout):
    if "recursiveSetMembers" in query:
        sets = {"AS-EXEMPLO": ["AS64500", "AS64501"],
                "AS64500:AS-ANNOUNCEMENTS": ["AS64500", "AS64501", "AS64502", "AS64503"]}
        return {"recursiveSetMembers": [{"rpslPk": name, "members": members}
                                        for name, members in sets.items() if f'"{name}"' in query]}
    if "asSetPrefixes" in query:
        return {"v4": [{"prefixes": ["203.0.113.0/24", "192.0.2.0/24"]}], "v6": []}
    if "asnPrefixes" in query:
        return {"v4": [{"prefixes": ["203.0.113.0/24"]}], "v6": [{"prefixes": ["2001:db8::/32"]}]}
    if 'sources: ["RPKI"]' in query:  # ROAs para validar origem (p0 = 198.51.100.0/24, p1 = 203.0.113.0/24)
        return {"p0": [], "p1": [{"asn": 64500, "rpkiMaxLength": 24, "prefixLength": 24}]}
    if "RPSLRoute" in query:  # route objects com fonte e RPKI
        return {"rpslObjects": [
            {"source": "TC", "prefix": "203.0.113.0/24", "rpkiStatus": "valid"},
            {"source": "RADB", "prefix": "203.0.113.0/24", "rpkiStatus": "valid"},
            {"source": "RADB", "prefix": "192.0.2.0/24", "rpkiStatus": "not_found"},
            {"source": "REGISTROBR", "prefix": "2001:db8::/32", "rpkiStatus": "not_found"},
        ]}
    if "rpslPk: [" in query:  # AS-SET pelo nome
        return {"rpslObjects": [{"rpslPk": "AS-EXEMPLO", "source": "RADB"}]}
    if "rpslObjects" in query:  # AS-SETs que contem o ASN
        return {"rpslObjects": [{"rpslPk": "AS64500:AS-ANNOUNCEMENTS", "source": "TC"},
                                {"rpslPk": "AS-UPSTREAM-CUSTOMERS", "source": "RADB"}]}
    raise AssertionError(query)


class AsnInfoTest(unittest.TestCase):
    def setUp(self):
        self.sources = patch_sources(self, FakeSources(json_routes={
            "/api/netfac": {"data": [{"name": "Data center Exemplo", "city": "Manaus", "country": "BR"}]},
            "/asn-neighbours/": {"data": {"neighbours": [
                {"asn": 64510, "type": "left", "power": 10, "v4_peers": 300, "v6_peers": 0},
                {"asn": 64501, "type": "right", "power": 5, "v4_peers": 100, "v6_peers": 90},
                {"asn": 64511, "type": "uncertain", "power": 1, "v4_peers": 0, "v6_peers": 20}]}},
            "/routing-status/": {"data": {"first_seen": {"time": "2012-09-22T00:00:00"},
                                          "visibility": {"v4": {"ris_peers_seeing": 300, "total_ris_peers": 320}},
                                          "announced_space": {"v4": {"ips": 512}, "v6": {"48s": 0}}}},
            "/api/netixlan": {"data": [{"name": "IX.br (PTT.br) São Paulo", "ipaddr4": "192.0.2.10",
                                        "ipaddr6": "2001:db8::10", "speed": 10000, "is_rs_peer": True}]},
            "/api/net": {"data": [{"id": 7, "name": "Exemplo Telecom", "irr_as_set": "RADB::AS-EXEMPLO",
                                   "info_type": "NSP", "policy_general": "Open", "website": "https://example.net"}]},
            "/announced-prefixes/": {"data": {"prefixes": [{"prefix": "203.0.113.0/24"},
                                                           {"prefix": "198.51.100.0/24"}]}},
            "/autnum/": {"handle": "AS64500", "name": "EXEMPLO", "country": "BR",
                         "events": [{"eventAction": "registration", "eventDate": "2010-05-04T00:00:00Z"}],
                         "entities": [{"roles": ["registrant"],
                                       "vcardArray": ["vcard", [["fn", {}, "text", "Exemplo Telecom Ltda"]]]}]},
        }))
        patcher = mock.patch.object(toolkit, "irr_graphql", fake_irr)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_full_info(self):
        data = toolkit.api_asn_info({"asn": "as64500"}, 5, 500)
        self.assertEqual(data["asn"], "AS64500")
        self.assertEqual(data["name"], "Exemplo Telecom")
        # PeeringDB + o AS-SET do proprio ASN no IRR (o fake devolve o mesmo cone para os dois)
        self.assertEqual(data["as_sets"], ["AS-EXEMPLO", "AS64500:AS-ANNOUNCEMENTS"])
        self.assertEqual(data["as_set_rows"], [
            {"name": "AS-EXEMPLO", "sources": ["RADB"], "members_total": 2, "peeringdb": True},
            {"name": "AS64500:AS-ANNOUNCEMENTS", "sources": ["TC"], "members_total": 4, "peeringdb": False},
        ])
        self.assertEqual(data["members"], ["AS64500", "AS64501", "AS64502", "AS64503"])
        self.assertEqual(data["member_rows"][2], {"asn": "AS64502", "sets": ["AS64500:AS-ANNOUNCEMENTS"]})
        self.assertTrue(any("PeeringDB aponta AS-EXEMPLO, mas no IRR AS64500:AS-ANNOUNCEMENTS tem 4 ASNs" in w
                            for w in data["warnings"]))
        self.assertEqual((data["cone_v4"], data["cone_v6"]), (2, 0))
        self.assertEqual((data["own_v4"], data["own_v6"]), (1, 1))
        self.assertEqual(data["announced"], [{"prefix": "198.51.100.0/24", "in_irr": False},
                                             {"prefix": "203.0.113.0/24", "in_irr": True}])
        self.assertEqual(data["announced_without_irr"], 1)
        self.assertIn({"prefix": "2001:db8::/32", "announced": False, "sources": ["REGISTROBR"],
                       "rpki": "not_found", "weak": False}, data["route_objects"])
        self.assertIn({"prefix": "203.0.113.0/24", "announced": True, "sources": ["RADB", "TC"],
                       "rpki": "valid", "weak": False}, data["route_objects"])
        self.assertEqual(data["ixs"][0]["speed"], 10000)
        self.assertEqual(data["rdap"]["owner"], "Exemplo Telecom Ltda")
        self.assertEqual(data["rdap"]["registered"], "2010-05-04")
        self.assertEqual(data["peeringdb"]["info_type"], "NSP")

    def test_carrier_as_set_is_not_expanded(self):
        data = toolkit.api_asn_info({"asn": "AS64500"}, 5, 1)
        self.assertTrue(data["too_large"])
        self.assertEqual(data["cone"], [])
        self.assertEqual(data["own_v4"], 1)  # route objects do proprio ASN continuam aparecendo
        self.assertTrue(any("operadora" in w for w in data["warnings"]))

    def test_source_failure_becomes_warning(self):
        self.sources.json_routes["/autnum/"] = toolkit.ToolError("Timeout ao consultar rdap.org")
        data = toolkit.api_asn_info({"asn": "AS64500"}, 5, 500)
        self.assertEqual(data["rdap"], {})
        self.assertIn("RDAP indisponivel: Timeout ao consultar rdap.org", data["warnings"])

    def test_not_found_is_not_a_failure(self):
        del self.sources.json_routes["/autnum/"]
        del self.sources.json_routes["/api/net"]
        del self.sources.json_routes["/api/netixlan"]
        data = toolkit.api_asn_info({"asn": "AS64500"}, 5, 500)
        self.assertIn("RDAP: nada encontrado para AS64500", data["warnings"])
        self.assertIn("AS64500 nao tem cadastro no PeeringDB", data["warnings"])
        self.assertFalse(any("indisponivel" in w for w in data["warnings"]))

    def test_invalid_asn(self):
        with self.assertRaises(toolkit.ToolError):
            toolkit.api_asn_info({"asn": "AS-EXEMPLO"}, 5, 500)


class AsSetFieldTest(unittest.TestCase):
    """Campo AS-SET do gerador: ASN digitado e AS-SET do cliente fora do PeeringDB."""

    def setUp(self):
        patch_sources(self, FakeSources(json_routes={
            "/api/net": {"data": [{"id": 7, "name": "Cliente", "irr_as_set": ""}]}}))
        patcher = mock.patch.object(toolkit, "irr_graphql", fake_irr)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_own_asn_in_field_uses_route_objects(self):
        data = toolkit.collect_session_data("AS64500", 5, as_set="64500")
        self.assertEqual(data["source"], "route objects de AS64500")
        self.assertEqual(data["prefixes_v4"], ["203.0.113.0/24"])
        self.assertIn("Campo AS-SET com o proprio ASN: usando os route objects de AS64500", data["warnings"])

    def test_other_asn_in_field_explains(self):
        with self.assertRaises(toolkit.ToolError) as ctx:
            toolkit.collect_session_data("AS64500", 5, as_set="AS64501")
        self.assertIn("e um ASN, nao um AS-SET", str(ctx.exception))

    def test_customer_as_set_outside_peeringdb_is_suggested(self):
        data = toolkit.collect_session_data("AS64500", 5)
        self.assertEqual(data["as_sets"], [])  # sugere, nao usa sozinho
        hint = [w for w in data["warnings"] if "nao esta no PeeringDB" in w]
        self.assertEqual(len(hint), 1)
        self.assertIn("AS64500:AS-ANNOUNCEMENTS (TC)", hint[0])
        self.assertNotIn("AS-UPSTREAM-CUSTOMERS", hint[0])  # AS-SET de terceiro nao entra

    def test_suggestion_failure_is_ignored(self):
        def failing(query, timeout):
            if "rpslObjects" in query:
                raise toolkit.ToolError("Timeout")
            return fake_irr(query, timeout)
        with mock.patch.object(toolkit, "irr_graphql", failing):
            data = toolkit.collect_session_data("AS64500", 5)
        self.assertEqual(data["prefixes_v4"], ["203.0.113.0/24"])


class IrrSourcesTest(unittest.TestCase):
    """Fonte e RPKI dos route objects: so avisa, nunca tira prefixo da lista."""

    def setUp(self):
        patch_sources(self, FakeSources(json_routes={
            "/api/net": {"data": [{"id": 7, "name": "Cliente", "irr_as_set": "AS-EXEMPLO"}]}}))
        patcher = mock.patch.object(toolkit, "irr_graphql", fake_irr)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_weak_prefix_is_kept_and_warned(self):
        data = toolkit.collect_session_data("AS64500", 5)
        self.assertEqual(data["prefixes_v4"], ["192.0.2.0/24", "203.0.113.0/24"])  # nada removido
        self.assertEqual(data["weak_prefixes"], ["192.0.2.0/24"])
        self.assertEqual(data["prefix_sources"]["203.0.113.0/24"], ["RADB", "TC"])
        self.assertEqual(data["source_counts"], {"RADB": 2, "TC": 1})
        warn = [w for w in data["warnings"] if "sem ROA" in w]
        self.assertEqual(len(warn), 1)
        self.assertIn("so em RADB", warn[0])

    def test_authoritative_source_without_roa_is_not_weak(self):
        routes = toolkit.irr_source_report(["2001:db8::/32"], ["AS64500"], 5, [])
        self.assertEqual(routes["weak_prefixes"], [])

    def test_source_failure_is_a_warning(self):
        def broken(query, timeout):
            if "RPSLRoute" in query:
                raise toolkit.ToolError("Timeout ao consultar rr.ntt.net")
            return fake_irr(query, timeout)
        with mock.patch.object(toolkit, "irr_graphql", broken):
            data = toolkit.collect_session_data("AS64500", 5)
        self.assertEqual(data["prefixes_v4"], ["192.0.2.0/24", "203.0.113.0/24"])
        self.assertTrue(any("Fontes dos route objects indisponiveis" in w for w in data["warnings"]))


class AsPageTest(unittest.TestCase):
    """Pagina do AS: vizinhos, RPKI por prefixo, facilidades e a segunda etapa (visibilidade e nomes)."""

    def setUp(self):
        AsnInfoTest.setUp(self)

    def test_page_data(self):
        data = toolkit.api_asn_info({"asn": "AS64500"}, 5, 500)
        self.assertEqual([(n["asn"], n["type"]) for n in data["neighbours"]],
                         [("AS64510", "provider"), ("AS64501", "customer"), ("AS64511", "uncertain")])
        rows = {r["prefix"]: r for r in data["prefix_rows"]}
        self.assertEqual(rows["203.0.113.0/24"]["rpki"], "valid")
        self.assertEqual(rows["198.51.100.0/24"]["rpki"], "unknown")
        self.assertTrue(rows["203.0.113.0/24"]["bogon"])  # documentacao: bogon de verdade
        self.assertTrue(rows["203.0.113.0/24"]["route_object"])
        self.assertEqual(data["facilities"], [{"name": "Data center Exemplo", "city": "Manaus", "country": "BR"}])
        self.assertEqual(data["routing"]["first_seen"], "2012-09-22")
        self.assertEqual(data["routing"]["visibility_v4"], 93.8)
        self.assertEqual(data["routing"]["ips_v4"], 512)

    def test_detail(self):
        self.sources.json_routes["/visibility/"] = {"data": {"visibilities": [
            {"ipv4_full_table_peer_count": 10, "ipv4_full_table_peers_not_seeing": ["a"]},
            {"ipv4_full_table_peer_count": 10, "ipv4_full_table_peers_not_seeing": []}]}}
        self.sources.json_routes["/as-overview/"] = {"data": {"holder": "AS64510 - EXEMPLO"}}
        data = toolkit.api_asn_detail({"asn": "AS64500", "prefixes": ["203.0.113.0/24", "nao-e-prefixo"],
                                       "asns": ["AS64510", "x"]}, 5)
        self.assertEqual(data["visibility"], {"203.0.113.0/24": 95.0})
        self.assertEqual(data["names"], {"AS64510": "AS64510 - EXEMPLO"})
        self.assertEqual(data["failed"], {"visibility": 0, "names": 0})

    def test_detail_failure_is_counted(self):
        data = toolkit.api_asn_detail({"asn": "AS64500", "prefixes": ["203.0.113.0/24"], "asns": []}, 5)
        self.assertEqual(data["visibility"], {"203.0.113.0/24": None})
        self.assertEqual(data["failed"], {"visibility": 1, "names": 0})

    def test_detail_name_is_retried_and_failure_counted(self):
        calls = []

        def flaky(asn, timeout):
            calls.append(asn)
            if asn == "AS64510" and calls.count(asn) == 1:
                raise toolkit.ToolError("HTTP 429")  # falha uma vez, a segunda tentativa acerta
            if asn == "AS64511":
                raise toolkit.ToolError("Timeout")   # falha sempre
            return "AS64512 - SEM PROBLEMA" if asn == "AS64512" else "AS64510 - EXEMPLO"

        with mock.patch.object(toolkit, "get_as_holder", side_effect=flaky):
            data = toolkit.api_asn_detail({"asn": "AS64500", "prefixes": [],
                                           "asns": ["AS64510", "AS64511", "AS64512"]}, 5)
        self.assertEqual(data["names"], {"AS64510": "AS64510 - EXEMPLO", "AS64511": "",
                                         "AS64512": "AS64512 - SEM PROBLEMA"})
        self.assertEqual(data["failed"], {"visibility": 0, "names": 1})
        self.assertEqual(calls.count("AS64511"), 2)

    def test_rpki_validation_rules(self):
        roas = {"p0": [{"asn": 64500, "rpkiMaxLength": 22, "prefixLength": 22}],   # /24 alem do maxLength
                "p1": [{"asn": 64999, "rpkiMaxLength": 24, "prefixLength": 24}],   # outro ASN
                "p2": [{"asn": 64500, "rpkiMaxLength": 24, "prefixLength": 22}]}   # coberto e autorizado
        with mock.patch.object(toolkit, "irr_graphql", lambda q, t: roas):
            result = toolkit.rpki_validate_many(["192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24"], 64500, 5)
        self.assertEqual(result, {"192.0.2.0/24": "invalid", "198.51.100.0/24": "invalid", "203.0.113.0/24": "valid"})


if __name__ == "__main__":
    unittest.main()
