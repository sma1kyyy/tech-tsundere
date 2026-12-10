import csv
import io
import json
import re
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from ground_station.mapping.survey_map import Anchor, feature_collection, serve_survey_map, survey_items


class SurveyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.records = [{"id": 1, "class": 'cup, "red"', "right_m": 1, "fwd_m": 0, "source": "simulator_yolo"},
                        {"id": 2, "class": "bottle", "x_m": 0, "y_m": 0, "confidence": 0},
                        {"id": 3, "class": "</script>"}]
        self.bridge = SimpleNamespace(_map_lock=threading.Lock(), live_map_items=self.records, live_session_name="live_simulator")
        self.loader = Mock(return_value=None)

    def serve(self, path):
        h = Mock(path=path)
        h.wfile = io.BytesIO()
        self.assertTrue(serve_survey_map(h, self.root, self.bridge, self.loader))
        return h

    def test_geojson_requires_valid_georeference(self):
        for suffix in ("", "?lat=5&lon=2", "?lat=nan&lon=0&heading=0", "?lat=91&lon=0&heading=0"):
            with self.subTest(suffix=suffix):
                h = self.serve("/api/vision/export.geojson" + suffix)
                self.assertEqual(h._send_json.call_args.args[1], 400)
                h._send_download.assert_not_called()

    def test_orientation_coordinates_and_missing_pose(self):
        rows = survey_items(self.records)
        f = feature_collection(rows, "test", Anchor(0, 0, 0))["features"]
        self.assertEqual(f[0]["geometry"]["coordinates"], [0.000008983, 0])
        self.assertEqual(f[0]["properties"]["source"], "simulator_yolo")
        self.assertEqual(f[1]["geometry"]["coordinates"], [0, 0])
        self.assertEqual(f[1]["properties"]["confidence"], 0)
        self.assertIsNone(f[2]["geometry"])
        self.assertEqual(Anchor(0, 0, 90).coordinates(1, 0), [0, -0.000009044])
        self.assertEqual(Anchor(55, 37, 90).coordinates(0, 0), [37, 55])
        self.assertLess(Anchor(0, 180, 0).coordinates(1, 0)[0], -179.99)

    def test_csv_quotes_and_legacy_local_coordinates(self):
        h = self.serve("/api/map/export.csv")
        records = list(csv.DictReader(io.StringIO(h._send_download.call_args.args[0].decode("utf-8-sig"))))
        self.assertEqual(records[0]["class_name"], 'cup, "red"')
        self.assertEqual(records[0]["x_m"], "1.0")
        self.assertEqual(records[2]["x_m"], "")

    def test_portable_embeds_local_assets_and_survives_class_name_markup(self):
        directory = self.root / "вылет"
        directory.mkdir()
        (directory / "mosaic.jpg").write_bytes(b"photo")
        records = [dict(self.records[2], crop_icon="/files/вылет/mosaic.jpg"),
                   dict(self.records[1], crop_url="https://unused.invalid/crop.jpg")]
        self.loader.return_value = {"items": records, "images": {"mosaic": "/files/вылет/mosaic.jpg"}}
        h = self.serve("/api/map/export.html?run=%D0%B2%D1%8B%D0%BB%D0%B5%D1%82&lat=55&lon=37&heading=10")
        html = h._send_download.call_args.args[0].decode()
        block = re.search(r'<script type="application/json" id="survey">(.*?)</script>', html, re.S).group(1)
        data = json.loads(block)
        self.assertTrue(data["portable"])
        self.assertEqual(data["anchor"], [55, 37, 10])
        self.assertTrue(data["photo"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(data["rows"][0]["crop"], data["photo"])
        self.assertEqual(data["rows"][0]["class_name"], "</script>")
        self.assertEqual(data["rows"][1]["crop"], "")

    def test_live_simulation_and_absent_archive(self):
        h = self.serve("/map")
        self.assertIn(b'"demo": true', h.wfile.getvalue())
        self.assertEqual(self.serve("/map?run=absent")._send_json.call_args.args[1], 404)
        self.assertEqual(self.serve("/map?run=..%2fother")._send_json.call_args.args[1], 400)
