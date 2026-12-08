import json
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

from service.manage import Handler, Repository


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = Repository().load()
        Handler.repo = cls.repo
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def get(self, path):
        with urllib.request.urlopen(self.base + path) as response:
            self.assertEqual(response.status, 200)
            return json.load(response)

    def test_counts(self):
        self.assertEqual(len(self.repo.types), 86)
        self.assertEqual(len(self.repo.rules), 885)
        self.assertEqual(len(self.repo.relations), 69)
        self.assertEqual(len(self.repo.scenarios), 21)

    def test_type_filter_and_pagination(self):
        result = self.get("/api/baseokb/v1/types?domain=network&limit=3&offset=0")
        self.assertEqual(result["total"], 35)
        self.assertLessEqual(len(result["rows"]), 3)

    def test_rules_by_l2_type(self):
        result = self.get("/api/baseokb/v1/types?domain=network&limit=1")
        l2_type = result["rows"][0]["l2_type"]
        rules = self.get(f"/api/baseokb/v1/rules?l2_type={l2_type}&limit=200")
        self.assertGreater(rules["total"], 0)
        self.assertTrue(all(row["l2_type"] == l2_type for row in rules["rows"]))

    def test_relations_filter(self):
        result = self.get("/api/baseokb/v1/relations?relation_type=trigger&limit=200")
        self.assertEqual(result["total"], 41)
        cross = self.get("/api/baseokb/v1/relations?propagation_kind=object_cross_domain&limit=200")
        self.assertEqual(cross["total"], 5)

    def test_scenarios(self):
        result = self.get("/api/baseokb/v1/scenarios?limit=200")
        self.assertEqual(result["total"], 21)

    def test_overview(self):
        result = self.get("/api/baseokb/v1/overview")
        self.assertEqual(result["types"], 86)
        self.assertEqual(result["rules"], 885)
        self.assertEqual(result["scenarios"], 21)
        self.assertEqual(result["relations"], 69)
        self.assertEqual(result["trigger_relations"], 41)
        self.assertEqual(result["object_cross_domain"], 5)
        self.assertFalse(result["verified_by_real_incidents"])


if __name__ == "__main__":
    unittest.main()
