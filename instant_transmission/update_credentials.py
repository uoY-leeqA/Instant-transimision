"""Keep an optional read-only GitHub token in the operating system's credential store."""
import os
import re
import subprocess
import sys

from .config import SETTINGS_DIR

SERVICE = "app.instanttransmission.webcam.updates"


def read_token():
    try:
        if sys.platform == "darwin":
            command = ["/usr/bin/security", "find-generic-password", "-s", SERVICE, "-a", "updates", "-w"]
            result = subprocess.run(command, capture_output=True, text=True, timeout=10)
            return result.stdout.strip() if result.returncode == 0 else ""
        if os.name == "nt":
            return _windows_protect((SETTINGS_DIR / "updates-credential.dat").read_bytes(), decrypt=True).decode()
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return ""


def save_token(token):
    if token and not re.fullmatch(r"[A-Za-z0-9_]{8,512}", token):
        raise ValueError("Enter a GitHub token.")
    if sys.platform == "darwin":
        # Pass the token over standard input rather than in the process arguments.
        command = (f"add-generic-password -s {SERVICE} -a updates -w {token} -U" if token
                   else f"delete-generic-password -s {SERVICE} -a updates")
        result = subprocess.run(["/usr/bin/security", "-i"], input=command + "\n",
                                capture_output=True, text=True, timeout=20)
        if token and result.returncode != 0:
            raise OSError("Keychain rejected the token.")
    elif os.name == "nt":
        from tempfile import NamedTemporaryFile
        from pathlib import Path

        path = SETTINGS_DIR / "updates-credential.dat"
        if token:
            SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=SETTINGS_DIR, delete=False) as output:
                temporary = Path(output.name)
                output.write(_windows_protect(token.encode(), decrypt=False))
            temporary.replace(path)
        else:
            path.unlink(missing_ok=True)


def _windows_protect(content, decrypt):
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]

    crypt = ctypes.WinDLL("crypt32.dll", use_last_error=True)
    call = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    call.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                     ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    call.restype = wintypes.BOOL
    buf = ctypes.create_string_buffer(content)
    data = Blob(len(content), ctypes.addressof(buf))
    result = Blob()
    if not call(ctypes.byref(data), None, None, None, None, 1, ctypes.byref(result)):
        raise ctypes.WinError(ctypes.get_last_error())
    free = ctypes.WinDLL("kernel32.dll").LocalFree
    free.argtypes = [ctypes.c_void_p]
    free.restype = ctypes.c_void_p
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        free(result.data)
