"""Visao geral (painel do ASN): series do RIPEstat, cache e rota /api/dashboard."""
import datetime as dt
import json
import os
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

import asn_toolkit as toolkit

from test_webui import AsnInfoTest

TODAY = dt.date(2026, 12, 16)


class DailyStepsTest(unittest.TestCase):
    def test_expands_change_points(self):
        points = [("2026-01-01", 3), ("2026-01-03", 5)]
        self.assertEqual(toolkit.daily_steps(points, dt.date(2025, 12, 31), 5), [None, 3, 3, 5, 5])

    def test_value_before_window_carries_in(self):
        self.assertEqual(toolkit.daily_steps([("2000-08-03", 7)], dt.date(2026, 1, 1), 2), [7, 7])


class DashboardTest(unittest.TestCase):
    def setUp(self):
        AsnInfoTest.setUp(self)
        self.sources.json_routes["/bgp-update-activity/"] = {"data": {"updates": [
            {"starttime": "2025-12-16T00:00:00", "announcements": 40, "withdrawals": None},
            {"starttime": "2026-12-14T00:00:00", "announcements": 10, "withdrawals": None},
            {"starttime": "2026-12-15T00:00:00", "announcements": None, "withdrawals": None}]}}
        self.sources.json_routes["/prefix-count/"] = {"data": {
            "ipv4": [{"timestamp": "2020-01-01T00:00:00", "prefixes": 1},
                     {"timestamp": "2026-11-03T00:00:00", "prefixes": 2}],
            "ipv6": []}}

    def test_series_and_changes(self):
        data = toolkit.api_dashboard("as64500", 5, 500, today=TODAY)
        self.assertEqual((data["asn"], data["start"], data["days"]), ("AS64500", "2025-12-16", 365))
        updates = data["series"]["updates"]
        self.assertEqual(len(updates), 365)
        self.assertEqual((updates[0], updates[1], updates[-2], updates[-1]), (40, None, 10, 0))
        v4 = data["series"]["v4"]
        self.assertEqual((v4[0], v4[-1]), (1, 2))
        self.assertEqual(set(data["series"]["v6"]), {None})
        self.assertEqual(data["changes"], [{"date": "2026-11-03", "family": 4, "before": 1, "after": 2}])
        self.assertEqual(data["failed"], [])
        self.assertEqual(data["info"]["asn"], "AS64500")  # a pagina do AS vem junto
        url = next(u for u in self.sources.urls if "bgp-update-activity" in u)
        self.assertIn("starttime=2025-12-16T00%3A00", url)
        self.assertIn("min_sampling_period=86400", url)

    def test_source_failure_keeps_the_rest(self):
        self.sources.json_routes["/bgp-update-activity/"] = toolkit.ToolError("Timeout ao consultar RIPEstat")
        data = toolkit.api_dashboard("AS64500", 5, 500, today=TODAY)
        self.assertIsNone(data["series"]["updates"])
        self.assertEqual(data["series"]["v4"][-1], 2)
        self.assertEqual(data["failed"], ["RIPEstat (atividade BGP): Timeout ao consultar RIPEstat"])

    def test_invalid_asn(self):
        with self.assertRaises(toolkit.ToolError):
            toolkit.api_dashboard("AS-EXEMPLO", 5, 500)

    def test_security_only_counts_the_asns_own_route_objects(self):
        info = toolkit.api_dashboard("AS64500", 5, 500, today=TODAY)["info"]
        # O cone do AS-SET (clientes) nao entra na verificacao nem no aviso de fonte fraca.
        self.assertEqual(info["weak_irr"], sorted(r["prefix"] for r in info["route_objects"] if r["weak"]))
        self.assertFalse(any("Continuam aceitos" in w for w in info["warnings"]))

    def test_cache(self):
        toolkit._dashboard_cache.clear()
        self.addCleanup(toolkit._dashboard_cache.clear)
        with mock.patch.object(toolkit, "api_dashboard", return_value={"asn": "AS64500"}) as call:
            self.assertFalse(toolkit.cached_dashboard("64500", 5, 500)["cached"])
            self.assertTrue(toolkit.cached_dashboard("AS64500", 5, 500)["cached"])
            self.assertFalse(toolkit.cached_dashboard("AS64500", 5, 500, refresh=True)["cached"])
        self.assertEqual(call.call_count, 2)

    def test_partial_result_expires_sooner(self):
        toolkit._dashboard_cache.clear()
        self.addCleanup(toolkit._dashboard_cache.clear)
        partial = {"asn": "AS64500", "failed": [], "info": {"warnings": ["RIPEstat (vizinhos) indisponivel: Timeout"]}}
        with mock.patch.object(toolkit, "api_dashboard", return_value=partial), \
                mock.patch.object(toolkit.time, "monotonic", side_effect=[1000.0, 1061.0, 1061.0]):
            toolkit.cached_dashboard("AS64500", 5, 500)
            self.assertFalse(toolkit.cached_dashboard("AS64500", 5, 500)["cached"])

    def test_detail_cache_skips_partial_results(self):
        toolkit._detail_cache.clear()
        self.addCleanup(toolkit._detail_cache.clear)
        payload = {"asn": "AS64500", "prefixes": ["203.0.113.0/24"], "asns": []}
        partial = {"visibility": {"203.0.113.0/24": None}, "names": {}, "failed": {"visibility": 1}}
        full = {"visibility": {"203.0.113.0/24": 99.0}, "names": {}, "failed": {"visibility": 0}}
        with mock.patch.object(toolkit, "api_asn_detail", side_effect=[partial, full, full]) as call:
            self.assertIs(toolkit.cached_asn_detail(payload, 5), partial)
            self.assertIs(toolkit.cached_asn_detail(payload, 5), full)
            self.assertIs(toolkit.cached_asn_detail(payload, 5), full)  # agora do cache
        self.assertEqual(call.call_count, 2)

    def test_detail_cache_skips_missing_names_and_honours_refresh(self):
        toolkit._detail_cache.clear()
        self.addCleanup(toolkit._detail_cache.clear)
        payload = {"asn": "AS64500", "prefixes": [], "asns": ["AS64510"]}
        no_name = {"visibility": {}, "names": {"AS64510": ""}, "failed": {"visibility": 0, "names": 1}}
        full = {"visibility": {}, "names": {"AS64510": "AS64510 - EXEMPLO"}, "failed": {"visibility": 0, "names": 0}}
        with mock.patch.object(toolkit, "api_asn_detail", side_effect=[no_name, full, full]) as call:
            self.assertIs(toolkit.cached_asn_detail(payload, 5), no_name)  # nao guardado
            self.assertIs(toolkit.cached_asn_detail(payload, 5), full)
            self.assertIs(toolkit.cached_asn_detail(payload, 5), full)     # do cache
            self.assertIs(toolkit.cached_asn_detail(dict(payload, refresh=True), 5), full)  # busca de novo
        self.assertEqual(call.call_count, 3)


class DashboardRouteTest(unittest.TestCase):
    def start(self, profile=None):
        handler = type("Handler", (toolkit.WebHandler,), {"profile": profile, "log_message": lambda *a: None})
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_port}"

    def get(self, url):
        with urllib.request.urlopen(url, timeout=5) as res:
            return json.loads(res.read())

    def test_without_profile_asks_for_asn(self):
        self.assertFalse(self.get(self.start() + "/api/dashboard")["available"])

    def test_profile_asn_is_the_default(self):
        profile = mock.Mock(local_asn=64500)
        with mock.patch.object(toolkit, "cached_dashboard", return_value={"available": True}) as call:
            self.get(self.start(profile) + "/api/dashboard")
            self.get(self.start(profile) + "/api/dashboard?asn=AS64501&refresh=1")
        self.assertEqual(call.call_args_list[0].args[0], "64500")
        self.assertEqual(call.call_args_list[0].kwargs, {"refresh": False})
        self.assertEqual(call.call_args_list[1].args[0], "AS64501")
        self.assertEqual(call.call_args_list[1].kwargs, {"refresh": True})

    def test_invalid_asn_is_400(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.get(self.start() + "/api/dashboard?asn=xyz")
        self.assertEqual(ctx.exception.code, 400)

    def test_lookup_opens_the_dashboard(self):
        with urllib.request.urlopen(self.start() + "/", timeout=5) as res:
            body = res.read().decode()
        # Consultar ASN e o painel sao a mesma pagina: busca no topo, detalhes do AS embaixo.
        for marker in ('id="d-kpis"', 'id="d-chart"', 'id="asn-form"', 'id="d-detail"', 'id="as-nav"'):
            self.assertIn(marker, body)
        self.assertNotIn('id="view-asn"', body)
        self.assertNotIn('id="as-overview"', body)


class AcceptedNoRoaTest(unittest.TestCase):
    """Prefixos proprios sem ROA aceitos no perfil (ex.: bloco alugado cujo dono nao emite ROA)."""

    def profile(self, accepted):
        with open(os.path.join(os.path.dirname(__file__), "..", "examples", "perfil-exemplo.json"), encoding="utf-8") as f:
            data = json.load(f)
        data["accepted_no_roa"] = accepted
        return toolkit.perfil.Profile.from_dict(data)

    def dashboard(self):
        rows = [{"prefix": "192.0.2.0/24", "sources": ["RADB"], "rpki": "unknown", "weak": True},
                {"prefix": "198.51.100.0/24", "sources": ["RADB"], "rpki": "unknown", "weak": True},
                {"prefix": "203.0.113.0/24", "sources": ["RADB", "RPKI"], "rpki": "valid", "weak": False}]
        return {"asn": "AS64496", "info": {
            "asn": "AS64496", "route_objects": rows, "weak_irr": ["192.0.2.0/24", "198.51.100.0/24"],
            "prefix_rows": [{"prefix": "192.0.2.0/24", "rpki": "unknown"}],
            "warnings": ["outro aviso", toolkit.own_weak_warning("AS64496", rows[:2])]}}

    def test_profile_validates(self):
        self.assertEqual(self.profile({"192.0.2.0/24": " alugado "}).accepted_no_roa, {"192.0.2.0/24": "alugado"})
        with self.assertRaises(toolkit.bgpgen.SpecError):
            self.profile({"192.0.2.1/24": "x"})  # host bits
        with self.assertRaises(toolkit.bgpgen.SpecError):
            self.profile({"192.0.2.0/24": ""})  # motivo obrigatorio

    def test_marks_accepted_and_rewrites_the_warning(self):
        original = self.dashboard()
        data = toolkit.apply_accepted_no_roa(original, self.profile({"192.0.2.0/24": "alugado da operadora"}))
        info = data["info"]
        self.assertEqual(info["weak_irr"], ["198.51.100.0/24"])
        self.assertEqual(info["route_objects"][0]["accepted"], "alugado da operadora")
        self.assertEqual(info["prefix_rows"][0]["accepted"], "alugado da operadora")
        self.assertEqual(info["warnings"], ["outro aviso", toolkit.own_weak_warning("AS64496", info["route_objects"][1:2])])
        self.assertEqual(info["accepted_no_roa"], [{"prefix": "192.0.2.0/24", "reason": "alugado da operadora"}])
        self.assertNotIn("accepted", original["info"]["route_objects"][0])  # o cache fica intacto

    def test_all_accepted_drops_the_warning(self):
        info = toolkit.apply_accepted_no_roa(self.dashboard(), self.profile(
            {"192.0.2.0/24": "alugado", "198.51.100.0/24": "alugado"}))["info"]
        self.assertEqual((info["weak_irr"], info["warnings"]), ([], ["outro aviso"]))

    def test_only_on_the_profiles_own_asn(self):
        data = self.dashboard()
        data["asn"] = "AS64500"
        self.assertIs(toolkit.apply_accepted_no_roa(data, self.profile({"192.0.2.0/24": "alugado"})), data)
        self.assertIs(toolkit.apply_accepted_no_roa(data, None), data)


if __name__ == "__main__":
    unittest.main()
