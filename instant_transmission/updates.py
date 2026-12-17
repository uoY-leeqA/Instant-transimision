"""GitHub Releases updates for installed desktop builds."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
from tempfile import NamedTemporaryFile
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .config import SETTINGS_DIR
from .update_credentials import read_token, save_token

VERSION = "1.4.3"
REPOSITORY = "uoY-leeqA/Instant-transimision"
API = f"https://api.github.com/repos/{REPOSITORY}"
TRUSTED_DOWNLOAD_HOSTS = {"api.github.com", "release-assets.githubusercontent.com",
                          "objects.githubusercontent.com", "github-releases.githubusercontent.com"}


@dataclass(frozen=True)
class Update:
    version: str
    asset: int
    name: str
    digest: str
    size: int


class ReleaseRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        origin = urlsplit(newurl)
        if origin.scheme != "https" or origin.hostname not in TRUSTED_DOWNLOAD_HOSTS:
            raise ValueError("GitHub redirected the update to an unexpected address")
        redirected = super().redirect_request(request, fp, code, msg, headers, newurl)
        if redirected is not None and origin.hostname != "api.github.com":
            redirected.remove_header("Authorization")
        return redirected


def _fetch(path, token, accept):
    request = Request(API + path, headers={
        "Accept": accept, "User-Agent": "Instant-Transmission",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    if token:
        request.add_header("Authorization", "Bearer " + token)
    return build_opener(ReleaseRedirect()).open(request, timeout=18)


def _release_version(release):
    tag = str(release.get("tag_name", "")).removeprefix("v")
    return tag if re.fullmatch(r"\d{1,4}\.\d{1,4}\.\d{1,4}", tag) else None


def select_asset(release, system, machine):
    tag = _release_version(release)
    if tag is None:
        return None
    if tuple(map(int, tag.split("."))) <= tuple(map(int, VERSION.split("."))):
        return None
    if system == "Darwin":
        architecture = "Apple-Silicon" if machine == "arm64" else "Intel"
        suffix = f"macOS-{architecture}.dmg"
    elif system == "Windows" and machine.lower() in ("amd64", "x86_64"):
        suffix = "Windows.exe"
    else:
        return None
    name = f"Instant-Transmission-{tag}-{suffix}"
    for asset in release.get("assets", []):
        digest = str(asset.get("digest", ""))
        asset_size, asset_id = asset.get("size"), asset.get("id")
        if (asset.get("name") == name and re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
                and type(asset_size) is int and 0 < asset_size <= 1024 ** 3 and type(asset_id) is int):
            return Update(tag, asset_id, name, digest[7:], asset_size)
    return None


def check_digest(path, digest):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == digest


class Updater:
    def __init__(self):
        self.token = os.environ.get("INSTANT_TRANSMISSION_UPDATE_TOKEN")
        self.available = None
        self.message = "Ready to check for updates."
        self.busy = False

    def set_token(self, token):
        self.token = token
        try:
            save_token(token)
        except (OSError, ValueError, subprocess.SubprocessError):
            self.message = "Could not save the token in the operating system credential store."

    def check(self):
        if self.busy or self.available is not None:
            return
        if platform.system() not in ("Darwin", "Windows"):
            self.message = "Desktop updates are available on macOS and Windows."
            return
        self.busy = True
        self.message = "Checking GitHub for updates…"
        Thread(target=self._download, daemon=True, name="release-updater").start()

    def _download(self):
        temporary = None
        try:
            token = self.token if self.token is not None else read_token()
            with _fetch("/releases/latest", token, "application/vnd.github+json") as response:
                release = json.loads(response.read(2_000_000))
            update = select_asset(release, platform.system(), platform.machine())
            if update is None:
                latest = _release_version(release)
                if latest is None:
                    self.message = "GitHub did not return a valid release version."
                elif latest == VERSION:
                    self.message = f"You’re up to date with GitHub. Version {VERSION} is the latest release."
                elif tuple(map(int, latest.split("."))) < tuple(map(int, VERSION.split("."))):
                    self.message = f"You have version {VERSION}. The latest GitHub release is {latest}."
                else:
                    self.message = f"GitHub has version {latest}, but its installer for this computer is unavailable."
                return
            folder = SETTINGS_DIR / "updates"
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            target = folder / update.name
            if not target.is_file() or not check_digest(target, update.digest):
                self.message = f"Downloading version {update.version}…"
                digest = hashlib.sha256()
                received = 0
                with _fetch(f"/releases/assets/{update.asset}", token, "application/octet-stream") as response:
                    with NamedTemporaryFile(dir=folder, delete=False) as output:
                        temporary = Path(output.name)
                        while chunk := response.read(1024 * 1024):
                            received += len(chunk)
                            if received > update.size:
                                raise ValueError("Update length did not match GitHub metadata")
                            output.write(chunk)
                            digest.update(chunk)
                if received != update.size or digest.hexdigest() != update.digest:
                    raise ValueError("Update checksum did not match GitHub metadata")
                temporary.replace(target)
            self.available = (update, target)
            self.message = f"Version {update.version} downloaded."
        except HTTPError as exc:
            if exc.code == 404:
                self.message = "GitHub could not find a release. A private repository may require a read token."
            else:
                self.message = f"GitHub could not complete the update check (HTTP {exc.code})."
        except (OSError, ValueError, TypeError, KeyError):
            self.message = "Update check failed. You can retry."
        finally:
            try:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
            finally:
                self.busy = False
