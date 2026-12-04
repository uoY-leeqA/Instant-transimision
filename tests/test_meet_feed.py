from dataclasses import replace
import json
from time import monotonic, sleep
import unittest
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import urlopen

import cv2
import numpy as np

from instant_transmission.config import Settings
from instant_transmission.meet_feed import MeetFeed


class MeetFeedTests(unittest.TestCase):
    def setUp(self):
        self.feed = MeetFeed()
        self.addCleanup(self.feed.close)
        self.url = self.feed.start()

    def test_loopback_token_and_live_video(self):
        address = urlsplit(self.url)
        self.assertEqual(address.hostname, "127.0.0.1")
        with self.assertRaises(HTTPError) as response:
            urlopen(f"http://{address.netloc}/video", timeout=2)
        self.assertEqual(response.exception.code, 404)
        with urlopen(self.url, timeout=2) as page:
            self.assertIn(b"Enable effects audio", page.read())
        frame = np.full((120, 160, 3), 174, dtype=np.uint8)
        self.feed.publish(frame, Settings())
        with urlopen(self.url + "video", timeout=2) as video:
            self.assertIn("multipart/x-mixed-replace", video.headers["Content-Type"])
            self.assertEqual(video.readline(), b"--frame\r\n")
            self.assertIn(b"image/jpeg", video.readline())
            length = int(video.readline().split(b": ", 1)[1])
            self.assertEqual(video.readline(), b"\r\n")
            data = np.frombuffer(video.read(length), dtype=np.uint8)
            self.assertAlmostEqual(cv2.imdecode(data, cv2.IMREAD_COLOR).mean(), 174, places=0)

    def test_effect_events_and_audio_play_without_desktop_mixer(self):
        with urlopen(self.url + "events", timeout=2) as events:
            self.assertEqual(events.readline(), b": connected\n")
            self.assertEqual(events.readline(), b"\n")
            deadline = monotonic() + 1
            while not self.feed.listeners and monotonic() < deadline:
                sleep(0.002)
            self.feed.play("out", "hit", replace(Settings(), sound_enabled=False))
            self.feed.play("in", "hit", replace(Settings(), volume=0.4))
            self.assertEqual(json.loads(events.readline().removeprefix(b"data: ")), ["in_hit", 0.4])
        with urlopen(self.url + "in_hit", timeout=2) as sound:
            self.assertEqual(sound.headers["Content-Type"], "audio/wav")
            self.assertEqual(sound.read(4), b"RIFF")


if __name__ == "__main__":
    unittest.main()
