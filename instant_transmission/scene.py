"""Maintain calibrated visibility and produce one processed frame at a time."""
import cv2
import numpy as np

from .effects import Burst
from .gesture import GestureGate
from .segmentation import Calibration, conceal
from .state import State, Teleport


class Scene:
    def __init__(self):
        self.calibration = Calibration()
        self.teleport = Teleport()
        self.gate = GestureGate()
        self.burst = None
        self.burst_index = 0
        self.last_observation = -1
        self.last_mask = None
        self.prior_mask = None
        self.mask_time = 0.0
        self.mask_source = None
        self.plate_small = None
        self.plate_source = None
        self.tracking_plate = None
        self.tracking_plate_source = None
        self.message = ""

    def calibrate(self, now, delay):
        if self.teleport.state in (State.IN, State.OUT):
            return
        if self.calibration.deadline is not None:
            if now >= self.calibration.deadline and self.message.startswith("Person detected"):
                self.calibration.force = True
            return
        self.teleport = Teleport()
        self.calibration.begin(now, delay)
        self.gate = GestureGate(armed=False)

    def render(self, frame, now, observation, settings, manual=False):
        cues = []
        new_observation = observation is not None and observation.sequence != self.last_observation
        fresh = observation is not None and now - observation.timestamp < 0.26
        if new_observation:
            self.last_observation = observation.sequence
            mask = self._person_mask(observation)
            if cv2.countNonZero(mask) >= mask.size * 0.004:
                self.prior_mask = self.last_mask if observation.timestamp - self.mask_time < 0.12 else None
                self.last_mask = cv2.resize(mask, frame.shape[1::-1], interpolation=cv2.INTER_LINEAR)
                self.last_mask = cv2.compare(self.last_mask, 128, cv2.CMP_GE)
                self.mask_time = observation.timestamp
                self.mask_source = observation.frame

        calibration_active = self.calibration.deadline is not None
        if calibration_active:
            tick = self.calibration.tick(now)
            if tick is not None:
                cues.append(("calibration", tick))
            previous_plate = self.calibration.background
            self.message = self.calibration.update(now, observation if fresh else None)
            if self.calibration.background is not previous_plate:
                cues.append(("calibration", "shutter"))
        plate = self.calibration.background
        can_trigger = not calibration_active and plate is not None
        signal = False
        if new_observation and fresh:
            signal = self.gate.observe(observation.pose, observation.timestamp, settings.sensitivity,
                                       accept=can_trigger and self.teleport.state in (State.VISIBLE, State.INVISIBLE))
        if (manual or signal) and not calibration_active:
            if plate is None:
                self.message = "Calibrate the empty room before teleporting."
            elif not fresh or self.last_mask is None or now - self.mask_time > 0.20:
                self.message = "Step into view so your silhouette can be detected."
            elif self.teleport.begin(now, settings.duration):
                entering = self.teleport.state == State.IN
                self.burst_index += 1
                self.burst = Burst(self.mask_source, self.last_mask, entering,
                                   Teleport.SWITCH[self.teleport.state], self.burst_index)
                self.message = ""
                cues.append(("in" if entering else "out", "lead"))

        state = self.teleport.state
        progress, hit = self.teleport.advance(now)
        if hit:
            cues.append(("in" if state == State.IN else "out", "hit"))
        visible = (state == State.VISIBLE or (state == State.OUT and not self.teleport.snapped)
                   or (state == State.IN and self.teleport.snapped))
        display = frame
        if not visible:
            display = self._hide(frame, plate, now, observation, fresh) if settings.live_background else plate
        if self.burst is not None:
            if progress < 1:
                display = self.burst.draw(display, progress, self.teleport.snapped, settings)
            else:
                self.burst = None
        return display, cues

    def _person_mask(self, observation):
        mask = observation.mask
        room_mask = self.calibration.room_mask
        plate = self.calibration.background
        if room_mask is None or room_mask.shape != mask.shape or not cv2.countNonZero(room_mask):
            return mask
        size = mask.shape[1::-1]
        if plate is not self.tracking_plate_source:
            self.tracking_plate_source = plate
            self.tracking_plate = cv2.resize(plate, size, interpolation=cv2.INTER_AREA)
        live = cv2.resize(observation.frame, size, interpolation=cv2.INTER_AREA)
        delta = cv2.absdiff(live, self.tracking_plate)
        blue, green, red = cv2.split(delta)
        similar = cv2.compare(cv2.max(cv2.max(blue, green), red), 24, cv2.CMP_LT)
        stationary = cv2.bitwise_and(room_mask, similar)
        clean = cv2.bitwise_and(mask, cv2.bitwise_not(stationary))
        return cv2.morphologyEx(clean, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3)))

    def _hide(self, frame, plate, now, observation, fresh):
        if not fresh:
            return plate
        if self.last_mask is not None and now - self.mask_time < 0.24:
            mask = self.last_mask
            if self.prior_mask is not None:
                mask = cv2.bitwise_or(mask, self.prior_mask)
            # An unsegmented portion of a fast-moving arm can extend a little past
            # the AI matte. Grow it where the clean room and the live image differ.
            reduced_frame = cv2.resize(frame, (320, 180), interpolation=cv2.INTER_AREA)
            if plate is not self.plate_source:
                self.plate_source = plate
                self.plate_small = cv2.resize(plate, (320, 180), interpolation=cv2.INTER_AREA)
            reduced_mask = cv2.resize(mask, (320, 180), interpolation=cv2.INTER_NEAREST)
            near = cv2.dilate(reduced_mask, np.ones((15, 15), np.uint8))
            samples = near[::5, ::5] == 0
            offset = (0, 0, 0, 0)
            if np.count_nonzero(samples) > 100:
                live = reduced_frame[::5, ::5][samples].astype(np.int16)
                empty = self.plate_small[::5, ::5][samples]
                change = np.median(live - empty, axis=0)
                offset = (*map(float, np.clip(np.rint(change), -18, 18)), 0)
            adjusted = cv2.add(self.plate_small, offset)
            diff = cv2.absdiff(reduced_frame, adjusted)
            blue, green, red = cv2.split(diff)
            diff = cv2.max(cv2.max(blue, green), red)
            motion = cv2.bitwise_and(cv2.compare(diff, 34, cv2.CMP_GT), near)
            motion = cv2.morphologyEx(motion, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
            motion = cv2.resize(motion, frame.shape[1::-1], interpolation=cv2.INTER_NEAREST)
            return conceal(frame, plate, cv2.bitwise_or(mask, motion), offset)
        if observation.present:
            return plate
        return frame
