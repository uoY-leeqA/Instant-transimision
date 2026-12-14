"""Preloaded SDL mixer cues. Imported sounds supply the visibility-switch cue."""
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Event, Thread

import numpy as np

from .config import ROOT


def _align_samples(samples, rate):
    """Align a clip's first strong attack, keeping up to 4 ms of its onset."""
    if len(samples) == 0:
        return samples
    magnitudes = np.max(np.abs(samples.astype(np.int32)), axis=1)
    peak = np.max(magnitudes)
    first_attack = np.flatnonzero(magnitudes >= max(40, peak * 0.36))
    offset = max(0, int(first_attack[0]) - round(rate * 0.004)) if first_attack.size else 0
    return np.ascontiguousarray(samples[offset:])


class Audio:
    def __init__(self):
        self.commands = SimpleQueue()
        self.closed = Event()
        self.status = "Loading sound…"
        self.thread = Thread(target=self._run, name="audio", daemon=True)
        self.thread.start()

    def configure(self, sound_paths):
        self.commands.put(("paths", sound_paths))

    def play(self, side, part, settings):
        if settings.sound_enabled:
            self.commands.put(("play", side, part, settings.volume))

    def mute(self):
        self.commands.put(("mute",))

    def close(self):
        self.closed.set()
        self.commands.put(("close",))
        self.thread.join(timeout=2)

    def _run(self):
        try:
            import os
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
            import pygame

            pygame.mixer.init(frequency=48000, size=-16, channels=2, buffer=256, allowedchanges=0)
            try:
                self._mix(pygame)
            finally:
                pygame.mixer.quit()
        except Exception as exc:
            self.status = f"Audio unavailable · {exc}"

    def _mix(self, pygame):
        asset_dir = ROOT / "assets"
        mixer = pygame.mixer
        built_in = {}
        channels = {
            ("out", "lead"): 0, ("in", "lead"): 0,
            ("out", "hit"): 1, ("in", "hit"): 1,
            ("crow_out", "lead"): 0, ("crow_in", "lead"): 0,
            ("crow_out", "hit"): 1, ("crow_in", "hit"): 1,
            ("calibration", "tick"): 2, ("calibration", "final"): 2, ("calibration", "shutter"): 2,
        }
        for side, part in channels:
            try:
                built_in[side, part] = mixer.Sound(str(asset_dir / f"{side}_{part}.wav"))
            except (FileNotFoundError, OSError, pygame.error):
                pass
        missing_defaults = len(built_in) != len(channels)
        try:
            snap = mixer.Sound(str(asset_dir / "transmission_hit.wav"))
        except (FileNotFoundError, OSError, pygame.error):
            pass
        else:
            built_in["out", "hit"] = built_in["in", "hit"] = snap
        sounds = built_in.copy()
        self.status = "Built-in sound file missing. Restore the app’s assets folder." if missing_defaults else ""
        while not self.closed.is_set():
            try:
                message = self.commands.get(timeout=0.15)
            except Empty:
                continue
            if message[0] == "paths":
                warnings = ["Built-in sound file missing. Restore the app’s assets folder."] if missing_defaults else []
                for side, file in zip(("out", "in"), message[1]):
                    key = (side, "hit")
                    custom = None
                    if file:
                        try:
                            decoded = mixer.Sound(str(ROOT / Path(file).expanduser()))
                            pcm = _align_samples(pygame.sndarray.array(decoded), 48000)
                            custom = pygame.sndarray.make_sound(pcm)
                        except (FileNotFoundError, OSError, ValueError, pygame.error):
                            warnings.append(f"{'Disappear' if side == 'out' else 'Reappear'} clip unavailable.")
                    sounds[key] = custom if custom is not None else built_in.get(key)
                    crow_key = (f"crow_{side}", "hit")
                    sounds[crow_key] = custom if custom is not None else built_in.get(crow_key)
                self.status = " ".join(warnings)
            elif message[0] == "play":
                _, side, part, volume = message
                sound = sounds.get((side, part))
                if sound is not None:
                    channel = mixer.Channel(channels[side, part])
                    channel.set_volume(volume)
                    channel.play(sound)
            elif message[0] == "mute":
                mixer.stop()
