import json
from pathlib import Path
import unittest
from cloudwatch import metric_windows
from gate import evaluate

class MetricExportTests(unittest.TestCase):
    def setUp(self):
        self.response = json.loads(Path("cloudwatch-export.json").read_text())
        self.time = "2026-06-01T15:03:30Z"

    def windows(self):
        return metric_windows(self.response, as_of=self.time)

    def test_order_and_units(self):
        windows = self.windows()
        self.assertEqual(windows[0]["requests"], 200)
        self.assertEqual(windows[-1]["p95_ms"], 220)
        self.assertEqual(evaluate(windows)["decision"], "PROMOTE")

    def test_stale(self):
        self.time = "2026-06-01T15:12:00Z"
        with self.assertRaisesRegex(ValueError, "stale"):
            self.windows()

    def test_gap(self):
        for result in self.response["MetricDataResults"]:
            result["Timestamps"].pop(1)
            result["Values"].pop(1)
        with self.assertRaisesRegex(ValueError, "missing observation"):
            self.windows()

    def test_incomplete(self):
        self.response["MetricDataResults"][0]["StatusCode"] = "PartialData"
        with self.assertRaisesRegex(ValueError, "not complete"):
            self.windows()

    def test_mismatched_timestamps(self):
        self.response["MetricDataResults"][0]["Timestamps"][0] = "2026-06-01T15:03:00Z"
        with self.assertRaisesRegex(ValueError, "timestamps differ"):
            self.windows()

    def test_unhealthy_targets(self):
        self.response["MetricDataResults"][3]["Values"][2] = 0
        self.assertEqual(evaluate(self.windows())["decision"], "ROLLBACK")

    def test_paginated(self):
        self.response["NextToken"] = "synthetic"
        with self.assertRaisesRegex(ValueError, "paginated"):
            self.windows()
