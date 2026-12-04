from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import numpy as np

from instant_transmission.calibration_store import CalibrationStore
from instant_transmission.updates import select_asset


class SavedCalibrationTests(TestCase):
    def test_camera_switch_and_restart_restore_separate_rooms(self):
        with TemporaryDirectory() as folder:
            first = (0, 1280, 720, 1280, 720)
            second = (1, 1280, 720, 1280, 720)
            shape = (16, 24, 3)
            room_a = np.zeros(shape, dtype=np.uint8)
            room_b = np.full(shape, 211, dtype=np.uint8)
            mask = np.ones((8, 12), dtype=np.uint8)
            store = CalibrationStore(Path(folder))
            try:
                store.save(first, room_a, mask)
                store.save(second, room_b, mask)
                np.testing.assert_array_equal(store.restore(first, shape)[0], room_a)
                np.testing.assert_array_equal(store.restore(second, shape)[0], room_b)
                self.assertEqual(store.restore((2, *first[1:]), shape), (None, None))
            finally:
                store.close()

            reopened = CalibrationStore(Path(folder))
            try:
                np.testing.assert_array_equal(reopened.restore(first, shape)[1], mask)
                np.testing.assert_array_equal(reopened.restore(second, shape)[0], room_b)
                self.assertEqual(reopened.restore(second, (20, 25, 3)), (None, None))
                reopened.path(first).write_bytes(b"corrupt")
                self.assertEqual(reopened.restore(first, shape), (None, None))
            finally:
                reopened.close()


class ReleaseTests(TestCase):
    def test_selection_matches_architecture_and_requires_digest(self):
        release = {"tag_name": "v1.4.0", "assets": [
            {"name": "Instant-Transmission-1.4.0-macOS-Apple-Silicon.dmg", "id": 1,
             "digest": "sha256:" + "a" * 64, "size": 200},
            {"name": "Instant-Transmission-1.4.0-macOS-Intel.dmg", "id": 2,
             "size": 100},
            {"name": "Instant-Transmission-1.4.0-Windows.exe", "id": 3,
             "digest": "sha256:" + "b" * 64, "size": 300},
        ]}
        self.assertEqual(select_asset(release, "Darwin", "arm64").asset, 1)
        self.assertIsNone(select_asset(release, "Darwin", "x86_64"))
        self.assertEqual(select_asset(release, "Windows", "AMD64").asset, 3)
        self.assertIsNone(select_asset(release, "Linux", "x86_64"))
        release["tag_name"] = "v1.2.0"
        self.assertIsNone(select_asset(release, "Windows", "AMD64"))
