"""The sound sets on this computer, and chess.com's for whoever wants them here.

chess.com's sounds are proprietary. Nothing of them is in the repository or a build: a
person who asks for them has them downloaded from chess.com into their own library, and
they are left out of backups so that they go no further.
"""

import json
import os
import shutil
import threading
import urllib.error
import urllib.request

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "sound")
LABELS = {"standard": "Lichess", "piano": "Piano", "sfx": "Sfx", "futuristic": "Futuristic", "nes": "NES",
          "lisp": "Lisp", "robot": "Robot", "woodland": "Woodland", "chesscom": "Chess.com"}
CHESSCOM = "https://images.chesscomfiles.com/chess-themes/sounds/_MP3_/default/"
CHESSCOM_FILES = {
    "start": "game-start", "move": "move-self", "opponent": "move-opponent", "capture": "capture", "castle": "castle",
    "check": "move-check", "promotion": "promote", "end": "game-end", "illegal": "illegal",
    "notify": "notify", "lowtime": "tenseconds", "premove": "premove",
}
LIMIT = 512 * 1024


def _get(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Caissa desktop"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read(LIMIT + 1)


def is_mp3(data):
    return 64 < len(data) <= LIMIT and (data[:3] == b"ID3" or data[0] == 0xFF and data[1] & 0xE0 == 0xE0)


class Sounds:
    def __init__(self, data_dir):
        self.dir = os.path.join(data_dir, "sounds")
        self.lock = threading.Lock()

    def status(self):
        found = {}
        for root, base in ((ASSETS, "/assets/sound/"), (self.dir, "/api/sounds/")):
            for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
                try:
                    with open(os.path.join(root, name, "manifest.json"), encoding="utf-8") as handle:
                        events = sorted(json.load(handle))
                except (OSError, ValueError):
                    continue
                found.setdefault(name, {"name": name, "label": LABELS.get(name, name.title()), "events": events,
                                        "base": base + name + "/", "removable": root == self.dir})
        return {"sets": list(found.values())}

    def get_chesscom(self, fetch=None):
        """All of the set or none of it: a half-downloaded one would fall silent at odd moments."""
        with self.lock:
            files = {}
            try:
                for event, stem in CHESSCOM_FILES.items():
                    files[event] = (fetch or _get)(CHESSCOM + stem + ".mp3")
            except (urllib.error.URLError, OSError) as err:
                raise ConnectionError("Could not reach chess.com. Check your connection and try again.") from err
            if not all(is_mp3(data) for data in files.values()):
                raise ConnectionError("chess.com did not send the sounds. They may have moved.")
            target = os.path.join(self.dir, "chesscom")
            os.makedirs(target, exist_ok=True)
            for event, data in files.items():
                with open(os.path.join(target, event + ".mp3"), "wb") as handle:
                    handle.write(data)
            with open(os.path.join(target, "manifest.json"), "w", encoding="utf-8") as handle:
                json.dump({event: event + ".mp3" for event in files}, handle)
        return self.status()

    def remove_chesscom(self):
        with self.lock:
            shutil.rmtree(os.path.join(self.dir, "chesscom"), ignore_errors=True)
        return self.status()

    def read(self, name, file):
        event = file[:-4] if file.endswith(".mp3") else ""
        if name != "chesscom" or event not in CHESSCOM_FILES:
            raise FileNotFoundError(file)
        with open(os.path.join(self.dir, name, event + ".mp3"), "rb") as handle:
            return handle.read()
