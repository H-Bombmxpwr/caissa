"""Getting a large games database, with the reader doing the one step only they can.

Lumbra's GigaBase asks each person to accept its licence, so Caissa opens the page and
waits. Once the file is in the Downloads folder it is unpacked into the library and
attached, which is the fiddly part.
"""

import os
import re
import shutil
import subprocess
import threading
import time
import zipfile

from .stockfish import unpacker

PAGE = "https://lumbrasgigabase.com/en/download-area-en/#pgn"
KINDS = (".7z", ".zip", ".pgn")
LIKELY = re.compile(r"lumbra|giga ?base|gigabase|otb|elite|2400", re.I)
SMALLEST = 2 * 1024 * 1024
RECENT = 60 * 86400


class BaseFetch:
    def __init__(self, library, attach, downloads=None):
        self.library = library
        self.attach = attach                                # (path, collection) -> games added
        self.downloads = downloads or os.path.join(os.path.expanduser("~"), "Downloads")
        self.lock = threading.Lock()
        self.looking = False
        self.sizes = {}
        self.state = {"running": False, "stage": "", "done": 0, "total": 0, "error": None, "added": None}

    def status(self, look=False):
        return {**self.state, "page": PAGE, "folder": self.downloads, "files": self.find() if look else [],
                "attached": [{"name": r["name"], "games": r["games"]} for r in self.library.references()]}

    def find(self):
        """Databases that have finished downloading, the likeliest first."""
        out, now = [], time.time()
        try:
            entries = list(os.scandir(self.downloads))
        except OSError:
            return []
        for entry in entries:
            try:
                info = entry.stat()
                if not entry.is_file() or not entry.name.lower().endswith(KINDS) or info.st_size < SMALLEST \
                        or now - info.st_mtime > RECENT:
                    continue
            except OSError:
                continue
            # A browser may write under the final name: wait until it has stopped growing.
            settled = self.sizes.get(entry.path) == info.st_size or now - info.st_mtime > 20
            self.sizes[entry.path] = info.st_size
            partial = any(os.path.exists(entry.path + ext) for ext in (".crdownload", ".part", ".download"))
            likely = bool(LIKELY.search(entry.name))
            if likely or entry.name.lower().endswith((".7z", ".pgn")):
                out.append({"path": entry.path, "name": entry.name, "bytes": info.st_size, "likely": likely,
                            "ready": settled and not partial, "at": info.st_mtime})
        return sorted(out, key=lambda f: (not f["likely"], -f["at"]))[:6]

    def start(self, path):
        path = os.path.abspath(os.path.expanduser(str(path or "").strip()))
        if not os.path.isfile(path) or not path.lower().endswith(KINDS):
            raise ValueError("Choose a .7z, .zip or .pgn file")
        with self.lock:
            if self.state["running"]:
                raise ValueError("A database is already being added")
            self.state = {"running": True, "stage": "Opening the file", "done": 0, "total": 0, "error": None, "added": None}
        threading.Thread(target=self._thread, args=(path,), daemon=True, name="base-fetch").start()
        return self.status()

    def _thread(self, path):
        try:
            pgn = self.unpack(path)
            self.state.update(stage="Reading the games", done=0, total=0)
            name = re.sub(r"[_\-]+", " ", os.path.splitext(os.path.basename(pgn))[0]).strip()
            self.state["added"] = self.attach(os.path.relpath(pgn, self.library.dir), "Reference / " + name)
        except Exception as err:                            # noqa: BLE001 - shown on the page
            self.state["error"] = getattr(err, "message", None) or str(err) or type(err).__name__
        finally:
            self.state.update(running=False, stage="")
            self.library.close()

    def unpack(self, path):
        """The PGN inside, written to the library's reference folder."""
        if path.lower().endswith(".pgn"):
            return self._write(os.path.basename(path), os.path.getsize(path), open(path, "rb"))
        if path.lower().endswith(".zip"):
            with zipfile.ZipFile(path) as archive:
                inside = [i for i in archive.infolist() if i.filename.lower().endswith(".pgn")]
                if not inside:
                    raise ValueError("There is no PGN inside that file. On the download page, choose one of the PGN files.")
                best = max(inside, key=lambda i: i.file_size)
                return self._write(os.path.basename(best.filename), best.file_size, archive.open(best))
        tool = unpacker()
        if not tool:
            raise ValueError("This computer cannot open .7z files by itself. Unpack it with 7-Zip or Keka, "
                             "then choose the .pgn file.")
        names = self._run([tool, "-tf", path]).splitlines()
        inside = [n for n in names if n.lower().endswith(".pgn")]
        if not inside:
            raise ValueError("There is no PGN inside that file. On the download page, choose one of the PGN files.")
        # The listing's size column moves about between versions of tar: take the largest number.
        sizes = {}
        for line in self._run([tool, "-tvf", path]).splitlines():
            for name in inside:
                if line.endswith(name):
                    sizes[name] = max([int(n) for n in re.findall(r"(?<!\S)\d+(?!\S)", line[:-len(name)])] or [0])
        best = max(inside, key=lambda n: sizes.get(n, 0))
        pattern = re.sub(r"([\\*?\[\]])", r"\\\1", best)
        process = subprocess.Popen([tool, "-xOf", path, "--", pattern], stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            return self._write(os.path.basename(best), sizes.get(best, 0), process.stdout,
                               lambda: process.wait(timeout=30) == 0)
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()

    @staticmethod
    def _run(command):
        out = subprocess.run(command, capture_output=True, timeout=300,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if out.returncode:
            raise ValueError("That file could not be opened. It may not have finished downloading: try again, or download it once more.")
        return out.stdout.decode("utf-8", "replace")

    def _write(self, name, size, source, finished=lambda: True):
        folder = os.path.join(self.library.dir, self.library.REFERENCE_DIR)
        os.makedirs(folder, exist_ok=True)
        target = os.path.join(folder, re.sub(r"[^\w .()+-]", "_", name))
        if any(os.path.basename(r["path"]) == os.path.basename(target) for r in self.library.references()):
            source.close()
            raise ValueError("You already have this database. Detach the old one under Master games before adding it again.")
        if os.path.exists(target):                          # left from a try that stopped, or not ours: keep it
            stem, n = target[:-4], 2
            while os.path.exists("%s (%d).pgn" % (stem, n)):
                n += 1
            target = "%s (%d).pgn" % (stem, n)
        free = shutil.disk_usage(folder).free
        # Room for the PGN, and for the index of it in the library.
        if size and free < size * 2:
            source.close()
            raise ValueError("Not enough room: this needs about %.1f GB free and there is %.1f GB."
                             % (size * 2 / 1e9, free / 1e9))
        self.state.update(stage="Unpacking", done=0, total=size)
        try:
            with source, open(target + ".part", "wb") as out:
                while True:
                    chunk = source.read(1 << 20)
                    if not chunk:
                        break
                    out.write(chunk)
                    self.state["done"] += len(chunk)
            if not finished() or not self.state["done"]:
                raise ValueError("That file could not be unpacked. Download it once more and try again.")
            os.replace(target + ".part", target)
        finally:
            if os.path.exists(target + ".part"):
                os.remove(target + ".part")
        return target
