from enum import Enum


class State(Enum):
    VISIBLE = "Visible"
    OUT = "Teleporting out"
    INVISIBLE = "Invisible"
    IN = "Teleporting in"


class Teleport:
    # Both bursts reach the visibility switch within about 35–50 ms at defaults.
    SWITCH = {State.OUT: 0.19, State.IN: 0.18}

    def __init__(self):
        self.state = State.VISIBLE
        self.start = 0.0
        self.duration = 0.24
        self.snapped = False

    def begin(self, now, duration, switch=None):
        if self.state not in (State.VISIBLE, State.INVISIBLE):
            return False
        self.state = State.OUT if self.state == State.VISIBLE else State.IN
        self.start, self.duration, self.snapped = now, duration, False
        self.snap_at = self.SWITCH[self.state] if switch is None else switch
        return True

    def advance(self, now):
        if self.state not in self.SWITCH:
            return 0.0, False
        progress = min(1.0, max(0.0, (now - self.start) / self.duration))
        just_snapped = not self.snapped and progress >= self.snap_at
        self.snapped = self.snapped or just_snapped
        if progress >= 1.0:
            self.state = State.INVISIBLE if self.state == State.OUT else State.VISIBLE
        return progress, just_snapped
