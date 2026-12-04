# Instant Transmission setup

## Install

- **Mac with an Apple M-series chip.** Open the Apple Silicon DMG, drag Instant Transmission into Applications, and launch it there.
- **Mac with an Intel processor.** Follow the same steps with the Intel DMG. Both builds require macOS 13 or later.
- **Windows 10 or 11, 64-bit.** Put the EXE in a folder you own and double-click it. The first launch unpacks the bundled runtime.

Allow camera access when the system asks. In the app, select the camera and point it at the room you plan to use.

## Calibrate once per camera

1. Press **B** or click **Calibrate background**.
2. Step out of frame. Stay out during the five-second countdown and return after the shutter click.
3. Press **Space** to test the effect, or try the two-finger forehead pose.

The app saves the clean room when it captures it. Switch cameras to load that camera’s saved room. If the new camera or a different capture resolution has no saved room, press **B** once to create it. If you move a camera, switch USB devices, or rearrange the room, recalibrate for that view. The room images are stored only on your computer.

## Share in Meet

Click **Open Meet sharing tab**, then open that tab in Chrome and click **Enable effects audio**. In your meeting, choose **Present now → A tab → Instant Transmission** and enable **Also share tab audio**. This shares the effect as a presentation with audio, with no OBS or speaker playback into your mic required.

## Update the desktop app

The app checks GitHub Releases at launch and periodically. If the repository is private, create a fine-grained GitHub personal access token for **Instant-transimision**, with **Contents: Read-only**. Enter it under **Updates → Private update access** in the app. Keep the token private.

When an update is published, the app downloads the package for your platform and checks its SHA-256 digest. With **Install updates when I quit** enabled, it applies the update after you close the app. You can also choose **Quit and install update** to apply it immediately. If the current installation is in a read-only location, open the downloaded installer. macOS checks the replacement app's signature before installation.

## Run the raw Python source

On macOS, install Python 3.11, then run `bash launch-macos.command` from the project folder. On Windows, install 64-bit Python 3.11, then run `launch-windows.bat`. Both scripts set up the Python dependencies.

## Publish a new version

Commit the raw code and this tutorial to the private repository. Build the Apple Silicon DMG, Intel DMG, Windows EXE and source ZIP with the same three-part version number, then run `bash packaging/publish_release.sh VERSION /absolute/path/to/artifacts` from the committed repository. The script pushes the commit, uploads all four files to a draft release, and publishes it as latest once the uploads succeed.
