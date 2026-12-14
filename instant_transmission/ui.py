from dataclasses import replace
from pathlib import Path
import platform

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QImage, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QComboBox, QFileDialog, QFormLayout,
    QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton, QScrollArea, QSlider,
    QVBoxLayout, QWidget,
)

from .config import ROOT, Settings, load, save
from .engine import Engine
from .apply_update import schedule
from .updates import VERSION, Updater

STYLE = """
QWidget { background: #191b20; color: #ecebf0; font-size: 13px; }
QFrame#panel { background: #22252b; border: 1px solid #323640; border-radius: 12px; }
QScrollArea { background: transparent; }
QLabel#title { font-size: 27px; font-weight: 700; }
QLabel#heading { font-size: 15px; font-weight: 700; }
QLabel#secondary { color: #adb0bf; }
QLabel#state { color: #ffb587; font-weight: 700; }
QPushButton, QComboBox { min-height: 24px; padding: 5px 10px; border-radius: 6px;
                       border: 1px solid #464b58; background: #2d3039; }
QPushButton:hover, QComboBox:hover { border-color: #f69a5d; }
QPushButton#primary { color: #181413; background: #ff9f68; font-weight: 700; }
QSlider::groove:horizontal { height: 4px; border-radius: 2px; background: #464b58; }
QSlider::handle:horizontal { width: 12px; background: #ff9f68; border-radius: 6px; margin: -4px 0; }
"""


class VideoPreview(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(380, 214)
        self.frame = None
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)

    def set_frame(self, frame):
        if frame is self.frame:
            return
        self.frame = frame
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#101216"))
        frame = self.frame
        if frame is None:
            painter.setPen(QColor("#adb0bf"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Waiting for webcam")
            return
        height, width = frame.shape[:2]
        image = QImage(frame.data, width, height, frame.strides[0], QImage.Format.Format_BGR888)
        target = image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        area = self.rect()
        area.setSize(target)
        area.moveCenter(self.rect().center())
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(area, image)


class Window(QMainWindow):
    def __init__(self, settings, initial_status=""):
        super().__init__()
        self.settings = settings
        self.engine = Engine(settings)
        self.updater = Updater()
        self.manual_update_requested = False
        self.apply_on_exit = False
        self.loading = False
        self.preferences_status = initial_status
        self.refreshers = []
        self.shortcuts = []
        self.setWindowTitle("Instant Transmission")
        self.resize(1160, 740)

        center = QWidget()
        self.setCentralWidget(center)
        layout = QHBoxLayout(center)
        layout.setContentsMargins(19, 19, 19, 19)
        layout.setSpacing(17)

        self.main_column = QWidget()
        main = QVBoxLayout(self.main_column)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(13)
        self.title = QLabel("Instant Transmission", objectName="title")
        main.addWidget(self.title)
        self.feed_window = None
        self.video = VideoPreview()
        main.addWidget(self.video, 1)
        self.details = QLabel()
        self.details.setObjectName("state")
        self.details.setWordWrap(True)
        main.addWidget(self.details)
        self.status = QLabel()
        self.status.setObjectName("secondary")
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(36)
        main.addWidget(self.status)
        self.hint = QLabel("Space  Teleport    B  Calibrate    M  Mute    V  Virtual camera    F  Fullscreen")
        self.hint.setObjectName("secondary")
        self.hint.setWordWrap(True)
        main.addWidget(self.hint)
        layout.addWidget(self.main_column, 1)

        self.panel = QFrame(objectName="panel")
        self.panel.setMinimumWidth(307)
        self.panel.setMaximumWidth(335)
        panel_layout = QVBoxLayout(self.panel)
        panel_layout.setContentsMargins(11, 11, 11, 11)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        controls = QWidget()
        self.controls = QVBoxLayout(controls)
        self.controls.setContentsMargins(3, 3, 3, 3)
        self.controls.setSpacing(10)
        scroll.setWidget(controls)
        panel_layout.addWidget(scroll)
        layout.addWidget(self.panel)

        live = self._section("Webcam")
        cameras = [(f"Camera {n}", n) for n in range(8)]
        if settings.camera_index >= len(cameras):
            cameras.append((f"Camera {settings.camera_index}", settings.camera_index))
        self._choice(live, "Input", "camera_index", cameras)
        self._choice(live, "Resolution", "resolution", [("1280 × 720", "720p"), ("1920 × 1080", "1080p")])
        self._choice(live, "Target FPS", "fps", [("30", 30), ("60", 60)])
        if platform.system() == "Windows":
            self._choice(live, "Virtual driver", "virtual_backend", [("OBS", "obs"), ("Unity Capture", "unitycapture")])
        self._action("Calibrate background", lambda: self.engine.send("calibrate"))
        self._action("Teleport", lambda: self.engine.send("manual"), primary=True)

        self.controls.addWidget(QLabel("Meetings", objectName="heading"))
        self.virtual = QCheckBox("Enable direct virtual camera")
        self.virtual.toggled.connect(lambda on: self.engine.send("virtual", on))
        self.controls.addWidget(self.virtual)
        self.meeting_status = QLabel("Virtual camera off", objectName="secondary")
        self.meeting_status.setWordWrap(True)
        self.controls.addWidget(self.meeting_status)
        self.meet_button = self._action("Open Meet sharing tab", self._toggle_meet_feed)
        self._action("Meet and Zoom setup…", self._meeting_setup)

        effect = self._section("Effect")
        self._slider(effect, "Gesture sensitivity", "sensitivity", 0, 100, 100, "%")
        self._choice(effect, "Style", "effect_style",
                     [("Crow dissolve", "crows"), ("Instant Transmission", "transmission")])
        self._slider(effect, "Crow duration", "crow_duration", 160, 460, 100, " s", suffix_scale=100)
        self._slider(effect, "Transmission duration", "duration", 120, 700, 1000, " ms")
        self._slider(effect, "Outline width", "thickness", 1, 6, 1, " px")
        color = QPushButton()
        color.clicked.connect(self._pick_color)
        effect.addRow("Outline color", color)
        self.refreshers.append(lambda: self._show_color(color))
        self._slider(effect, "Glow", "glow", 0, 150, 100, "%")
        self._slider(effect, "Distortion", "distortion", 0, 200, 100, "%")
        live_room = QCheckBox("Keep room movement while invisible")
        live_room.setToolTip("Keep the room live and replace the tracked person with the calibrated room image.")
        live_room.toggled.connect(lambda on: self._change(live_background=on))
        self.refreshers.append(lambda: live_room.setChecked(self.settings.live_background))
        effect.addRow(live_room)

        sound = self._section("Sound")
        self.sound_switch = QCheckBox("Play sound effects")
        self.sound_switch.toggled.connect(lambda on: self._change(sound_enabled=on))
        self.refreshers.append(lambda: self.sound_switch.setChecked(self.settings.sound_enabled))
        sound.addRow(self.sound_switch)
        self._slider(sound, "Volume", "volume", 0, 100, 100, "%")
        self._sound_picker(sound, "Disappear clip", "out_sound")
        self._sound_picker(sound, "Reappear clip", "in_sound")
        updates = self._section("Updates")
        self.update_status = QLabel(f"Version {VERSION}", objectName="secondary")
        self.update_status.setWordWrap(True)
        updates.addRow(self.update_status)
        update_switch = QCheckBox("Install updates when I quit")
        update_switch.toggled.connect(lambda on: self._change(auto_update=on))
        self.refreshers.append(lambda: update_switch.setChecked(self.settings.auto_update))
        updates.addRow(update_switch)
        self.check_update_button = self._action("Check for updates", self._manual_update_check)
        self._action("Private update access…", self._update_access)
        self.install_button = self._action("Quit and install update", self._install_update)
        self.install_button.setVisible(False)
        self._action("Reset settings", self._reset)
        self.controls.addStretch(1)

        for key, action in (
            ("Space", lambda: self.engine.send("manual")), ("B", lambda: self.engine.send("calibrate")),
            ("M", self.sound_switch.toggle), ("V", self.virtual.toggle), ("F", self._fullscreen),
            ("Escape", self.close),
        ):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(action)
            self.shortcuts.append(shortcut)
        self._refresh()
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._update)
        self.timer.start(15)
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.timeout.connect(self._save)
        self.update_timer = QTimer(self)
        self.update_timer.timeout.connect(self._check_updates)
        self.update_timer.start(6 * 60 * 60 * 1000)
        QTimer.singleShot(1800, self._check_updates)

    def _section(self, text):
        self.controls.addWidget(QLabel(text, objectName="heading"))
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setVerticalSpacing(6)
        self.controls.addLayout(form)
        return form

    def _action(self, text, callback, primary=False):
        button = QPushButton(text)
        if primary:
            button.setObjectName("primary")
        button.clicked.connect(callback)
        self.controls.addWidget(button)
        return button

    def _choice(self, form, label, key, choices):
        box = QComboBox()
        for title, value in choices:
            box.addItem(title, value)
        form.addRow(label, box)
        box.currentIndexChanged.connect(lambda _: self._change(**{key: box.currentData()}))
        self.refreshers.append(lambda: box.setCurrentIndex(box.findData(getattr(self.settings, key))))

    def _slider(self, form, label, key, minimum, maximum, scale, suffix, suffix_scale=1):
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(minimum, maximum)
        value = QLabel()
        value.setMinimumWidth(43)
        value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row = QHBoxLayout()
        row.addWidget(slider, 1)
        row.addWidget(value)
        form.addRow(label, row)

        def move(raw):
            value.setText(f"{raw / suffix_scale:g}{suffix}")
            self._change(**{key: raw if scale == 1 else raw / scale})

        def refresh():
            raw = round(getattr(self.settings, key) * scale)
            slider.setValue(raw)
            value.setText(f"{raw / suffix_scale:g}{suffix}")

        slider.valueChanged.connect(move)
        self.refreshers.append(refresh)

    def _sound_picker(self, form, label, key):
        row = QHBoxLayout()
        button = QPushButton("Import…")
        clear = QPushButton("↺")
        clear.setToolTip("Use the built-in sound")
        clear.setAccessibleName(f"Reset {label}")

        def pick():
            path, _ = QFileDialog.getOpenFileName(self, label, "", "Sound (*.wav *.mp3 *.WAV *.MP3)")
            if path:
                self._change(**{key: path})
                self._refresh()

        def reset_sound():
            self._change(**{key: ""})
            self._refresh()

        def refresh():
            path = getattr(self.settings, key)
            name = Path(path).name
            button.setText((name[:14] + "…" if len(name) > 15 else name) if path else "Import…")
            button.setToolTip(path or "Choose a WAV or MP3 file")
            clear.setEnabled(bool(path))

        button.clicked.connect(pick)
        clear.clicked.connect(reset_sound)
        row.addWidget(button, 1)
        row.addWidget(clear)
        form.addRow(label, row)
        self.refreshers.append(refresh)

    def _pick_color(self):
        color = QColorDialog.getColor(QColor(self.settings.outline_color), self, "Outline color")
        if color.isValid():
            self._change(outline_color=color.name().upper())
            self._refresh()

    def _show_color(self, button):
        color = QColor(self.settings.outline_color)
        text = "#161719" if color.lightnessF() > 0.55 else "#f4f2f7"
        button.setStyleSheet(f"background: {color.name()}; color: {text}")
        button.setText(self.settings.outline_color)

    def _refresh(self):
        self.loading = True
        try:
            for refresh in self.refreshers:
                refresh()
        finally:
            self.loading = False

    def _change(self, **changes):
        if self.loading:
            return
        self.settings = replace(self.settings, **changes)
        self.engine.send("settings", self.settings)
        if "camera_index" in changes:
            self.save_timer.stop()
            self._save()
        else:
            self.save_timer.start(300)

    def _reset(self):
        try:
            self.settings = load(use_preferences=False)
        except (ValueError, OSError):
            self.settings = Settings()
        self.virtual.setChecked(False)
        self.engine.send("settings", self.settings)
        self._refresh()
        self._save()

    def _check_updates(self):
        if self.settings.auto_update:
            self.updater.check()

    def _manual_update_check(self):
        self.manual_update_requested = True
        self.updater.check()
        self._refresh_update_status()

    def _refresh_update_status(self):
        message = self.updater.message
        self.update_status.setText(f"Version {VERSION} · {message}")
        self.install_button.setVisible(self.updater.available is not None)
        if self.updater.busy:
            button_text = "Downloading update…" if message.startswith("Downloading") else "Checking for updates…"
        else:
            button_text = "Check for updates"
        if self.check_update_button.text() != button_text:
            self.check_update_button.setText(button_text)
        if self.manual_update_requested and not self.updater.busy:
            self.manual_update_requested = False
            box = QMessageBox(QMessageBox.Icon.Information, "Instant Transmission updates", message,
                              QMessageBox.StandardButton.Ok, self)
            box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self.update_result = box
            box.open()

    def _update_access(self):
        token, accepted = QInputDialog.getText(
            self, "Private GitHub updates", "Repository Contents (read-only) token",
            QLineEdit.EchoMode.Password,
        )
        if accepted:
            self.updater.set_token(token.strip())
            self.updater.check()

    def _install_update(self):
        self.apply_on_exit = True
        self.close()

    def _save(self):
        try:
            save(self.settings)
            self.preferences_status = ""
        except OSError as exc:
            self.preferences_status = f"Settings could not be saved · {exc}"

    def _toggle_meet_feed(self):
        feed = self.engine.meet_feed
        if feed.url:
            feed.close()
            self.meet_button.setText("Open Meet sharing tab")
            return
        try:
            url = feed.start()
        except OSError as exc:
            QMessageBox.warning(self, "Meet sharing tab", str(exc))
            return
        QApplication.clipboard().setText(url)
        QDesktopServices.openUrl(QUrl(url))
        self.meet_button.setText("Stop Meet sharing tab")
        QMessageBox.information(self, "Share video and effects",
                                "In Chrome, open the copied link if it opened in another browser. "
                                "Click Enable effects audio. In Meet, choose Present now, then A tab, "
                                "select Instant Transmission and enable Also share tab audio.")

    def _meeting_setup(self):
        dialog = QMessageBox(self)
        dialog.setWindowTitle("Meet and Zoom setup")
        dialog.setText("Direct output or OBS window capture")
        if platform.system() == "Darwin":
            capture = "macOS Screen Capture → Window Capture"
            direct = ("Install OBS Studio and leave it closed. "
                      "Approve the OBS camera extension in macOS if prompted.")
        else:
            capture = "Window Capture"
            direct = "Install OBS with its virtual camera driver. Leave OBS virtual output stopped."
        dialog.setInformativeText(
            f"Direct: {direct} Enable direct virtual camera here, then select OBS Virtual Camera "
            "in Meet or Zoom. Restart the browser or Zoom if the camera list is stale.\n\n"
            f"OBS fallback: Open the video-only feed below. In OBS, add {capture}, "
            "select Instant Transmission Feed, then start OBS Virtual Camera inside OBS. "
            "Select OBS Virtual Camera in Meet or Zoom."
        )
        feed_button = dialog.addButton("Open OBS feed window", QMessageBox.ButtonRole.ActionRole)
        dialog.addButton(QMessageBox.StandardButton.Close)
        dialog.exec()
        if dialog.clickedButton() == feed_button:
            self._open_feed()

    def _open_feed(self):
        self.virtual.setChecked(False)
        if self.feed_window is None:
            self.feed_window = VideoPreview()
            self.feed_window.setWindowTitle("Instant Transmission Feed")
            self.feed_window.setFixedSize(960, 540)
        self.feed_window.set_frame(self.engine.preview.frame)
        self.feed_window.show()
        self.feed_window.raise_()

    def _fullscreen(self):
        entering = not self.isFullScreen()
        for widget in (self.panel, self.title, self.status, self.hint, self.details):
            widget.setVisible(not entering)
        if entering:
            self.showFullScreen()
        else:
            self.showNormal()

    def _update(self):
        preview = self.engine.preview
        self._refresh_update_status()
        self.video.set_frame(preview.frame)
        if self.feed_window is not None and self.feed_window.isVisible():
            self.feed_window.set_frame(preview.frame)
        meeting = self.engine.virtual.status
        if not self.virtual.isChecked():
            meeting = ("OBS feed window open" if self.feed_window is not None and self.feed_window.isVisible()
                       else "Virtual camera off")
        if self.engine.meet_feed.url:
            meeting = "Meet sharing tab active"
        self.meeting_status.setText(meeting or "Starting virtual camera…")
        values = [preview.state, preview.background, f"Gesture · {preview.gesture}" if preview.gesture else "",
                  f"{preview.fps:.0f} fps"]
        self.details.setText("   |   ".join(item for item in values if item))
        messages = [preview.status if preview.status != preview.background else "",
                    self.engine.audio.status, self.preferences_status]
        self.status.setText("\n".join(message for message in messages if message))

    def closeEvent(self, event):
        if self.updater.available and (self.apply_on_exit or self.settings.auto_update):
            try:
                prepared = schedule(self.updater.available)
            except OSError:
                prepared = False
            if not prepared:
                QMessageBox.information(self, "Update downloaded",
                                        "Open the downloaded installer to apply the update.")
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.updater.available[1])))
        self.timer.stop()
        if self.save_timer.isActive():
            self._save()
        if self.feed_window is not None:
            self.feed_window.close()
        self.engine.close()
        event.accept()


def main():
    import os

    # OpenCV's Linux wheel can set this to its own Qt 5 plugin path.
    if "/cv2/" in os.environ.get("QT_QPA_PLATFORM_PLUGIN_PATH", ""):
        os.environ.pop("QT_QPA_PLATFORM_PLUGIN_PATH")
    application = QApplication([])
    application.setApplicationName("Instant Transmission")
    application.setWindowIcon(QIcon(str(ROOT / "assets" / "instant-transmission.png")))
    application.setStyleSheet(STYLE)
    initial_status = ""
    try:
        settings = load()
    except (ValueError, OSError) as exc:
        settings = Settings()
        initial_status = f"Using default settings · {exc}"
    window = Window(settings, initial_status)
    window.show()
    return application.exec()
