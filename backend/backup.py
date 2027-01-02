"""One file that holds the whole library, and putting it back.

A backup is a zip of what cannot be fetched again: the index, the PGN files, studies, books
and puzzle history. Attached reference bases and downloaded archives are left out, and so is
the lichess token, because a backup is a file people copy around.

Restoring never happens under a running library. The zip is unpacked and checked beside it,
and the swap is made on the next launch, before anything is open. What was there is moved
aside, not deleted.
"""

import datetime
import json
import os
import re
import shutil
import sqlite3
import threading
import time
import zipfile
from contextlib import closing

DATABASES = ("library.db", "puzzles.sqlite3")
FOLDERS = ("collections", "studies", "books", "packs")
PRIVATE = ("lichess_token",)
FOLDER, STAGING = "backups", ".restore"
NAME = re.compile(r"caissa-backup-[0-9-]+\.zip")
MANIFEST = "caissa-backup.json"


class NotRestored(Exception):
    """The swap could not be made, and the library is as it was."""


def _free(path):
    return shutil.disk_usage(path).free


class Backups:
    def __init__(self, library, puzzles, import_lock):
        self.library = library
        self.puzzles = puzzles
        self.import_lock = import_lock
        self.dir = library.dir
        self.lock = threading.Lock()
        self.state = {"running": False, "stage": "", "done": 0, "total": 0, "error": None, "name": None}

    # ---------- making one ----------

    def _files(self):
        for folder in FOLDERS:
            for root, dirs, names in os.walk(os.path.join(self.dir, folder)):
                dirs.sort()
                for name in sorted(names):
                    path = os.path.join(root, name)
                    if not os.path.islink(path):
                        yield path, os.path.relpath(path, self.dir).replace(os.sep, "/")

    def size(self):
        held = sum(os.path.getsize(path) for path, _ in self._files())
        return held + sum(os.path.getsize(p) for p in (os.path.join(self.dir, d + s) for d in DATABASES for s in ("", "-wal"))
                          if os.path.isfile(p))

    def list(self):
        folder = os.path.join(self.dir, FOLDER)
        out = []
        for name in sorted(os.listdir(folder), reverse=True) if os.path.isdir(folder) else []:
            if NAME.fullmatch(name):
                info = os.stat(os.path.join(folder, name))
                out.append({"name": name, "bytes": info.st_size, "made_at": int(info.st_mtime)})
        return out

    def status(self):
        return {**self.state, "size": self.size(), "backups": self.list(), "pending": self.pending(),
                "references": bool(self.library.references())}

    def path(self, name):
        path = os.path.join(self.dir, FOLDER, str(name))
        if not NAME.fullmatch(str(name)) or not os.path.isfile(path):
            raise ValueError("That backup is not there any more")
        return path

    def remove(self, name):
        os.remove(self.path(name))

    def start(self):
        if _free(self.dir) < self.size() * 1.5 + 50e6:
            raise ValueError("There is not enough free space on this disk to make a backup")
        with self.lock:
            if self.state["running"]:
                raise ValueError("A backup is already being made")
            self.state = {"running": True, "stage": "Copying the library", "done": 0, "total": 0,
                          "error": None, "name": None}
        threading.Thread(target=self._thread, daemon=True, name="backup").start()
        return self.status()

    def _thread(self):
        try:
            self.state["name"] = self.make()
        except Exception as err:                            # noqa: BLE001 - shown on the page
            self.state["error"] = str(err) or type(err).__name__
        finally:
            self.state["running"] = False
            self.library.close()

    def make(self):
        folder = os.path.join(self.dir, FOLDER)
        os.makedirs(folder, exist_ok=True)
        name = "caissa-backup-%s.zip" % datetime.datetime.now().strftime("%Y-%m-%d-%H%M%S")
        partial, snapshots = os.path.join(folder, name + ".part"), []
        # An import rewrites the index and the PGN together, so neither is copied mid-import.
        if not self.import_lock.acquire(timeout=600):
            raise ValueError("Another import is still running")
        try:
            for database in DATABASES:
                source = os.path.join(self.dir, database)
                if not os.path.isfile(source):
                    continue
                copy = os.path.join(folder, database + ".part")
                snapshots.append((copy, database))
                if os.path.exists(copy):
                    os.remove(copy)
                # Rebuilt rather than copied page by page: a token replaced long ago can
                # still sit in the free space of the original file.
                with closing(sqlite3.connect(source, timeout=60)) as src:
                    src.execute("VACUUM INTO ?", (copy,))
                if database == "library.db":
                    with closing(sqlite3.connect(copy)) as dst:
                        dst.execute("PRAGMA secure_delete=ON")
                        dst.executemany("DELETE FROM settings WHERE key=?", [(k,) for k in PRIVATE])
                        dst.commit()
            files = snapshots + list(self._files())
            self.state.update(stage="Packing the files", total=len(files))
            games = self.library.connect().execute("SELECT COUNT(*) FROM games").fetchone()[0]
            with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as bundle:
                bundle.writestr(MANIFEST, json.dumps({"app": "Caissa", "format": 1, "made_at": int(time.time()),
                                                      "games": games}))
                for path, inside in files:
                    # A PDF is compressed already; squeezing it again only takes time.
                    bundle.write(path, inside, zipfile.ZIP_STORED if inside.lower().endswith(".pdf") else None)
                    self.state["done"] += 1
            os.replace(partial, os.path.join(folder, name))
            return name
        finally:
            self.import_lock.release()
            for path in [partial] + [s[0] for s in snapshots]:
                for leftover in (path, path + "-journal", path + "-wal", path + "-shm"):
                    if os.path.exists(leftover):
                        os.remove(leftover)

    # ---------- putting one back ----------

    def pending(self):
        try:
            with open(os.path.join(self.dir, STAGING, "ready.json"), encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError):
            return None

    def cancel(self):
        shutil.rmtree(os.path.join(self.dir, STAGING), ignore_errors=True)

    def stage(self, source):
        """Unpack and check a backup. Nothing in use is touched; the next launch swaps it in."""
        with self.lock:
            if self.state["running"]:
                raise ValueError("Wait for the backup to finish first")
            self.cancel()
            staging = os.path.join(self.dir, STAGING)
            fresh = os.path.join(staging, "new")
            try:
                os.makedirs(fresh)
                manifest = self._unpack(source, fresh)
                self._check(os.path.join(fresh, "library.db"))
                ready = {"made_at": manifest.get("made_at"), "games": manifest.get("games"),
                         "stamp": datetime.datetime.now().strftime("%Y-%m-%d-%H%M%S")}
                write_json(os.path.join(staging, "ready.json"), ready)
                return ready
            except BaseException:
                self.cancel()
                raise

    def _unpack(self, source, target):
        try:
            bundle = zipfile.ZipFile(source)
        except zipfile.BadZipFile:
            raise ValueError("That file is not a Caissa backup") from None
        with bundle:
            entries = [i for i in bundle.infolist() if not i.is_dir()]
            inside = {i.filename for i in entries}
            if MANIFEST not in inside or "library.db" not in inside:
                raise ValueError("That file is not a Caissa backup")
            try:
                manifest = json.loads(bundle.read(MANIFEST))
            except ValueError:
                raise ValueError("That file is not a Caissa backup") from None
            if manifest.get("app") != "Caissa" or manifest.get("format") != 1:
                raise ValueError("That backup was made by a different version of Caissa")
            if sum(i.file_size for i in entries) + 50e6 > _free(self.dir):
                raise ValueError("There is not enough free space on this disk to restore that backup")
            root = os.path.realpath(target)
            for entry in entries:
                parts = entry.filename.split("/")
                if entry.filename == MANIFEST:
                    continue
                path = os.path.realpath(os.path.join(root, *parts))
                # Only what a backup holds, and only inside the staging folder.
                if (entry.filename not in DATABASES and (parts[0] not in FOLDERS or len(parts) < 2)) or \
                        "\\" in entry.filename or os.path.commonpath([root, path]) != root:
                    raise ValueError("That backup holds a file Caissa did not put there")
                os.makedirs(os.path.dirname(path), exist_ok=True)
                try:
                    with bundle.open(entry) as src, open(path, "wb") as dst:
                        shutil.copyfileobj(src, dst, 1 << 20)
                except (zipfile.BadZipFile, EOFError):
                    raise ValueError("That backup is damaged") from None
        return manifest

    @staticmethod
    def _check(path):
        try:
            with closing(sqlite3.connect(path)) as db:
                fine = db.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok"
                db.execute("SELECT COUNT(*) FROM games, collections, settings WHERE 0")
        except sqlite3.DatabaseError:
            fine = False
        if not fine:
            raise ValueError("The library in that backup is damaged")


def write_json(path, value):
    with open(path + ".part", "w", encoding="utf-8") as handle:
        json.dump(value, handle)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(path + ".part", path)


def apply_pending(data_dir):
    """Swap a checked backup in. Called at launch, before the library is opened.

    Every step is a rename that can be repeated, so a launch that is cut short is finished
    by the next one.
    """
    staging = os.path.join(data_dir, STAGING)
    marker = os.path.join(staging, "ready.json")
    if not os.path.isfile(marker):
        return None
    with open(marker, encoding="utf-8") as handle:
        ready = json.load(handle)
    before = os.path.join(data_dir, "before-restore-" + ready["stamp"])
    fresh = os.path.join(staging, "new")
    if not ready.get("cleared"):
        os.makedirs(before, exist_ok=True)
        try:
            for name in FOLDERS + tuple(d + s for d in DATABASES for s in ("-wal", "-shm", "")):
                old, kept = os.path.join(data_dir, name), os.path.join(before, name)
                if os.path.exists(old) and not os.path.exists(kept):
                    os.rename(old, kept)
        except OSError as err:
            # Another copy of Caissa may still hold the library open. Put everything back.
            for name in os.listdir(before):
                os.rename(os.path.join(before, name), os.path.join(data_dir, name))
            os.rmdir(before)
            raise NotRestored("The backup could not be restored: %s. Close every Caissa window and open it "
                              "again." % (err.strerror or err)) from err
        write_json(marker, {**ready, "cleared": True})
    for name in sorted(os.listdir(fresh)):
        os.rename(os.path.join(fresh, name), os.path.join(data_dir, name))
    _keep_token(os.path.join(before, "library.db"), os.path.join(data_dir, "library.db"))
    shutil.rmtree(staging)
    return before


def _keep_token(old, new):
    """The backup carries no token, so the connection this computer had is kept."""
    if not os.path.isfile(old):
        return
    try:
        with closing(sqlite3.connect(old)) as src, closing(sqlite3.connect(new)) as dst:
            for key in PRIVATE:
                row = src.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
                if row and row[0]:
                    dst.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?,?)", (key, row[0]))
            dst.commit()
    except sqlite3.Error:
        pass                                                # they can connect again
