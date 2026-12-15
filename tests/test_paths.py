import unittest

import asn_toolkit as toolkit
from fakes import fixture_json


class ExtractPathsTest(unittest.TestCase):
    def test_keeps_one_path_per_collector_peer(self):
        paths = toolkit.extract_lg_paths(fixture_json("looking_glass.json"))
        self.assertEqual(len(paths), 5)
        self.assertEqual(paths.count(["AS3333", "AS64510", "AS64500"]), 3)

    def test_accepts_list_paths_and_skips_empty_ones(self):
        data = {"peers": [{"as_path": [3333, "64500"]}, {"as_path": ""}, {"path": []}]}
        self.assertEqual(toolkit.extract_lg_paths(data), [["AS3333", "AS64500"]])


class SummarizePathsTest(unittest.TestCase):
    def test_visibility_counts_repeated_paths(self):
        paths = toolkit.extract_lg_paths(fixture_json("looking_glass.json"))
        checks = toolkit.summarize_paths(paths, "AS64500")
        self.assertEqual([check.visibility for check in checks], [3, 1, 1])
        self.assertEqual(checks[0].as_path, "AS3333 AS64510 AS64500")
        self.assertEqual(checks[0].upstream, "AS64510")
        self.assertTrue(all(check.status == "ORIGIN OK" for check in checks))

    def test_flags_unexpected_origin(self):
        checks = toolkit.summarize_paths([["AS3333", "AS64666"]], "AS64500")
        self.assertEqual(checks[0].status, "ORIGIN DIFERENTE")
        self.assertIn("AS64666", checks[0].suggestion)

    def test_single_hop_path_uses_origin_as_upstream(self):
        checks = toolkit.summarize_paths([["AS64500"]], None)
        self.assertEqual(checks[0].upstream, "AS64500")
        self.assertEqual(checks[0].status, "ORIGIN OK")


if __name__ == "__main__":
    unittest.main()
