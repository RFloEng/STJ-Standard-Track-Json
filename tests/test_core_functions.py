"""Direct tests of small public functions of tools/stj_core.py that the rest of the suite reaches only indirectly.
Run: python -m unittest discover tests"""
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import stj_core as core  # noqa: E402


class DynamicReferences(unittest.TestCase):
    """The reference implementations named in spec §6.10."""

    def test_evaporation_rate(self):
        self.assertAlmostEqual(core.evaporation_rate(1.0, 0.1, 5.0, 30.0, 10.0), 3.0)
        self.assertEqual(core.evaporation_rate(1.0, 0.1, 5.0, 8.0, 10.0), 0.0)     # track below dew point: no drying

    def test_water_step(self):
        self.assertAlmostEqual(core.water_step(0.001, 3600, 10, 2, 1), 0.008)       # +7 mm/h for an hour
        self.assertEqual(core.water_step(0.001, 3600, 0, 5, 5), 0.0)                # never below dry
        self.assertAlmostEqual(core.water_step(0.0, 3600, 10, 0, 0, shelter=1.0), 0.0)

    def test_rut_depth_after_passes(self):
        self.assertAlmostEqual(core.rut_depth_after_passes(0.0, 0.01, 0.05, 0), 0.0)
        one = core.rut_depth_after_passes(0.0, 0.01, 0.05, 1)
        self.assertAlmostEqual(one, 0.05 * 0.2)
        self.assertLess(core.rut_depth_after_passes(0.0, 0.01, 0.05, 1000), 0.05 + 1e-12)

    def test_wear_from_cars(self):
        self.assertEqual(core.wear_from_cars(0, 20), 0.0)
        self.assertAlmostEqual(core.wear_from_cars(20, 20), 1 - math.exp(-1))

    def test_track_temperature_step(self):
        self.assertEqual(core.track_temperature_step(20, 0, 20, 15, 1.0, 0.0, 600), 20)
        near = core.track_temperature_step(20, 10 ** 6, 20, 15, 1.0, 0.0, 600)
        self.assertAlmostEqual(near, 35.0)
        self.assertAlmostEqual(core.track_temperature_step(20, 600, 20, 15, 1.0, 1.0, 600), 20.0)   # full shade: no gain


class Geometry(unittest.TestCase):
    SQUARE = [[0, 0], [2, 0], [2, 2], [0, 2]]

    def test_ring_area_is_signed(self):
        self.assertAlmostEqual(core.ring_area(self.SQUARE), 4.0)
        self.assertAlmostEqual(core.ring_area(self.SQUARE[::-1]), -4.0)

    def test_ring_crosses_itself(self):
        self.assertFalse(core.ring_crosses_itself(self.SQUARE))
        self.assertTrue(core.ring_crosses_itself([[0, 0], [2, 2], [2, 0], [0, 2]]))

    def test_point_in_polygon(self):
        self.assertTrue(core.point_in_polygon(self.SQUARE, 1, 1))
        self.assertFalse(core.point_in_polygon(self.SQUARE, 3, 1))

    def test_in_band(self):
        band = {"s_start": 10, "s_end": 20, "t_min": -2, "t_max": 2}
        self.assertTrue(core.in_band(band, 15, 0))
        self.assertFalse(core.in_band(band, 25, 0))
        self.assertFalse(core.in_band(band, 15, 3))
        wrap = {"s_start": 90, "s_end": 10, "t_min": -2, "t_max": 2}               # crosses s = 0 on a closed line
        self.assertTrue(core.in_band(wrap, 95, 0))
        self.assertTrue(core.in_band(wrap, 5, 0))
        self.assertFalse(core.in_band(wrap, 50, 0))

    def test_offset_at(self):
        offsets = [(0.0, 1.0), (10.0, 2.0), (20.0, 3.0)]
        self.assertEqual(core.offset_at(offsets, 9.0), 2.0)
        self.assertEqual(core.offset_at(offsets, 19.0, closed_length=22.0), 3.0)
        self.assertEqual(core.offset_at(offsets, 21.5, closed_length=22.0), 1.0)    # nearer to s = 0 across the seam


class Sources(unittest.TestCase):
    def test_derived_sources_order(self):
        d = {"source": "a", "sources": ["b", "c"], "void_source": "v"}
        self.assertEqual(core.derived_sources(d), ["a", "b", "c", "v"])
        self.assertEqual(core.derived_sources({}), [])

    def test_needs_attribution(self):
        self.assertTrue(core.needs_attribution({"spdx": "CC-BY-4.0"}))
        self.assertFalse(core.needs_attribution({"spdx": "CC-BY-4.0", "attribution": "Someone"}))
        self.assertFalse(core.needs_attribution({"spdx": "CC0-1.0"}))
        self.assertFalse(core.needs_attribution(None))


class Sun(unittest.TestCase):
    TIME = {"date": "2026-06-21", "local_time": "12:00"}

    def test_sun_utc_with_a_zone_longitude_or_nothing(self):
        try:
            import zoneinfo
            zoneinfo.ZoneInfo("Europe/Madrid")
        except Exception:                                                           # no tz database installed
            self.skipTest("no time zone database")
        got = core.sun_utc({"default_time": self.TIME, "timezone": "Europe/Madrid"})
        self.assertEqual((got.hour, got.day), (10, 21))                             # CEST is UTC+2
        by_lon = core.sun_utc({"default_time": self.TIME, "geo_reference": {"longitude": 30.0}})
        self.assertEqual(by_lon.hour, 10)                                           # 15 deg per hour
        self.assertIsNone(core.sun_utc({"default_time": self.TIME}))               # no zone, no longitude
        self.assertIsNone(core.sun_utc({}))


class Png(unittest.TestCase):
    def test_png_bytes_round_trips_and_write_png_keeps_equal_files(self):
        import tempfile
        px = [(i * 7) % 256 for i in range(4 * 3 * 3)]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "a.png"
            core.write_png(path, 4, 3, px, 3)
            r = core.read_png(path)
            self.assertEqual((r.width, r.height, r.channels, list(r.data)), (4, 3, 3, px))
            # same pixels in another encoding: the file is not rewritten
            other = bytearray(path.read_bytes())
            path2 = Path(d) / "b.png"
            import struct
            import zlib
            rows = b"".join(b"\x00" + bytes(px[j * 12:(j + 1) * 12]) for j in range(3))
            body = zlib.compress(rows, 1)
            chunk = lambda k, b: struct.pack(">I", len(b)) + k + b + struct.pack(">I", zlib.crc32(k + b) & 0xFFFFFFFF)  # noqa: E731
            path2.write_bytes(core.PNG_MAGIC + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 3, 8, 2, 0, 0, 0))
                              + chunk(b"IDAT", body) + chunk(b"IEND", b""))
            before = path2.read_bytes()
            core.write_png(path2, 4, 3, px, 3)
            self.assertEqual(path2.read_bytes(), before)
            core.write_png(path2, 4, 3, [0] * len(px), 3)                           # different pixels: rewritten
            self.assertNotEqual(path2.read_bytes(), before)
            self.assertEqual(other, bytearray(path.read_bytes()))


if __name__ == "__main__":
    unittest.main()
