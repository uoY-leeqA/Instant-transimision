# Instant Transmission

[Setup tutorial](SETUP.md)

A local Python webcam app that uses Goku’s two-finger forehead gesture to disappear and reappear. It runs hand tracking, face tracking and person segmentation on the original camera feed, including while the processed feed shows the empty room.

The supplied screen recording shows thin vertical light and dark streaks entering just before the visibility change. The body switches within a few source frames, and the lines and silhouette linger for roughly two tenths of a second. The default animation uses a 240 ms burst, with the switch scheduled about 43–46 ms after the first frame. Video output rounds that timing to the next rendered frame. The supplied recording contained no audio stream. Four original WAV files provide distinct rising leads and short synthesized snap cues for departure and arrival.

## Open the desktop release

- **macOS 13 or newer.** Pick the Apple Silicon build if About This Mac shows an Apple M-series chip. Pick the Intel build if it shows an Intel processor. Extract the ZIP, then open **Instant Transmission.app** and grant camera access.
- **Windows 10 or 11, 64-bit x86.** Open **Instant-Transmission-Windows.exe**. The first launch unpacks the included runtime to your local app cache and can take a short while.

Both desktop releases contain Python, the tracking models, the UI and their dependencies. OBS Studio is a separate installation if you want to send the processed video to a call. The Mac builds are signed ad hoc. Your operating system may ask you to approve the app. First try the preview and manual teleport in the app, then set up OBS.

## Install from source on macOS

Use **CPython 3.11** from [python.org](https://www.python.org/downloads/). Use native ARM64 Python on Apple Silicon and x86-64 Python on Intel. Use macOS 13 or newer with the pinned OpenCV wheel and OBS camera-extension setup below.

1. Extract the ZIP and open Terminal in the extracted project folder.
2. Run `bash launch-macos.command`. The first run downloads dependencies into a local virtual environment.
3. Allow camera access when prompted. If the prompt was dismissed, check **System Settings → Privacy & Security → Camera** for Terminal or the app you used to launch Python, then restart the app.

If you prefer manual setup:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run.py
```

## Install from source on Windows

Install **64-bit CPython 3.11** from [python.org](https://www.python.org/downloads/windows/) with the Python Launcher. Extract the ZIP, then run **launch-windows.bat**. The first run installs the packages in a local virtual environment. If Windows blocks camera access, check **Settings → Privacy & security → Camera** and enable camera access for desktop apps.

Manual setup in Command Prompt or PowerShell:

```text
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe run.py
```

## Use the effect

1. Pick the physical camera input and set the resolution and frame rate. **Camera 0** is usually the default input.
2. Click **Calibrate background** or press **B**. Leave the frame during the five-second countdown. You’ll hear a tick each second and a shutter click when the room is captured. Stay out until you hear the click or see **Room captured**. The app averages five frames after tracking reports an empty room. If an object triggers the person detector, press **B** again while the room is empty to accept the shot. Keep the camera fixed after calibration.
3. Come back into frame. Tuck your ring finger, pinky and thumb. Touch or hover your straight index and middle fingers together at the brow or temple. Hold for a fraction of a second. At a distance, face the webcam and keep both fingertips visible. Tracking uses a zoomed crop at camera resolution when the pose is small.
4. Lower your hand briefly to rearm, then repeat the pose to reappear. **Space** triggers the same animation manually after calibration and body detection.
5. Changes to camera, resolution or target frame rate reopen the physical capture device. The app restores any saved calibration for the new camera and capture geometry. Press **B** if the camera has moved or if there is no saved room yet.

| Key | Action |
| --- | --- |
| Space | Test teleportation |
| B | Calibrate the empty room |
| M | Toggle sound |
| V | Toggle virtual camera |
| F | Toggle fullscreen preview |
| Esc | Exit |

By default, the invisible phase shows the captured room frame so shadows and lighting changes cannot reveal a silhouette. Switch on **Keep room movement while invisible** if you prefer live masked video and accept that shadows may show. The Effect panel also controls gesture sensitivity, duration, outline width, outline color, glow and distortion. Lower sensitivity makes the pose checks stricter and the hold longer. Set distortion to zero to isolate the outline. The Sound panel controls volume and separate WAV or MP3 files for departure and arrival. Importing a file replaces that direction’s snap cue. The app preloads it and trims to within roughly 4 ms of its first strong attack. The synthesized lead plays at animation onset, and the snap is queued alongside the visibility-switch frame. Actual playback timing also depends on your audio device, display and virtual camera. Regenerate the built-in sounds with `python generate_sounds.py`.

Settings are saved locally in `settings.local.json`. The Reset settings button restores `config.json` and disables the active virtual camera. Live webcam frames stay in memory. The captured empty room and mask are saved locally per camera and capture geometry.

## Present in Google Meet without OBS

1. Click **Open Meet sharing tab** in Instant Transmission. If it opens in another browser, paste the copied link into Chrome.
2. In the feed tab, click **Enable effects audio**.
3. After joining Meet, choose **Present now → A tab**. Select the Instant Transmission tab and enable **Also share tab audio**. Keep the tab and the main Instant Transmission app running.
4. To stop sending the feed, stop presenting in Meet and click **Stop Meet sharing tab** in the app.

The meeting receives this feed as a presentation. The teleportation sounds travel with the tab audio without relying on sound reaching your microphone. The tab is served on your own computer. A system-wide native camera still needs a macOS camera system extension. [Google Meet tab sharing](https://support.google.com/meet/answer/9308856)

## Virtual webcam

### macOS with OBS

1. Install [OBS Studio 30 or newer](https://obsproject.com/download), choosing the correct Intel or Apple Silicon installer.
2. Open OBS, click **Start Virtual Camera** once, approve the camera extension if macOS asks, then stop the virtual camera and quit OBS. On macOS 13 or 14 check **Privacy & Security** for the extension prompt. On macOS 15 or later look under **General → Login Items & Extensions → Camera Extensions**. [OBS virtual camera troubleshooting](https://obsproject.com/kb/virtual-camera-troubleshooting)
3. Start Instant Transmission and enable **Enable direct virtual camera** in the Meetings section. The status line shows the device name when it starts sending.
4. Select **OBS Virtual Camera** as the camera in your call app. If the device list was already open, restart the app or browser.

### Use OBS Studio to publish the feed

If direct output fails, choose **Meet and Zoom setup → Open OBS feed window**. In OBS add a window source and select **Instant Transmission Feed**. On macOS use **macOS Screen Capture** with **Window Capture**, and allow OBS to record the screen if prompted. On Windows use **Window Capture**. Fit the source to the OBS canvas, start **Virtual Camera** in OBS, then select **OBS Virtual Camera** in Meet or Zoom. Keep the feed window open. [OBS macOS window capture instructions](https://obsproject.com/kb/macos-screen-capture-source)

### Windows with OBS or Unity Capture

Install [OBS Studio](https://obsproject.com/download) and use the **OBS** backend in the app. If the driver is missing, follow the [OBS driver installation steps](https://obsproject.com/kb/virtual-camera-troubleshooting). Leave OBS virtual output stopped while this app publishes to it.

If you want to mix the effect with OBS scenes and publish from OBS, install [Unity Capture](https://github.com/schellingb/UnityCapture) and choose **Unity Capture** in Instant Transmission. In OBS, add it as a **Video Capture Device**, then start OBS Virtual Camera and choose **OBS Virtual Camera** in the call app. This uses two separate devices. The OBS backend provides one virtual camera instance on both platforms. On macOS, OBS can consume the Python feed as a source while OBS virtual output is off, or capture the app’s fullscreen preview and use OBS as the only publisher. [PyVirtualCam driver notes](https://pypi.org/project/pyvirtualcam/)

| Destination | Where to select the processed camera |
| --- | --- |
| Microsoft Teams | Settings → Devices → Camera |
| Zoom | Settings → Video → Camera |
| Google Meet | Settings → Video → Camera. Allow the site to use cameras when asked. |
| Discord | User Settings → Voice & Video → Camera |
| OBS Studio | Sources → Add → Video Capture Device |

The virtual camera carries video. The sound cues play through your system output. To send the cue to call participants, route system audio through a loopback such as [BlackHole](https://existential.audio/blackhole/) on macOS or [VB-CABLE](https://vb-audio.com/Cable/) on Windows. Select the loopback as the call’s mic input, or mix it with your real mic in the audio routing app if you need both. Call audio processing can suppress short effects, and the call may add separate audio and video delays.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Black preview or webcam unavailable | Close other apps using the physical camera, check camera permission and try another camera index. An unplugged camera is retried. The empty-room calibration is cleared after reconnection. |
| Delayed or missing pose | Use even front lighting and keep the complete hand, forehead and upper body in frame. Hold the pose beside the brow with the two tips together, then release. Raise Gesture sensitivity if the default feels strict. |
| Person edges or old objects show through | Recalibrate with a fixed camera and consistent exposure. Avoid movement across the silhouette while invisible. Use the default captured-room mode to hide broad shadows. If an old shadow appears in the captured room frame, recalibrate and stay out until the shutter sounds. |
| Low frame rate | Start at 720p/30 fps. Actual capture speed depends on the camera and negotiated mode. Lower `tracking_width` in `config.json` for less inference work or raise it for more detail. Current settings override defaults if the same property exists in `settings.local.json`. |
| Virtual device missing or busy | Verify the driver, stop OBS virtual output, switch off Python virtual output and switch it back on, and restart the receiving app. Select the physical camera as this app’s input and the virtual camera as the receiver’s input. |
| Missing or silent sound | Check system output, the app's sound toggle and volume. Missing custom clips fall back to the corresponding built-in cue. Some Bluetooth paths add enough latency to hear the snap late. Test with wired or built-in audio. |
| Python installation fails | Check that `python3.11` (Mac) or `py -3.11` (Windows) points to the native architecture. If you originally created the project environment with a different interpreter, rename `.venv` and rerun the launcher. |

## Implementation and verification

The compositor uses a monotonic clock and four states. Camera capture, MediaPipe inference, audio playback and virtual output run on separate workers. The inference queue keeps the latest frame so slow detection does not build up latency. The app uses native optimized OpenCV and MediaPipe CPU inference. The target modes are 720p or 1080p at 30 or 60 fps. The preview reports the actual composition rate, and the publisher repeats the latest available frame as needed to maintain the configured output cadence.

Run `python -m unittest discover -s tests -v` to verify calibration, silhouette compositing, cue alignment, the four-state timeline and gesture rearming. Cropped frames from the supplied screen recording exercised the full calibration, gesture and rendering loop on Linux, including mirrored gestures and repeated teleports. The offline run averaged about 29.5 fps at 720p with a 30 fps target and 55.4 fps at 1080p with a 60 fps target. The Qt preview, missing-device handling and WAV/MP3 decoding were also exercised. The ZIP contains code, audio assets and tests. Physical capture, extension registration, remote call playback and device-level audio sync require testing on the destination machine.
