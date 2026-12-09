import json
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from service.manage import Handler, Repository
from tools import baseokb_export


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os

        cls.repo = Repository(
            mode=os.getenv("BASEOKB_MODE", "mysql"),
            username=os.getenv("BASEOKB_MYSQL_USERNAME", "root"),
            password=os.getenv("BASEOKB_MYSQL_PASSWORD", ""),
        ).load()
        Handler.repo = cls.repo
        Handler.mysql_username = cls.repo.username
        Handler.mysql_password = cls.repo.password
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

    def get_error(self, path):
        try:
            urllib.request.urlopen(self.base + path)
        except urllib.error.HTTPError as error:
            self.assertIn(error.status, {400, 404})
            return error.reason
        self.fail("expected HTTP error")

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

    def test_rule_lineage_fields(self):
        result = self.get("/api/baseokb/v1/rules?limit=1")
        row = result["rows"][0]
        for key in (
            "semantic_role", "scenario_ids", "relation_ids", "relation_conditions",
            "evidence_basis", "incident_support_count", "raw_ref",
        ):
            self.assertIn(key, row)
        self.assertIsInstance(row["scenario_ids"], list)
        self.assertIsInstance(row["relation_ids"], list)
        self.assertIsInstance(row["relation_conditions"], list)
        self.assertIsInstance(row["incident_support_count"], int)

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

    def test_families_review_view(self):
        result = self.get("/api/baseokb/v1/families?limit=200")
        self.assertEqual(result["total"], 77)
        self.assertTrue(result["rows"][0]["family_type"].startswith("fam."))
        self.assertGreater(result["rows"][0]["review_order"], 0)

        pending = self.get("/api/baseokb/v1/families?review_status=pending&limit=200")
        self.assertEqual(pending["total"], 11)
        self.assertTrue(all(row["review_status"] == "pending" for row in pending["rows"]))

        high = self.get("/api/baseokb/v1/families?confidence=high&domain=server&limit=200")
        self.assertGreater(high["total"], 0)
        self.assertTrue(all(row["confidence"] == "high" and row["domain"] == "server" for row in high["rows"]))

    def test_families_filter_by_l2_type(self):
        result = self.get("/api/baseokb/v1/families?l2_type=infra.network.link_failure&limit=200")
        self.assertGreater(result["total"], 0)
        self.assertTrue(all("infra.network.link_failure" in row["l2_types"] for row in result["rows"]))

    def test_scenario_trigger_chains(self):
        result = self.get("/api/baseokb/v1/scenarios?limit=200")
        by_id = {row["scenario_id"]: row for row in result["rows"]}
        self.assertEqual(
            by_id["sc_power_chain"]["trigger_chains"][0]["types"],
            [
                "infra.power.facility_supply_interrupt",
                "infra.power.ups_input_interrupt",
                "infra.power.ups_output_interrupt",
                "infra.power.rack_power_loss",
                "infra.power.device_power_loss",
            ],
        )
        link_chains = {
            tuple(chain["types"]): chain for chain in by_id["sc_link_reachability"]["trigger_chains"]
        }
        optical_chain = link_chains[(
            "infra.network.optical_module_health_degrade",
            "infra.network.link_quality_degrade",
            "infra.network.link_failure",
            "infra.network.channel_reachability_failure",
            "infra.network.node_reachability_failure",
        )]
        self.assertEqual(
            [relation["relation_id"] for relation in optical_chain["relations"]],
            ["rel_link_001", "rel_link_002", "rel_link_003", "rel_link_004"],
        )

    def test_export_manifest_is_served_from_validated_path(self):
        export_id = f"{self.repo.snapshot_id}-review-23"
        with tempfile.TemporaryDirectory() as temporary_directory:
            original_export_root = baseokb_export.EXPORT_ROOT
            baseokb_export.EXPORT_ROOT = Path(temporary_directory)
            try:
                export_directory = baseokb_export.EXPORT_ROOT / export_id
                export_directory.mkdir(parents=True)
                for file_name in ("l2-types.csv", "families.csv", "relations.csv"):
                    (export_directory / file_name).write_bytes(b"test\n")
                (export_directory / "manifest.json").write_text(
                    json.dumps({
                        "snapshot_id": self.repo.snapshot_id,
                        "review_event_head": 23,
                        "exporter_version": "baseokb-exporter-v1",
                        "files": [],
                    }),
                    encoding="utf-8",
                )
                result = self.get(f"/api/baseokb/v1/export-manifest/{export_id}")
                self.assertEqual(result["snapshot_id"], self.repo.snapshot_id)
                self.assertEqual(result["review_event_head"], 23)
            finally:
                baseokb_export.EXPORT_ROOT = original_export_root
        self.assertEqual(self.get_error(f"/api/baseokb/v1/export-manifest/{export_id}%2F..%2Fother"), "Bad Request")

    def test_export_download_error_codes(self):
        export_id = f"{self.repo.snapshot_id}-review-23"
        self.assertEqual(self.get_error(f"/api/baseokb/v1/exports/{export_id}%2F..%2Fother/unknown.csv"), "Bad Request")
        self.assertEqual(self.get_error(f"/api/baseokb/v1/exports/{export_id}/missing.csv"), "Bad Request")
        self.assertEqual(self.get_error(f"/api/baseokb/v1/exports/not-found/manifest.json"), "Not Found")

    def test_llm_generation_history(self):
        result = self.get("/api/baseokb/v1/llm/generations?proposal_id=2")
        self.assertGreaterEqual(result["total"], 1)
        generation = result["rows"][0]
        self.assertEqual(generation["proposal_id"], 2)
        self.assertTrue(generation["messages"])
        self.assertIn("system", [message["role"] for message in generation["messages"]])
        self.assertIn("user", [message["role"] for message in generation["messages"]])
        self.assertIn("assistant", [message["role"] for message in generation["messages"]])


if __name__ == "__main__":
    unittest.main()
