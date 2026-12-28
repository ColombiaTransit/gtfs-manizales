import os
from pathlib import Path
import unittest
from audit_manizales_realtime import audit


@unittest.skipUnless(os.environ.get("MANIZALES_GTFS_ZIP"), "set MANIZALES_GTFS_ZIP to the pinned release ZIP")
class ReleaseAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = audit(Path(os.environ["MANIZALES_GTFS_ZIP"]))

    def test_release_identity(self):
        self.assertEqual(self.result["sha256"], "2ebf96adbfd8c42cacdc2b66749d5eccdadf2f3e3d75a39ba52b410c3ceae496")

    def test_route_inventory(self):
        self.assertEqual(self.result["route_types"], {"3": 63, "6": 3})
        self.assertEqual(len(self.result["socobuses_route_ids"]), 30)
        self.assertEqual(self.result["cable_route_ids"], ["L1", "L2", "L3"])

    def test_trip_references(self):
        self.assertEqual(self.result["unmatched_trip_route_ids"], [])
        self.assertEqual(self.result["unmatched_frequency_trip_ids"], [])

    def test_frequency_service(self):
        self.assertEqual(self.result["frequency_exact_times"], {"0": 396})
