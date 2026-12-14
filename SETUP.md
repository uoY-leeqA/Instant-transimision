# Instant Transmission setup


## Crow dissolve

**Crow dissolve** is the default effect. Calibrate the empty room, then clasp your hands with your fingertips pointing upward just below your nose. Hold the seal until your eyes flash red and the flock scatters. Release the seal, then repeat it to call the flock back. **Space** and **Teleport** also trigger the effect manually. Step into view so the camera can track your silhouette before triggering it.

Under **Effect → Style**, choose **Instant Transmission** for the original forehead gesture and vertical streaks. Adjust **Crow duration** to speed up or slow down the flock. **Keep room movement while invisible** also works with Crow dissolve.

## Install

- **Mac with an Apple M-series chip.** Open the Apple Silicon DMG, drag Instant Transmission into Applications, and launch it there.
- **Mac with an Intel processor.** Follow the same steps with the Intel DMG. Both builds require macOS 13 or later.
- **Windows 10 or 11, 64-bit.** Put the EXE in a folder you own and double-click it. The first launch unpacks the bundled runtime.

Allow camera access when the system asks. In the app, select the camera and point it at the room you plan to use.

## Calibrate once per camera

1. Press **B** or click **Calibrate background**.
2. Step out of frame. Stay out during the five-second countdown and return after the shutter click.
3. Press **Space** to test the effect, or try the two-finger forehead pose.

The app saves the clean room when it captures it. Switch cameras to load that camera’s saved room. If the new camera or a different capture resolution has no saved room, press **B** once to create it. If you move a camera, switch USB devices, or rearrange the room, recalibrate for that view. The room images are stored only on your computer. Turn on **Keep room movement while invisible** in the Effect panel to keep the surrounding room live. Keep the camera fixed so the captured background aligns behind you.

## Use Instant Transmission as your meeting camera

1. Install [OBS Studio](https://obsproject.com/download) and leave it closed. Approve its camera extension if macOS asks.
2. In Instant Transmission, turn on **Meetings → Enable direct virtual camera**.
3. In Meet or Zoom, choose **OBS Virtual Camera** under **Settings → Video**.

You can skip OBS scenes, window capture, and the separate feed window with direct camera mode.

If you want to share the video and the effect sounds together without OBS, click **Open Meet sharing tab** and **Enable effects audio** in Chrome. In Meet, choose **Present now → A tab → Instant Transmission** and enable **Also share tab audio**. The feed appears as a presentation.

## Update the desktop app

The app checks the public **Instant-transimision** GitHub Releases page at launch and periodically. You do not need a GitHub token for this release channel.

When an update is published, the app downloads the package for your platform and checks its SHA-256 digest. With **Install updates when I quit** enabled, it applies the update after you close the app. You can also choose **Quit and install update** to apply it immediately. If the current installation is in a read-only location, open the downloaded installer. macOS checks the replacement app's signature before installation.

## Run the raw Python source

On macOS, install Python 3.11, then run `bash launch-macos.command` from the project folder. On Windows, install 64-bit Python 3.11, then run `launch-windows.bat`. Both scripts set up the Python dependencies.

## Publish a new version

Commit the raw code and this tutorial to the repository. Build the Apple Silicon DMG, Intel DMG, Windows EXE and source ZIP with the same three-part version number, then run `bash packaging/publish_release.sh VERSION /absolute/path/to/artifacts` from the committed repository. The script pushes the commit, uploads all four files to a draft release, and publishes it as latest once the uploads succeed.
