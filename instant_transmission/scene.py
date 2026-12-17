"""Maintain calibrated visibility and produce one processed frame at a time."""
import cv2

from .crows import CrowBurst
from .effects import Burst
from .gesture import GestureGate
from .segmentation import Calibration, LiveRoom
from .state import State, Teleport


class Scene:
    def __init__(self):
        self.calibration = Calibration()
        self.teleport = Teleport()
        self.gate = GestureGate()
        self.burst = None
        self.burst_index = 0
        self.last_observation = -1
        self.last_effect = "crows"
        self.subject_sequence = -1
        self.crow_transition = False
        self.last_mask = None
        self.mask_time = 0.0
        self.mask_source = None
        self.live_room = LiveRoom()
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

    def render(self, frame, now, observation, settings, manual=False, matte=None):
        cues = []
        new_observation = observation is not None and observation.sequence != self.last_observation
        fresh = observation is not None and now - observation.timestamp < 0.26
        if new_observation:
            self.last_observation = observation.sequence
        subject = matte if matte is not None else observation
        new_subject = (subject is not None and subject.sequence > self.subject_sequence
                       and now - subject.timestamp <= 0.20)
        if new_subject:
            self.subject_sequence = subject.sequence
            mask = self._person_mask(subject)
            new_subject = cv2.countNonZero(mask) >= mask.size * 0.004
            if new_subject:
                self.last_mask = mask
                self.mask_time = subject.timestamp
                self.mask_source = subject.frame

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
        effect = None
        if new_observation and fresh:
            effect = self.gate.observe(observation.pose, observation.timestamp, settings.sensitivity,
                                       accept=can_trigger and self.teleport.state in (State.VISIBLE, State.INVISIBLE))
        crows = (effect or self.last_effect) == "crows"
        eyes = observation.eyes if fresh else ()
        entering = self.teleport.state == State.INVISIBLE
        duration = settings.crow_duration if crows else settings.duration
        split = (0.68 if entering else 0.32) if crows else None
        started = False
        if (manual or effect) and not calibration_active:
            if plate is None:
                self.message = "Calibrate the empty room before teleporting."
            elif self.last_mask is None or now - self.mask_time > 0.20:
                self.message = "Step into view so your silhouette can be detected."
            elif self.teleport.begin(now, duration, split):
                started = True
                self.last_effect = "crows" if crows else "transmission"
                self.crow_transition = crows
                self.burst_index += 1
                full_mask = self._full_mask(frame)
                if crows:
                    self.burst = CrowBurst(self.mask_source, full_mask, plate, entering, self.burst_index,
                                          eyes)
                else:
                    self.burst = Burst(self.mask_source, full_mask, entering,
                                       self.teleport.snap_at, self.burst_index)
                self.message = ""
                cues.append((("crow_" if crows else "") + ("in" if entering else "out"), "lead"))

        state = self.teleport.state
        progress, hit = self.teleport.advance(now)
        if hit:
            cues.append((("crow_" if self.crow_transition else "") + ("in" if state == State.IN else "out"), "hit"))
        visible = (state == State.VISIBLE or (state == State.OUT and not self.teleport.snapped)
                   or (state == State.IN and self.teleport.snapped))
        display = frame
        if plate is not None and self.live_room.plate is not plate:
            self.live_room.set_plate(plate)
        if not visible:
            if settings.live_background:
                if self.live_room.sequence is None and self.last_mask is not None:
                    self.live_room.observe(self.last_mask, -1, self.mask_time)
                person = matte if matte is not None else observation
                if person is not None and person.sequence != self.live_room.sequence:
                    self.live_room.observe(self._person_mask(person), person.sequence, person.timestamp)
                display = self.live_room.render(frame, now, empty_confirmed=fresh and not observation.present)
            else:
                display = plate
        elif self.live_room.sequence is not None:
            self.live_room.reset_tracking()
        if self.burst is not None:
            if progress < 1:
                if state == State.IN and self.crow_transition and not started:
                    if new_subject:
                        self.burst.retarget(self.mask_source, self._full_mask(frame))
                    self.burst.eyes = eyes
                display = self.burst.draw(display, progress, self.teleport.snapped, settings)
            else:
                self.burst = None
        return display, cues

    def _full_mask(self, frame):
        full = cv2.resize(self.last_mask, frame.shape[1::-1], interpolation=cv2.INTER_LINEAR)
        return cv2.compare(full, 128, cv2.CMP_GE)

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
