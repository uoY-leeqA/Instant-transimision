import unittest
from dataclasses import replace

import cv2
import numpy as np

from instant_transmission.audio import _align_samples
from instant_transmission.config import Settings
from instant_transmission.gesture import GestureGate
from instant_transmission.scene import Scene
from instant_transmission.state import State, Teleport
from instant_transmission.vision import Observation


class TeleportTests(unittest.TestCase):
    def setUp(self):
        self.scene = Scene()
        self.settings = Settings()
        self.room = np.full((240, 432, 3), (60, 70, 80), np.uint8)
        self.frame = self.room.copy()
        self.frame[:30, :35] = (7, 170, 70)  # An independently changing object.
        self.mask = np.zeros(self.room.shape[:2], np.uint8)
        cv2.ellipse(self.mask, (211, 94), (28, 33), 0, 0, 360, 255, -1)
        cv2.ellipse(self.mask, (218, 194), (71, 59), 0, 0, 360, 255, -1)
        cv2.line(self.mask, (274, 183), (247, 91), 255, 15)
        self.frame[self.mask > 0] = (12, 28, 181)
        self.sequence = 0

    def render(self, now, pose=False, manual=False, empty=False):
        self.sequence += 1
        observation = Observation(
            1, self.sequence, now, self.room if empty else self.frame,
            np.zeros_like(self.mask) if empty else self.mask, not empty, pose,
        )
        return self.scene.render(observation.frame, now, observation, self.settings, manual)

    def test_calibration_rejects_occupied_frame(self):
        self.scene.calibrate(0, 1)
        self.render(0.4, empty=True)
        self.render(1.01, empty=True)
        self.render(1.05)
        for now in (1.09, 1.13, 1.17, 1.21):
            self.render(now, empty=True)
        self.assertIsNone(self.scene.calibration.background)
        self.render(1.25, empty=True)
        np.testing.assert_array_equal(self.scene.calibration.background, self.room)

    def test_calibration_can_accept_an_empty_room_with_a_false_positive(self):
        self.scene.calibrate(0, 1)
        self.render(1.01)
        self.assertIn("Person detected", self.scene.message)
        self.scene.calibrate(1.02, 1)
        for t in (1.05, 1.10, 1.15, 1.20, 1.25):
            self.render(t)
        np.testing.assert_array_equal(self.scene.calibration.background, self.frame)
        np.testing.assert_array_equal(self.scene.calibration.room_mask, self.mask)
        observation = Observation(1, 99, 1.30, self.frame, self.mask, True, False)
        self.assertEqual(cv2.countNonZero(self.scene._person_mask(observation)), 0)

    def test_two_teleports_and_one_snap_per_burst(self):
        self.scene.calibration.background = self.room
        start, _ = self.render(1.0)
        np.testing.assert_array_equal(start, self.frame)
        _, cues = self.render(1.04, pose=True)
        self.assertEqual(cues, [])
        _, cues = self.render(1.14, pose=True)
        self.assertEqual(cues, [])
        outline, cues = self.render(1.22, pose=True)
        self.assertEqual(cues, [("out", "lead")])
        self.assertTrue(np.any(outline != self.frame))
        _, cues = self.render(1.28, pose=True)
        self.assertEqual(cues, [("out", "hit")])
        hidden, cues = self.render(1.50, pose=True)
        self.assertEqual(cues, [])
        self.assertEqual(self.scene.teleport.state, State.INVISIBLE)
        np.testing.assert_array_equal(hidden[94, 211], self.room[94, 211])
        np.testing.assert_array_equal(hidden, self.room)
        self.assertEqual(self.render(1.53, pose=True)[1], [])
        for t in (1.57, 1.67, 1.77):
            self.render(t)
        self.render(1.80, pose=True)
        self.render(1.90, pose=True)
        _, cues = self.render(1.98, pose=True)
        self.assertEqual(cues, [("in", "lead")])
        _, cues = self.render(2.04, pose=True)
        self.assertEqual(cues, [("in", "hit")])
        visible, cues = self.render(2.25, pose=True)
        self.assertEqual(cues, [])
        np.testing.assert_array_equal(visible, self.frame)

    def test_five_countdown_ticks_and_one_shutter_after_capture(self):
        self.scene.calibrate(20, self.settings.calibration_delay)
        sounds = []
        for now in (20, 20.05, 21, 22, 23, 24, 24.8):
            sounds.extend(self.render(now, empty=True)[1])
        self.assertEqual(sounds, [("calibration", "tick")] * 4 + [("calibration", "final")])
        for now in (25.01, 25.05, 25.10, 25.15, 25.20, 25.25):
            sounds.extend(self.render(now, empty=True)[1])
        self.assertEqual(sounds[-1], ("calibration", "shutter"))
        self.assertEqual(sounds.count(("calibration", "shutter")), 1)

    def test_failed_recalibration_keeps_previous_plate_without_shutter(self):
        self.scene.calibration.background = self.room
        self.scene.calibrate(0, 5)
        _, cues = self.render(5.1)
        self.assertEqual(cues, [])
        _, cues = self.render(13.1)
        self.assertEqual(cues, [])
        self.assertIs(self.scene.calibration.background, self.room)

    def test_default_hides_shadow_beyond_detected_person(self):
        self.scene.calibration.background = self.room
        self.frame[25:50, 140:280] = (39, 49, 59)  # Cast shadow outside the tracking mask.
        self.render(1, manual=True)
        self.render(1.08)
        hidden, _ = self.render(1.5)
        np.testing.assert_array_equal(hidden, self.room)

    def test_optional_live_room_keeps_an_independently_moving_object(self):
        self.scene.calibration.background = self.room
        self.settings = replace(self.settings, live_background=True)
        self.render(1, manual=True)
        self.render(1.08)
        hidden, _ = self.render(1.5)
        np.testing.assert_array_equal(hidden[:30, :35], self.frame[:30, :35])
        np.testing.assert_array_equal(hidden[94, 211], self.room[94, 211])

    def test_manual_needs_clean_plate(self):
        frame, cues = self.render(0.5, manual=True)
        self.assertEqual(cues, [])
        self.assertEqual(self.scene.teleport.state, State.VISIBLE)
        np.testing.assert_array_equal(frame, self.frame)

    def test_timeline_catches_up_and_does_not_repeat_hit(self):
        phase = Teleport()
        self.assertTrue(phase.begin(100, 0.24))
        self.assertFalse(phase.begin(100.01, 0.70))
        self.assertEqual(phase.advance(100.50), (1.0, True))
        self.assertEqual(phase.state, State.INVISIBLE)
        self.assertEqual(phase.advance(100.51), (0, False))

    def test_tracking_loss_cannot_rearm_a_held_gesture(self):
        gate = GestureGate(armed=False)
        self.assertFalse(gate.observe(None, 0, 0.55))
        self.assertFalse(gate.observe(None, 0.19, 0.55))
        self.assertFalse(gate.observe(True, 0.22, 0.55))
        self.assertFalse(gate.armed)

    def test_custom_audio_attack_alignment_keeps_short_lead(self):
        audio = np.zeros((24000, 2), np.int16)
        audio[4800, :] = 15000
        aligned = _align_samples(audio, 48000)
        self.assertEqual(np.argmax(aligned[:, 0]), 192)
        self.assertTrue(aligned.flags.c_contiguous)


if __name__ == "__main__":
    unittest.main()
