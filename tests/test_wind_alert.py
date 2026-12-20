import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "forecast", Path(__file__).resolve().parents[1] / "scripts/fetch_stac_denmark.py"
)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

NOW = datetime(2026, 12, 20, 9, 15, tzinfo=timezone.utc)
FIRST = NOW.replace(minute=0) + timedelta(hours=1)

def row(i, wind=5, gust=8):
    return {"time": (FIRST + timedelta(hours=i)).isoformat(), "wind": wind, "gust": gust}

class WindAlertTests(unittest.TestCase):
    def setUp(self):
        self.rows = [row(i) for i in range(52)]

    def alert(self, rows):
        return m.build_wind_alert(rows, now=NOW)

    def test_complete_clear(self):
        a = self.alert(self.rows)
        self.assertIs(a["active"], False)
        self.assertEqual(a["status"], "clear")
        self.assertTrue(a["dataComplete"])
        self.assertEqual(a["expectedHourlySamples"], 52)

    def test_gust_threshold_inclusive(self):
        self.rows[1]["gust"] = 14
        a = self.alert(self.rows)
        self.assertIs(a["active"], True)
        self.assertEqual(a["firstTime"], self.rows[1]["time"])

    def test_mean_threshold_inclusive_even_with_missing_gusts(self):
        rows = [row(i, gust=None) for i in range(52)]
        rows[0]["wind"] = 10
        a = self.alert(rows)
        self.assertIs(a["active"], True)
        self.assertFalse(a["dataComplete"])
        self.assertEqual(a["missingGustSamples"], 52)

    def test_all_gusts_missing_is_unknown_not_clear(self):
        a = self.alert([row(i, gust=None) for i in range(52)])
        self.assertIsNone(a["active"])
        self.assertEqual(a["status"], "unknown")
        self.assertIsNone(a["maxGustMs"])

    def test_partial_missing_and_zero_are_distinct(self):
        self.rows[0]["gust"] = 0
        self.rows[1]["gust"] = float("nan")
        self.rows[2]["gust"] = -1
        a = self.alert(self.rows)
        self.assertEqual(a["missingGustSamples"], 2)
        self.assertEqual(a["status"], "unknown")
        json.dumps(a, allow_nan=False)

    def test_missing_time_and_empty_forecast(self):
        self.assertEqual(self.alert(self.rows[1:])["missingGustSamples"], 1)
        self.assertEqual(self.alert([])["status"], "unknown")

    def test_stac_three_hour_fallback_is_not_clear(self):
        a = self.alert(self.rows[::3])
        self.assertEqual(a["status"], "unknown")
        self.assertEqual(a["missingGustSamples"], 34)

    def test_horizon_excludes_outside_times(self):
        a = self.alert(self.rows + [row(-1, gust=99), row(52, gust=99)])
        self.assertEqual(a["status"], "clear")
        self.assertEqual(a["maxGustMs"], 8)

    def test_missing_mean_but_gust_trigger(self):
        a = self.alert([row(0, wind=None, gust=19)])
        self.assertTrue(a["active"])
        self.assertFalse(a["dataComplete"])

    def test_metadata_identifies_scalar_gust_not_components(self):
        meta = {"shortName":"max_i10fg", "edition":2, "discipline":0,
                "parameterCategory":2, "parameterNumber":22,
                "typeOfLevel":"heightAboveGround", "level":10,
                "typeOfStatisticalProcessing":2}
        with patch.object(m, "safe_get", side_effect=lambda gid,k,default=None: gid.get(k,default)):
            self.assertEqual(m.canonical_field(meta), "fg")
            for change in [{"parameterNumber":23}, {"level":50}, {"typeOfStatisticalProcessing":0}]:
                self.assertNotEqual(m.canonical_field(meta | change), "fg")
            self.assertEqual(m.canonical_field({"shortName":"fg","edition":1,"level":10,"typeOfLevel":"heightAboveGround"}), "fg")

    def test_hourly_merge_preserves_available_stac(self):
        stac = [row(0, gust=14)]
        edr = [row(0, gust=None), row(1, gust=15)]
        with patch.object(m, "fetch_hourly_wind", return_value=edr):
            rows, source = m.alert_rows("2026-12-20T06:00:00Z", stac)
        self.assertEqual(rows[0]["gust"], 14)
        self.assertEqual(rows[1]["gust"], 15)

    def test_edr_unavailable_falls_back(self):
        with patch.object(m, "fetch_hourly_wind", side_effect=OSError("test")):
            rows, source = m.alert_rows("2026-12-20T06:00:00Z", self.rows[::3])
        self.assertEqual(source, "STAC")
        self.assertEqual(self.alert(rows)["status"], "unknown")

    def test_hourly_shape_and_missing_parameter(self):
        t = [FIRST.isoformat()]
        field = {"axisNames":["t","y","x"],"shape":[1,1,1],"values":[14]}
        payload = {"domain":{"axes":{"t":{"values":t}}},"ranges":{"gust-wind-speed-10m":field}}
        rows = m.parse_hourly_wind(payload)
        self.assertEqual(rows[0]["gust"], 14)
        self.assertIsNone(rows[0]["wind"])
        field["shape"] = [2,1,1]
        with self.assertRaises(ValueError):
            m.parse_hourly_wind(payload)

if __name__ == "__main__":
    unittest.main()
