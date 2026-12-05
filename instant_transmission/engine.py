from dataclasses import dataclass
from queue import Empty, SimpleQueue
from threading import Event, Thread
from time import monotonic

import cv2

from .audio import Audio
from .capture import Camera
from .calibration_store import CalibrationStore
from .meet_feed import MeetFeed
from .scene import Scene
from .virtual_camera import VirtualCamera
from .vision import Vision


@dataclass
class Preview:
    frame: object = None
    fps: float = 0
    state: str = ""
    gesture: str = ""
    background: str = ""
    status: str = ""


class Engine:
    def __init__(self, settings):
        cv2.setUseOptimized(True)
        cv2.setNumThreads(2)
        self.settings = settings
        self.commands = SimpleQueue()
        self.stop = Event()
        self.camera = Camera(settings.camera_mode)
        self.calibrations = CalibrationStore()
        self.vision = Vision()
        self.audio = Audio()
        self.meet_feed = MeetFeed()
        self.virtual = VirtualCamera()
        self.preview = Preview(status="Opening webcam…")
        self.virtual_enabled = False
        self.virtual_revision = 0
        self.audio.configure((settings.out_sound, settings.in_sound))
        self.thread = Thread(target=self._run, name="compositor", daemon=True)
        self.thread.start()

    def send(self, name, value=None):
        self.commands.put((name, value))

    def close(self):
        self.stop.set()
        self.thread.join(timeout=2)
        self.camera.close()
        self.calibrations.close()
        self.vision.close()
        self.virtual.close()
        self.audio.close()
        self.meet_feed.close()

    def _run(self):
        scene = Scene()
        epoch = None
        calibration_key = None
        restored_room = False
        last_sequence = -1
        last_render = monotonic()
        average = 0.0
        next_frame = 0.0
        while not self.stop.is_set():
            calibrate = False
            manual = False
            while True:
                try:
                    name, value = self.commands.get_nowait()
                except Empty:
                    break
                if name == "settings":
                    previous = self.settings
                    self.settings = value
                    self.camera.mode = value.camera_mode
                    if previous.sound_enabled and not value.sound_enabled:
                        self.audio.mute()
                    paths = value.out_sound, value.in_sound
                    if paths != (previous.out_sound, previous.in_sound):
                        self.audio.configure(paths)
                elif name == "virtual":
                    self.virtual_enabled = value
                    self.virtual_revision += 1
                elif name == "calibrate":
                    calibrate = True
                elif name == "manual":
                    manual = True
            settings = self.settings
            self.virtual.configure(self.virtual_enabled, settings.virtual_backend,
                                   settings.fps, self.virtual_revision)
            packet = self.camera.latest
            now = monotonic()
            if packet is None or packet.mode != settings.camera_mode or now - packet.timestamp > 0.8:
                self.preview = Preview(status=self.camera.status or "Waiting for webcam frames…")
                self.virtual.frame = None
                self.meet_feed.publish(None, settings)
                self.stop.wait(0.035)
                continue
            key = (*packet.mode[:3], *packet.geometry)
            if epoch != packet.epoch or key != calibration_key:
                epoch = packet.epoch
                calibration_key = key
                scene = Scene()
                room, mask = self.calibrations.restore(key, packet.frame.shape)
                scene.calibration.background = room
                scene.calibration.room_mask = mask
                restored_room = room is not None
                average = 0
                next_frame = now
                last_render = now
            if next_frame > now and not (manual or calibrate):
                self.stop.wait(min(0.008, next_frame - now))
                continue
            if (packet.sequence == last_sequence and not (manual or calibrate)
                    and scene.burst is None and scene.calibration.deadline is None):
                self.stop.wait(0.002)
                continue
            second = 1 / settings.fps
            next_frame = max(next_frame + second, now + second * 0.55)
            if packet.sequence != last_sequence:
                self.vision.submit((epoch, packet.sequence, packet.timestamp, packet.frame, settings))
                last_sequence = packet.sequence
            if calibrate:
                scene.calibrate(now, settings.calibration_delay)

            observation = self.vision.result
            if observation is not None and observation.epoch != epoch:
                observation = None
            old_room = scene.calibration.background
            matte = self.vision.matte
            if matte is not None and matte.epoch != epoch:
                matte = None
            frame, cues = scene.render(packet.frame, now, observation, settings, manual=manual, matte=matte)
            if scene.calibration.background is not old_room and scene.calibration.background is not None:
                self.calibrations.save(calibration_key, scene.calibration.background, scene.calibration.room_mask)
                restored_room = False
            self.virtual.publish(frame)
            self.meet_feed.publish(frame, settings)
            for side, part in cues:
                if side == "calibration" or not self.meet_feed.listeners:
                    self.audio.play(side, part, settings)
                self.meet_feed.play(side, part, settings)
            rendered = monotonic()
            rate = 1.0 / max(rendered - last_render, 0.001)
            average = average * 0.92 + rate * 0.08 if average else min(rate, settings.fps)
            last_render = rendered
            background = ("Room restored" if restored_room else "Room captured")
            if scene.calibration.background is None:
                background = "Room not captured"
            if scene.calibration.deadline is not None:
                background = "Calibrating"
            gesture = scene.gate.status if observation is not None else "Waiting for tracking"
            if observation is not None and observation.pose is None:
                gesture = "Forehead not tracked"
            live_status = ("Room movement paused · waiting for tracking"
                           if settings.live_background and scene.live_room.paused else "")
            status = self.vision.status or self.calibrations.status or scene.message or live_status or self.camera.status
            self.preview = Preview(frame, min(average, settings.fps), scene.teleport.state.value,
                                   gesture, background, status)
