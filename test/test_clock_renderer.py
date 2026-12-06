from datetime import datetime
import os
import struct
import sys
import tempfile
import unittest

LIB_DIR = os.path.abspath(
    os.path.join(
        os.path.dirname(__file__),
        "..",
        "kodi",
        "service.kidsflix.status",
        "resources",
        "lib",
    )
)
if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

from clock_renderer import half_day_sectors, render_clock_png, write_clock_png


class TestClockRenderer(unittest.TestCase):
    def test_half_day_sectors_am_and_pm_splitting(self):
        windows = [{"start": "06:00", "end": "18:50"}]
        # AM half (00:00..12:00) -> 06:00..12:00 (360..720)
        self.assertEqual(half_day_sectors(windows, is_pm=False, enforced=True), [(360, 720)])
        # PM half (12:00..24:00) -> 00:00..06:50 on 12h dial (0..410)
        self.assertEqual(half_day_sectors(windows, is_pm=True, enforced=True), [(0, 410)])

        # Multi-window weekday
        multi = [{"start": "06:00", "end": "08:00"}, {"start": "14:00", "end": "18:50"}]
        self.assertEqual(half_day_sectors(multi, is_pm=False, enforced=True), [(360, 480)])
        self.assertEqual(half_day_sectors(multi, is_pm=True, enforced=True), [(120, 410)])

        # Unenforced -> full 12h ring
        self.assertEqual(half_day_sectors([], is_pm=True, enforced=False), [(0, 720)])

    def test_render_clock_png_valid_dimensions_and_am_pm_difference(self):
        am_bytes = render_clock_png(
            now_dt=datetime(2026, 12, 6, 9, 15),
            windows=[{"start": "06:00", "end": "18:50"}],
            enforced=True,
            in_window=True,
            size=200,
        )
        pm_bytes = render_clock_png(
            now_dt=datetime(2026, 12, 6, 15, 30),
            windows=[{"start": "06:00", "end": "18:50"}],
            enforced=True,
            in_window=True,
            size=200,
        )
        self.assertTrue(am_bytes.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertTrue(pm_bytes.startswith(b"\x89PNG\r\n\x1a\n"))
        width, height = struct.unpack(">II", am_bytes[16:24])
        self.assertEqual((width, height), (200, 200))
        self.assertNotEqual(am_bytes, pm_bytes)

    def test_write_clock_png_replaces_stale_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p1 = write_clock_png(
                output_dir=tmpdir,
                now_dt=datetime(2026, 12, 6, 15, 30),
                windows=[{"start": "06:00", "end": "18:50"}],
                enforced=True,
                in_window=True,
                size=160,
            )
            self.assertTrue(os.path.isfile(p1))
            p2 = write_clock_png(
                output_dir=tmpdir,
                now_dt=datetime(2026, 12, 6, 15, 31),
                windows=[{"start": "06:00", "end": "18:50"}],
                enforced=True,
                in_window=True,
                size=160,
            )
            self.assertTrue(os.path.isfile(p2))
            self.assertNotEqual(p1, p2)
            self.assertFalse(os.path.exists(p1))


if __name__ == "__main__":
    unittest.main()
