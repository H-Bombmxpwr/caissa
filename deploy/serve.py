"""Serve the download page and live lessons. Standard library only: nothing to install.

This folder is deployed on its own: point the host's root directory at `deploy/`. The
application itself is a desktop program that reads your own disk, so none of it is here.
What is here is the page that links to the builds on GitHub, and the lesson page, where a
coach and a student share one board (see lessons.py). Lessons live in this process's
memory, so the service must run as a single instance.
"""
import json
import os
import sys
import urllib.parse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from lessons import Lessons, Refused

HERE = os.path.dirname(os.path.abspath(__file__))
LARGEST = 128 * 1024
LESSONS = Lessons()
# The lesson page shows what the other person typed, so nothing but its own files may run there.
LESSON_POLICY = ("default-src 'self'; connect-src 'self' https://lichess.org; img-src 'self' data:; "
                 "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
CACHE_FOREVER = ('.png', '.jpg', '.svg', '.ico', '.woff2')


class Handler(SimpleHTTPRequestHandler):
    timeout = 60                                    # a stalled connection gives its thread back

    # ---------- lessons ----------

    def _lesson(self):
        """Answer a lesson request, or say that this is not one."""
        url = urllib.parse.urlsplit(self.path)
        if url.path not in ('/api/lesson', '/api/lesson/act'):
            return False
        token = (self.headers.get('Authorization') or '').removeprefix('Bearer ')
        try:
            if self.command == 'GET' and url.path == '/api/lesson':
                after = urllib.parse.parse_qs(url.query).get('after', ['0'])[0]
                answer = LESSONS.look(token, int(after) if after.isdigit() else 0)
            elif self.command == 'DELETE' and url.path == '/api/lesson':
                answer = LESSONS.end(token)
            elif self.command == 'POST':
                body = self._body()
                answer = LESSONS.act(token, body) if url.path.endswith('/act') else LESSONS.start(
                    body, self.headers.get('X-Real-IP') or self.client_address[0])
            else:
                raise Refused(405, 'Not possible')
            self._json(200, answer)
        except Refused as err:
            self._json(err.status, {'error': str(err)})
        except (ValueError, TypeError, AttributeError, KeyError):
            self._json(400, {'error': 'That request could not be read'})
        except OSError:
            self.close_connection = True            # the page went away while it was waiting
        return True

    def _body(self):
        size = int(self.headers.get('Content-Length') or 0)
        if not 0 < size <= LARGEST:
            self.close_connection = True
            raise Refused(413, 'That is too large to share')
        body = json.loads(self.rfile.read(size))
        if not isinstance(body, dict):
            raise ValueError('not an object')
        return body

    def _json(self, status, value):
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        # The desktop app asks from its own address. The key in the header is what opens a
        # lesson, and no cookie is ever involved, so any origin may ask.
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, DELETE')
        self.send_header('Access-Control-Allow-Headers', 'Authorization, Content-Type')
        self.send_header('Access-Control-Max-Age', '86400')
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_GET(self):
        if self._lesson():
            return
        self.lesson_page = self.path.split('?')[0].rstrip('/') == '/lesson'
        if self.lesson_page:
            self.path = '/lesson.html'
        super().do_GET()

    def do_POST(self):
        if not self._lesson():
            self.send_error(405)

    do_DELETE = do_POST

    def end_headers(self):
        if getattr(self, 'lesson_page', False):
            self.send_header('Content-Security-Policy', LESSON_POLICY)
        # The page changes with every release; the logo does not.
        forever = self.path.lower().endswith(CACHE_FOREVER)
        self.send_header('Cache-Control', 'public, max-age=31536000, immutable'
                         if forever else 'no-cache')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        super().end_headers()

    def send_error(self, code, message=None, explain=None):
        # A tidied-up link like /download should land on the page. A request for a file
        # that is genuinely not here — /js/workspace.js, say — should still be a 404,
        # or a missing asset would quietly come back as a page of HTML.
        name = self.path.split('?')[0].rstrip('/').rsplit('/', 1)[-1]
        if code == 404 and '.' not in name:
            self.path = '/index.html'
            return SimpleHTTPRequestHandler.do_GET(self)
        return super().send_error(code, message, explain)

    def log_message(self, fmt, *args):
        sys.stderr.write('%s - %s\n' % (self.address_string(), fmt % args))


def main():
    port = int(os.environ.get('PORT', 8000))
    server = ThreadingHTTPServer(('0.0.0.0', port), partial(Handler, directory=HERE))
    print('Caissa site on http://0.0.0.0:%d' % port, flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
