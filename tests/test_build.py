import math
import sys
import unittest
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_gtfs as b


def dist(a, c):
    return math.hypot((a[0] - c[0]) * 110580, (a[1] - c[1]) * 110890)


class FeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = b.build(date(2026, 12, 22))
        cls.stops = {s["stop_id"]: (float(s["stop_lat"]), float(s["stop_lon"])) for s in cls.t["stops"]}
        cls.lines, cls.patterns = defaultdict(list), defaultdict(list)
        for p in cls.t["shapes"]:
            cls.lines[p["shape_id"]].append((float(p["shape_dist_traveled"]), float(p["shape_pt_lat"]), float(p["shape_pt_lon"])))
        for r in b.read("patterns"):
            cls.patterns[r["pattern_id"]].append((r["stop_id"], float(r["shape_dist_traveled"])))

    def test_counts(self):
        self.assertEqual((len(self.t["routes"]), len(self.patterns), len(self.lines)), (66, 132, 132))
        self.assertEqual({s["stop_id"] for s in self.t["stop_times"]}, set(self.stops))
        for pid, stops in self.patterns.items():
            self.assertGreaterEqual(len(stops), 2 if pid[0] == "L" else 12, pid)

    def test_stops_lie_on_their_line(self):
        for pid, stops in self.patterns.items():
            line = self.lines[pid]
            for sid, s in stops:
                i = max(1, next((i for i, p in enumerate(line) if p[0] >= s), len(line) - 1))
                p, q = line[i - 1], line[i]
                f = (s - p[0]) / ((q[0] - p[0]) or 1)
                self.assertLess(dist((p[1] + f * (q[1] - p[1]), p[2] + f * (q[2] - p[2])), self.stops[sid]), 61, (pid, sid))

    def test_distances_match_the_line(self):
        for pid, line in self.lines.items():
            for p, q in zip(line, line[1:]):
                self.assertLess(abs(dist(p[1:], q[1:]) - (q[0] - p[0])), 3, pid)
            for (_, x), (_, y) in zip(self.patterns[pid], self.patterns[pid][1:]):
                self.assertGreater(y, x, pid)

    def test_directions_mirror_each_other(self):
        for r in self.t["routes"]:
            a, c = self.lines[r["route_id"] + "-0"], self.lines[r["route_id"] + "-1"]
            self.assertLess(dist(a[0][1:], c[-1][1:]), 1500, r["route_id"])
            self.assertLess(dist(a[-1][1:], c[0][1:]), 1500, r["route_id"])

    def test_other_companies(self):
        """The routes of the six other companies come from the municipal map of 2016 and must stay plausible."""
        routes = {r["route_id"]: r for r in b.read("routes") if r["agency_id"] not in ("socobuses", "cable")}
        self.assertEqual(len(routes), 33)
        self.assertTrue(all(r["evidence"] for r in routes.values()))
        runs = defaultdict(list)
        for r in b.read("patterns"):
            if r["route_id"] in routes:
                runs[r["pattern_id"]].append((float(r["shape_dist_traveled"]), int(r["run_seconds"])))
        for pid, stops in runs.items():
            gaps = [y[0] - x[0] for x, y in zip(stops, stops[1:])]
            self.assertLess(max(gaps), 660, pid)
            self.assertTrue(all(y[1] > x[1] for x, y in zip(stops, stops[1:])), pid)
            self.assertTrue(11 < stops[-1][0] / stops[-1][1] * 3.6 < 20, pid)
        for f in b.read("service"):
            if f["route_id"] in routes:
                self.assertGreaterEqual(int(f["headway_secs"]), 600)
        # Socobuses now uses the numbers that Unitrans had in 2016, so passengers must not see the old numbers.
        for r in self.t["routes"]:
            if r["route_id"] in routes:
                self.assertNotRegex(r["route_short_name"] + r["route_long_name"], r"\d")

    def test_public_names(self):
        for s in self.t["stops"]:
            self.assertNotRegex(s["stop_name"].lower(), r"^$|^paradero$|estimada")

    def test_frequencies_and_calendar(self):
        last = {}
        for f in self.t["frequencies"]:
            self.assertLess(f["start_time"], f["end_time"])
            self.assertGreaterEqual(f["start_time"], last.get(f["trip_id"], ""))
            last[f["trip_id"]] = f["end_time"]
        added = {r["date"] for r in self.t["calendar_dates"] if r["exception_type"] == 1}
        self.assertEqual(added, {"20261225", "20270101", "20270111"})


if __name__ == "__main__":
    unittest.main()
