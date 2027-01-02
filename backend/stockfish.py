"""Choosing, checking and installing an official Stockfish build.

The app ships with an engine. This fetches a newer one into the library folder, which the
reader can always write to, and the newer of the two is used. Nothing is installed unless
it matches the checksum published with the release and then answers like a chess engine.
"""

import hashlib
import io
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import tarfile
import threading
import urllib.request
import zipfile

RELEASES = "https://api.github.com/repos/official-stockfish/Stockfish/releases/latest"
DOWNLOADS = "https://github.com/official-stockfish/Stockfish/releases/download/"
UA = {"User-Agent": "Caissa desktop"}
FOLDER = "engine"
LIMIT = 600 * 1024 * 1024

# Stockfish has renamed its assets more than once — the Linux build was "ubuntu-…"
# before it was "linux-…", and macOS used to ship a build per architecture where it now
# ships one universal binary. So each platform lists the names it will accept, best
# first, rather than assuming one.
WANTED = {
    ("windows", "arm"): ["windows-arm64"],
    ("windows", ""):    ["windows-x86-64"],
    ("darwin", "arm"):  ["macos-universal", "macos-m1-apple-silicon", "macos"],
    ("darwin", ""):     ["macos-universal", "macos-x86-64", "macos"],
    ("linux", "arm"):   ["linux-arm64", "ubuntu-arm64"],
    ("linux", ""):      ["linux-x86-64", "ubuntu-x86-64"],
}


def pick_asset(assets, system=None, machine=None):
    system = (system or platform.system()).lower()
    machine = (machine or platform.machine()).lower()
    if system not in ("windows", "darwin"):
        system = "linux"
    arch = "arm" if ("arm" in machine or "aarch64" in machine) else ""

    names = [(a, a["name"].lower()) for a in assets]
    for want in WANTED[(system, arch)]:
        candidates = [a for a, name in names if want in name]
        if not candidates:
            continue
        # "universal" bundles several CPU levels and chooses at runtime; prefer it.
        for asset in candidates:
            if "universal" in asset["name"].lower():
                return asset
        return candidates[0]
    raise LookupError("no Stockfish build matched %s/%s. Available: %s"
                     % (system, machine, ", ".join(name for _, name in names)))


def members(blob, filename):
    """The names inside the archive, and a reader for one of them.

    Windows builds ship a zip; macOS and Linux ship a .tar.gz. Handling only the first
    is why those two platforms used to fail even once the name matched.
    """
    if filename.lower().endswith(".zip"):
        archive = zipfile.ZipFile(io.BytesIO(blob))
        return archive.namelist(), archive.read, archive
    archive = tarfile.open(fileobj=io.BytesIO(blob), mode="r:*")
    names = [m.name for m in archive.getmembers() if m.isfile()]

    def read(name):
        handle = archive.extractfile(name)
        if handle is None:
            raise LookupError("could not read %s from %s" % (name, filename))
        return handle.read()

    return names, read, archive


def best_binary(names):
    """Inside the archive, prefer the fastest build this CPU can run."""
    order = ["avx512", "bmi2", "avx2", "sse41-popcnt", "modern", "universal", ""]
    exes = [n for n in names if "stockfish" in os.path.basename(n).lower()]
    # Documentation and source files travel in the same archive.
    exes = [n for n in exes
            if not os.path.splitext(n)[1].lower() in (".txt", ".md", ".nnue", ".html", ".cpp", ".h")]
    for token in order:
        for name in sorted(exes):
            if token and token in name.lower():
                return name
    return exes[0] if exes else None


def number(text):
    """"sf_17.1" and "Stockfish 17.1" are both (17, 1)."""
    found = re.search(r"(\d+(?:\.\d+)*)", str(text or ""))
    return tuple(int(n) for n in found[1].split(".")) if found else ()


def installed(data_dir):
    """The engine fetched from inside the app, as {"path", "version"}, or None."""
    try:
        with open(os.path.join(data_dir, FOLDER, "current.json"), encoding="utf-8") as handle:
            held = json.load(handle)
        path = os.path.join(data_dir, FOLDER, os.path.basename(held["file"]))
        return {"path": path, "version": str(held["version"])} if os.path.isfile(path) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def bundled_version(path):
    try:
        with open(os.path.join(os.path.dirname(path), "VERSION.txt"), encoding="utf-8") as handle:
            return handle.readline().strip()
    except OSError:
        return ""


def choose(data_dir, bundled):
    """The path to run: an engine set by hand, else the newer of the fetched and the bundled."""
    if os.environ.get("STOCKFISH_PATH"):
        return bundled
    fetched = installed(data_dir)
    if fetched and (not bundled or number(fetched["version"]) > number(bundled_version(bundled))):
        return fetched["path"]
    return bundled


class EngineUpdate:
    def __init__(self, data_dir, bundled, changed):
        self.dir = os.path.join(data_dir, FOLDER)
        self.data_dir, self.bundled, self.changed = data_dir, bundled, changed
        self.lock = threading.Lock()
        self.release = None
        self.state = {"running": False, "done": 0, "total": 0, "error": None}
        self.opener = urllib.request.urlopen                # replaced in tests

    def status(self):
        path = choose(self.data_dir, self.bundled)
        fetched = installed(self.data_dir)
        version = fetched["version"] if fetched and fetched["path"] == path else bundled_version(path) if path else ""
        latest = (self.release or {}).get("tag_name")
        return {**self.state, "installed": bool(path), "version": ".".join(map(str, number(version))),
                "latest": ".".join(map(str, number(latest))), "custom": bool(os.environ.get("STOCKFISH_PATH")),
                "newer": bool(latest) and number(latest) > number(version)}

    def check(self):
        """Ask which release is current. Only when the reader asks."""
        request = urllib.request.Request(RELEASES, headers=UA)
        try:
            with self.opener(request, timeout=20) as response:
                self.release = json.loads(response.read(4 * 1024 * 1024).decode("utf-8"))
        except (OSError, ValueError) as err:
            raise ConnectionError("Could not ask for the latest Stockfish. Check your connection and try again.") from err
        return self.status()

    def start(self):
        with self.lock:
            if self.state["running"]:
                return self.status()
            self.state = {"running": True, "done": 0, "total": 0, "error": None}
        threading.Thread(target=self._thread, daemon=True, name="engine-update").start()
        return self.status()

    def _thread(self):
        try:
            self.install()
        except Exception as err:                            # noqa: BLE001 - shown on the page
            self.state["error"] = str(err) or type(err).__name__
        finally:
            self.state["running"] = False

    def install(self):
        if not self.release:
            self.check()
        asset = pick_asset(self.release.get("assets", []))
        wanted = str(asset.get("digest") or "")
        if not asset["browser_download_url"].startswith(DOWNLOADS) or not re.fullmatch(r"sha256:[0-9a-f]{64}", wanted):
            raise ValueError("This release has no checksum to verify, so it was not installed.")
        self.state["total"] = int(asset.get("size") or 0)
        blob, digest = io.BytesIO(), hashlib.sha256()
        with self.opener(urllib.request.Request(asset["browser_download_url"], headers=UA), timeout=60) as response:
            while True:
                chunk = response.read(1 << 18)
                if not chunk:
                    break
                digest.update(chunk)
                blob.write(chunk)
                self.state["done"] = blob.tell()
                if blob.tell() > LIMIT:
                    raise ValueError("The download is far larger than it should be, so it was stopped.")
        if "sha256:" + digest.hexdigest() != wanted:
            raise ValueError("The download does not match its published checksum, so it was not installed. Try again.")
        names, read, archive = members(blob.getvalue(), asset["name"])
        try:
            inside = best_binary(names)
            if not inside:
                raise ValueError("There is no engine inside that download.")
            binary = read(inside)
        finally:
            archive.close()
        os.makedirs(self.dir, exist_ok=True)
        version = ".".join(map(str, number(self.release.get("tag_name"))))
        # A name of its own, because Windows will not replace a program that is running.
        name = "stockfish-" + version + (".exe" if platform.system().lower() == "windows" else "")
        path = os.path.join(self.dir, name)
        with open(path + ".part", "wb") as handle:
            handle.write(binary)
        os.chmod(path + ".part", os.stat(path + ".part").st_mode | stat.S_IXUSR)
        os.replace(path + ".part", path)
        if not answers(path):
            os.remove(path)
            raise ValueError("The new engine did not start on this computer, so the one you have was kept.")
        pointer = os.path.join(self.dir, "current.json")
        with open(pointer + ".part", "w", encoding="utf-8") as handle:
            json.dump({"file": name, "version": version}, handle)
        os.replace(pointer + ".part", pointer)
        self.changed(choose(self.data_dir, self.bundled))
        for old in os.listdir(self.dir):
            if old.startswith("stockfish-") and old != name:
                try:
                    os.remove(os.path.join(self.dir, old))
                except OSError:
                    pass                                    # still in use; it goes next time


def answers(path):
    """Whether the file starts and speaks UCI."""
    flags = subprocess.CREATE_NO_WINDOW if platform.system().lower() == "windows" else 0
    try:
        out = subprocess.run([path], input="uci\nquit\n", capture_output=True, text=True, timeout=30, creationflags=flags)
    except (OSError, subprocess.SubprocessError):
        return False
    return "uciok" in out.stdout


def unpacker():
    """A program that reads .7z: the tar in macOS and Windows 11, or 7-Zip's own."""
    for name in ("bsdtar", "tar"):
        path = shutil.which(name)
        if path:
            try:
                if "libarchive" in subprocess.run([path, "--version"], capture_output=True, text=True, timeout=10).stdout:
                    return path
            except (OSError, subprocess.SubprocessError):
                continue
    return None
