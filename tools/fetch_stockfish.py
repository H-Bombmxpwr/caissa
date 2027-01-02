"""Download the Stockfish binary the app ships with.

    py tools/fetch_stockfish.py            # latest release for this machine
    py tools/fetch_stockfish.py --list     # show what the release offers

The binary lands in vendor/stockfish/ and is deliberately not committed: it is
~80 MB, it is platform specific, and the build script fetches it on demand.

Stockfish is GPLv3 (https://github.com/official-stockfish/Stockfish); bundling it
makes the distributed application GPLv3 too. See SCOPE.md.
"""

import argparse
import json
import os
import platform
import stat
import sys
import urllib.error
import urllib.request

RELEASES = "https://api.github.com/repos/official-stockfish/Stockfish/releases/latest"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from backend.stockfish import WANTED, best_binary, members, pick_asset   # noqa: E402,F401 - shared with the app

DEST = os.path.join(ROOT, "vendor", "stockfish")
UA = {"User-Agent": "Caissa-build/1.0"}


def api_headers():
    """Headers for the one call this script makes to GitHub's API.

    Unauthenticated callers get 60 requests an hour per IP address, and hosted CI
    runners share their outbound addresses with every other job on the fleet — so a
    release build can fail with "rate limit exceeded" having changed nothing about
    itself. A token raises the ceiling to 5000 an hour and counts it against the token
    rather than the address. Any token works: the Stockfish repository is public and
    this only ever reads.

    Only the API call carries it. The asset download that follows redirects to a CDN
    that rejects a request arriving with someone else's Authorization header, which is
    why UA is passed there instead.
    """
    headers = dict(UA)
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    return headers


def latest_release():
    req = urllib.request.Request(RELEASES, headers=api_headers())
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            return json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        # 403 is what a rate-limited caller gets; say so, because the bare traceback
        # points at urllib and reads like a bug in this script.
        if err.code in (403, 429):
            raise SystemExit(
                "GitHub's API refused the request (%s %s). Unauthenticated callers are "
                "limited to 60 requests an hour per IP address, which shared CI runners "
                "routinely exhaust. Set GITHUB_TOKEN to raise that limit." % (err.code, err.reason))
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--list", action="store_true", help="list assets and exit")
    args = parser.parse_args()

    release = latest_release()
    print("Stockfish release:", release.get("tag_name"))
    if args.list:
        for asset in release.get("assets", []):
            print("  %-52s %6.1f MB" % (asset["name"], asset["size"] / 1e6))
        return

    try:
        asset = pick_asset(release.get("assets", []))
    except LookupError as err:
        raise SystemExit(str(err))
    print("downloading %s (%.1f MB)…" % (asset["name"], asset["size"] / 1e6))
    req = urllib.request.Request(asset["browser_download_url"], headers=UA)
    with urllib.request.urlopen(req, timeout=600) as res:
        blob = res.read()

    os.makedirs(DEST, exist_ok=True)
    names, read, archive = members(blob, asset["name"])
    try:
        target = best_binary(names)
        if not target:
            raise SystemExit("no stockfish executable inside %s" % asset["name"])
        print("extracting", target)
        data = read(target)
        out_name = "stockfish.exe" if platform.system().lower() == "windows" else "stockfish"
        out_path = os.path.join(DEST, out_name)
        with open(out_path, "wb") as handle:
            handle.write(data)
        os.chmod(out_path, os.stat(out_path).st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)

        # NNUE files sit next to the binary in some releases; take them along.
        for name in names:
            if name.lower().endswith(".nnue"):
                with open(os.path.join(DEST, os.path.basename(name)), "wb") as handle:
                    handle.write(read(name))
                print("extracting", name)
    finally:
        archive.close()

    with open(os.path.join(DEST, "VERSION.txt"), "w", encoding="utf-8") as handle:
        handle.write("%s\n%s\n" % (release.get("tag_name"), asset["name"]))

    print("ready:", out_path, "(%.1f MB)" % (os.path.getsize(out_path) / 1e6))


if __name__ == "__main__":
    sys.exit(main())
