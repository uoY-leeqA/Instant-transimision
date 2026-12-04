"""Save a separate clean plate for each camera and capture geometry."""
from collections import OrderedDict
from pathlib import Path
from queue import SimpleQueue
from tempfile import NamedTemporaryFile
from threading import Thread

import numpy as np

from .config import SETTINGS_DIR


class CalibrationStore:
    def __init__(self, folder=None):
        self.folder = Path(folder or SETTINGS_DIR / "calibrations")
        self.pending = SimpleQueue()
        self.recent = OrderedDict()
        self.status = ""
        self.worker = Thread(target=self._write, daemon=True, name="calibration-writer")
        self.worker.start()

    def path(self, key):
        return self.folder / ("camera-" + "-".join(str(part) for part in key) + ".npz")

    def restore(self, key, shape):
        if key in self.recent:
            room, mask = self.recent[key]
            if room.shape == shape:
                return room, mask
        try:
            with np.load(self.path(key), allow_pickle=False) as data:
                room = data["room"]
                mask = data["mask"]
            if room.shape != shape or room.dtype != np.uint8:
                return None, None
            if mask.ndim != 2 or mask.dtype != np.uint8:
                mask = None
            return room, mask
        except (OSError, KeyError, ValueError, EOFError):
            return None, None

    def save(self, key, room, mask):
        self.recent[key] = (room, mask)
        self.recent.move_to_end(key)
        if len(self.recent) > 4:
            self.recent.popitem(last=False)
        self.pending.put((key, room, mask))

    def close(self):
        self.pending.put(None)
        self.worker.join(timeout=3)

    def _write(self):
        while (entry := self.pending.get()) is not None:
            key, room, mask = entry
            temporary = None
            try:
                self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
                with NamedTemporaryFile(dir=self.folder, delete=False) as output:
                    temporary = Path(output.name)
                    np.savez(output, room=room, mask=mask if mask is not None else np.empty((0, 0), np.uint8))
                temporary.replace(self.path(key))
                self.status = ""
            except (OSError, ValueError):
                self.status = "Room captured, but the calibration could not be saved."
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
