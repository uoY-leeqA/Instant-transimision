"""Build an offline desktop release from a CPython runtime, wheels and a compiled launcher."""
import argparse
import hashlib
from pathlib import Path
import plistlib
import shutil
import stat
import struct
import subprocess
import tarfile
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

SOURCE = Path(__file__).resolve().parents[1]
VERSION = "1.3.0"
APP = "Instant Transmission"


def install_python(runtime, archive):
    if archive.suffix == ".zip":
        with ZipFile(archive) as bundle:
            bundle.extractall(runtime)
        (runtime / "python311._pth").write_text(
            "python311.zip\n.\n..\\packages\nimport site\n", encoding="ascii"
        )
        return
    with tarfile.open(archive, "r:gz") as bundle:
        bundle.extractall(runtime.parent, filter="data")
    (runtime.parent / "python").rename(runtime)


def install_wheels(destination, wheels):
    for path in sorted(wheels.glob("*.whl")):
        with ZipFile(path) as wheel:
            for info in wheel.infolist():
                # Binary wheels place their imports and native libraries at the wheel root.
                # CLI entry-point scripts under *.data are unused by the desktop app.
                if ".data/" in info.filename.split("/", 1)[0] + "/":
                    continue
                target = Path(wheel.extract(info, destination))
                mode = info.external_attr >> 16
                if mode and not info.is_dir():
                    target.chmod(stat.S_IMODE(mode) | stat.S_IWUSR)


def project_files(destination):
    destination.mkdir()
    for name in ("README.md", "SETUP.md", "config.json", "run.py", "requirements.txt"):
        shutil.copyfile(SOURCE / name, destination / name)
    for name in ("assets", "instant_transmission"):
        shutil.copytree(SOURCE / name, destination / name, ignore=shutil.ignore_patterns("__pycache__"))


def write_zip(destination, root):
    with ZipFile(destination, "w", ZIP_DEFLATED, compresslevel=3) as archive:
        for path in sorted(root.rglob("*")):
            name = path.relative_to(root).as_posix()
            if path.is_symlink():
                info = ZipInfo(name)
                info.create_system = 3
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(info, str(path.readlink()))
            else:
                archive.write(path, name)


def build(settings):
    launcher = settings.launcher.resolve()
    destination = settings.destination.resolve()
    with tempfile.TemporaryDirectory(prefix="instant-release-") as scratch:
        root = Path(scratch)
        if settings.target == "windows":
            resources = root / "payload"
            resources.mkdir()
        else:
            contents = root / f"{APP}.app" / "Contents"
            executables = contents / "MacOS"
            executables.mkdir(parents=True)
            bundle_launcher = executables / "InstantTransmission"
            shutil.copy2(launcher, bundle_launcher)
            bundle_launcher.chmod(0o755)
            (contents / "Info.plist").write_bytes(plistlib.dumps({
                "CFBundleExecutable": "InstantTransmission",
                "CFBundleIdentifier": "app.instanttransmission.webcam",
                "CFBundleName": APP,
                "CFBundleDisplayName": APP,
                "CFBundlePackageType": "APPL",
                "CFBundleIconFile": "instant-transmission.icns",
                "CFBundleInfoDictionaryVersion": "6.0",
                "CFBundleShortVersionString": VERSION,
                "CFBundleVersion": VERSION,
                "LSMinimumSystemVersion": "13.0",
                "NSHighResolutionCapable": True,
                "NSCameraUsageDescription": "Instant Transmission uses your camera for the teleport effect and forehead gesture.",
            }))
            resources = contents / "Resources"
            resources.mkdir()
            shutil.copy2(SOURCE / "assets" / "instant-transmission.icns", resources)

        install_python(resources / "runtime", settings.runtime)
        install_wheels(resources / "packages", settings.wheels)
        project_files(resources / "project")

        if settings.target == "windows":
            zip_path = root / "payload.zip"
            write_zip(zip_path, resources)
            with destination.open("wb") as output, launcher.open("rb") as program:
                shutil.copyfileobj(program, output)
                with zip_path.open("rb") as payload:
                    digest = hashlib.file_digest(payload, "sha256").digest()
                    payload.seek(0)
                    shutil.copyfileobj(payload, output)
                output.write(struct.pack("<Q", zip_path.stat().st_size) + digest[:24] + b"INSTTRNS")
        else:
            app_bundle = resources.parent.parent
            subprocess.run(
                [settings.codesign, "sign", "--timestamp-url", "none", str(app_bundle)],
                check=True,
            )
            write_zip(destination, root)
        print(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=("macos", "windows"))
    parser.add_argument("launcher", type=Path)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("wheels", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--codesign", default="rcodesign", help="macOS bundle signing executable")
    build(parser.parse_args())


if __name__ == "__main__":
    main()
