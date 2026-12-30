"""Caissa server: static app + JSON API over the game library.

Dependency-free on purpose — standard library only.

    python server.py                 # http://localhost:8000
    PORT=3000 python server.py
    DATA_DIR=D:\\chess python server.py

On Railway, PORT is provided and DATA_DIR should point at a mounted volume
(for example /data) so the library survives deploys.
"""

import json
import os
import shutil
import sys
import tempfile
import traceback
import urllib.parse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from backend.api import Api, ApiError          # noqa: E402
from backend import dotenv                      # noqa: E402
dotenv.load()

ROOT = os.path.dirname(os.path.abspath(__file__))
from backend.paths import default_data_dir
DATA_DIR = default_data_dir()
MAX_BODY = 256 * 1024 * 1024                   # PGN pastes can be large

NO_CACHE = {".html", ".json", ".pgn", ".js", ".css"}
LONG_CACHE_SECONDS = 60 * 60 * 24 * 7

from backend import backup
try:
    backup.apply_pending(DATA_DIR)              # a restore waits for a launch, when nothing is open
    restore_error = None
except backup.NotRestored as err:               # put back as it was; say so rather than not starting
    restore_error = str(err)
api = Api(DATA_DIR)
api.backups.state["error"] = restore_error
import atexit
atexit.register(api.engine.stop)
atexit.register(api.opponent.stop)
atexit.register(api.live.stop)
atexit.register(api.autoimport.stop)
atexit.register(api.sync.stop)
atexit.register(api.puzzles.stop)
atexit.register(api.mine.stop)
atexit.register(api.study_sync.stop)


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".js": "text/javascript",
        ".mjs": "text/javascript",
        ".svg": "image/svg+xml",
        ".json": "application/json",
        ".wasm": "application/wasm",
        ".pgn": "application/x-chess-pgn",
        ".md": "text/markdown",
    }

    # ---------- api ----------

    def _read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return None
        if length > MAX_BODY:
            raise ApiError("that upload is too large", 413)
        raw = self.rfile.read(length)
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip()
        if ctype == "application/json":
            try:
                return json.loads(raw.decode("utf-8"))
            except ValueError as err:
                raise ApiError("invalid JSON body") from err
        if ctype in ("application/x-chess-pgn", "text/plain", "application/octet-stream"):
            return {"pgn": raw.decode("utf-8", "replace")}
        return {"raw": raw.decode("utf-8", "replace")}

    def _send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _serve_api(self, method):
        parsed = urllib.parse.urlparse(self.path)
        query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
        try:
            body = self._read_body()
            status, payload = api.handle(method, parsed.path, query, body)
            if isinstance(payload, tuple):                      # raw download
                data, ctype = payload
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            self._send_json(status, payload)
        except ApiError as err:
            self._send_json(err.status, {"error": err.message})
        except BrokenPipeError:
            pass
        except Exception as err:                                # noqa: BLE001
            traceback.print_exc()
            self._send_json(500, {"error": "%s: %s" % (type(err).__name__, err)})
        finally:
            api.library.release()

    def do_GET(self):
        if __import__('re').fullmatch(r'/api/books/\d+/file(?:\?.*)?',self.path):
            return self._serve_pdf()
        if self.path.startswith("/api/backup/file/"):
            return self._serve_backup()
        if self.path.startswith("/api/"):
            return self._serve_api("GET")
        return super().do_GET()

    def do_HEAD(self):
        if __import__('re').fullmatch(r'/api/books/\d+/file(?:\?.*)?',self.path):
            return self._serve_pdf(head=True)
        if self.path.startswith("/api/"):
            return self._serve_api("GET")
        return super().do_HEAD()

    def do_POST(self):
        if self.path == "/api/backup/upload":
            return self._receive_backup()
        return self._serve_api("POST")

    def do_PUT(self):
        return self._serve_api("PUT")

    def do_DELETE(self):
        return self._serve_api("DELETE")

    # ---------- backups: too large to hold in memory ----------

    def _serve_backup(self):
        try:
            path = api.backups.path(urllib.parse.unquote(self.path.rsplit("/", 1)[1]))
            with open(path, "rb") as handle:
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Length", str(os.fstat(handle.fileno()).st_size))
                self.send_header("Content-Disposition", 'attachment; filename="%s"' % os.path.basename(path))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                shutil.copyfileobj(handle, self.wfile, 1 << 20)
        except ValueError as err:
            self._send_json(404, {"error": str(err)})
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            api.library.release()

    def _receive_backup(self):
        """A backup chosen from disk, unpacked and checked for the next launch."""
        try:
            # Only a page this server sent may ask for the type: a browser refuses to send it
            # here from another site, and this request replaces the library.
            if self.headers.get("Content-Type") != "application/zip":
                raise ApiError("Choose a Caissa backup file", 415)
            left = int(self.headers.get("Content-Length") or 0)
            if left + 50e6 > shutil.disk_usage(DATA_DIR).free:
                raise ApiError("There is not enough free space on this disk to restore that backup", 413)
            with tempfile.TemporaryFile(dir=DATA_DIR) as held:
                while left:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        raise ApiError("The upload was cut short")
                    held.write(chunk)
                    left -= len(chunk)
                held.seek(0)
                api.backups.stage(held)
            self._send_json(200, api.backups.status())
        except ApiError as err:
            self.close_connection = True                        # the rest of the upload is unread
            self._send_json(err.status, {"error": err.message})
        except (ValueError, OSError) as err:
            self._send_json(400, {"error": str(err)})
        finally:
            api.library.release()

    # ---------- static ----------

    def _serve_pdf(self, head=False):
        import re
        try:
            path=api.books.file(self.path.split('/')[3])
            with open(path,'rb') as handle:
                size=os.fstat(handle.fileno()).st_size
                start,end=0,size-1
                requested=self.headers.get('Range')
                if requested:
                    match=re.fullmatch(r'bytes=(\d*)-(\d*)',requested)
                    if not match or not any(match.groups()):
                        self.send_error(416);return
                    if match[1]:
                        start=int(match[1]);end=min(end,int(match[2])) if match[2] else end
                    else:
                        start=max(0,size-int(match[2]))
                    if start> end or start>=size:
                        self.send_response(416);self.send_header('Content-Range',f'bytes */{size}');self.end_headers();return
                self.send_response(206 if requested else 200)
                self.send_header('Content-Type','application/pdf')
                self.send_header('Content-Disposition','inline; filename="caissa-book.pdf"')
                self.send_header('Accept-Ranges','bytes')
                self.send_header('Content-Length',str(end-start+1))
                self.send_header('Cache-Control','private, no-cache')
                if requested:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
                self.end_headers()
                if head:return
                handle.seek(start)
                remaining=end-start+1
                while remaining:
                    chunk=handle.read(min(65536,remaining))
                    if not chunk:break
                    self.wfile.write(chunk);remaining-=len(chunk)
        except (ValueError,FileNotFoundError):
            self.send_error(404,'Book not found')
        except (BrokenPipeError,ConnectionResetError):
            pass
        finally:
            api.library.release()

    def end_headers(self):
        if not self.path.startswith("/api/"):
            ext = os.path.splitext(self.path.split("?")[0])[1].lower()
            if ext in NO_CACHE or self.path in ("/", ""):
                self.send_header("Cache-Control", "no-cache")
            elif ext:
                self.send_header("Cache-Control", "public, max-age=%d" % LONG_CACHE_SECONDS)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()

    def log_message(self, fmt, *args):
        # A windowed build (PyInstaller console=False, launched without a console) has
        # sys.stdout set to None. Logging must never be able to take a request down with
        # it: an AttributeError here killed every response, health checks included.
        stream = sys.stdout
        if stream is None:
            return
        try:
            stream.write("%s %s\n" % (self.address_string(), fmt % args))
            stream.flush()
        except (OSError, ValueError, AttributeError):
            pass


def main():
    port = int(os.environ.get("PORT", "8000"))
    handler = partial(Handler, directory=ROOT)
    server = ThreadingHTTPServer(("0.0.0.0", port), handler)
    print("Caissa on http://0.0.0.0:%d" % port, flush=True)
    print("library: %s" % DATA_DIR, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopping", flush=True)
        server.server_close()


if __name__ == "__main__":
    main()
