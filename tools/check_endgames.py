"""Check every goal in data/endgame-practice.js against the lichess tablebase.

    uv run python tools/check_endgames.py
"""
import json
import os
import re
import time
import urllib.parse
import urllib.request

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "endgame-practice.js")
ENTRY = re.compile(r"\['([\w-]+)','[^']*','[^']*','([^']+)','([^']+)'")


def lookup(fen):
    url = "https://tablebase.lichess.org/standard?" + urllib.parse.urlencode({"fen": fen})
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Caissa desktop"})) as response:
        return json.load(response)


def main():
    wrong = 0
    with open(PATH, encoding="utf-8") as handle:
        for ident, fen, goal in ENTRY.findall(handle.read()):
            try:
                found = lookup(fen)
            except OSError as err:
                found = {"category": str(err), "moves": []}
            keep = [m["san"] for m in found["moves"] if m["category"] == {"win": "loss"}.get(goal, "draw")]
            fine = found["category"] == goal
            wrong += not fine
            print("%s %-13s %-5s %-6s moves that keep it: %d of %d %s"
                  % ("ok   " if fine else "WRONG", ident, goal, found["category"], len(keep), len(found["moves"]),
                     " ".join(keep[:4])))
            time.sleep(0.4)
    raise SystemExit(1 if wrong else 0)


if __name__ == "__main__":
    main()
