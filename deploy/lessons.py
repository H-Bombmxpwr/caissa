"""Live lessons: one shared board between a coach and a student, held in memory.

A lesson is a room with two keys, one for each side. Whoever starts it keeps one and sends
the other as a link. There are no accounts and nothing is written to disk: a lesson that
nobody has open is forgotten, and so is everything when the service restarts.

The rules of chess are not here. Both pages replay the moves and drop what is not legal, so
the worst a tampered page can do is confuse the two people who share its lesson.
"""
import hmac
import re
import secrets
import threading
import time

ROLES = ('coach', 'student')
ROOMS, GAMES, NODES, CHAT, SHAPES = 400, 40, 2000, 200, 40
IDLE, LONGEST = 2 * 3600, 12 * 3600         # seconds without anybody there; seconds in all
UNJOINED = 45 * 60                          # a link nobody has followed
WAIT = 20                                   # how long a page's question may stay open
NEW_PER_HOUR = 20                           # lessons one address may start
MOVE = re.compile(r'[a-h][1-8][a-h][1-8][qrbn]?')
SQUARE = re.compile(r'[a-h][1-8]')
FEN = re.compile(r'[pnbrqkPNBRQK1-8/]{15,75} [wb] (?:-|[KQkq]{1,4}) (?:-|[a-h][36])(?: \d{1,3} \d{1,4})?')
BRANDS = ('green', 'red', 'blue', 'yellow')


class Refused(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def text(value, size):
    return re.sub(r'[\x00-\x1f\x7f]+', ' ', str(value or '')).strip()[:size]


def whole(value, low, high):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise Refused(400, 'That does not fit this lesson')
    return value


class Room:
    def __init__(self, owner, name):
        self.id, self.owner = secrets.token_hex(5), owner
        self.keys = {role: secrets.token_urlsafe(24) for role in ROLES}
        self.names = {role: '' for role in ROLES}
        self.names[owner] = name
        self.change = threading.Condition()
        self.rev, self.started, self.ended = 1, time.time(), False
        self.seen = {role: 0.0 for role in ROLES}
        self.waiting = {role: 0 for role in ROLES}
        self.control, self.question, self.chat = 'both', None, []
        self.games, self.current = [self.game({})], 0

    # ---------- what is on the board ----------

    @staticmethod
    def game(body):
        fen = str(body.get('fen') or '')
        if fen and not FEN.fullmatch(fen):
            raise Refused(400, 'That position could not be read')
        nodes, given = [], body.get('nodes') or []
        if not isinstance(given, list) or len(given) > NODES:
            raise Refused(400, 'That game is too long to share')
        for i, node in enumerate(given):
            if not isinstance(node, list) or len(node) != 2 or not MOVE.fullmatch(str(node[1])):
                raise Refused(400, 'That game could not be read')
            nodes.append([whole(node[0], -1, i - 1), str(node[1])])
        return {'title': text(body.get('title'), 120) or 'Empty board', 'sub': text(body.get('sub'), 160), 'fen': fen,
                'nodes': nodes, 'at': -1, 'shapes': {}}

    def below(self, nodes, start):
        """Every move that follows from one place, that place not included."""
        found = set()
        for i, node in enumerate(nodes):
            if node and (node[0] == start or node[0] in found):
                found.add(i)
        return found

    def hidden(self):
        """What the student must not see while a question is being asked."""
        q = self.question
        if not q:
            return set()
        nodes = self.games[q['game']]['nodes']
        return {i for i in self.below(nodes[:q['mark']], q['at']) if i not in q['shown']}

    def view(self, role):
        now, game = time.time(), self.games[self.current]
        hide = self.hidden() if role == 'student' else set()
        return {
            'rev': self.rev, 'role': role, 'owner': role == self.owner, 'names': self.names, 'control': self.control,
            'here': {r: bool(self.waiting[r]) or now - self.seen[r] < 8 for r in ROLES},
            'joined': {r: self.seen[r] > 0 for r in ROLES},
            'question': self.question and {'text': self.question['text'], 'at': self.question['at']},
            'games': [{'title': g['title'], 'sub': g['sub']} for g in self.games], 'current': self.current,
            'game': {'fen': game['fen'], 'at': game['at'], 'nodes': [None if i in hide else n for i, n in enumerate(game['nodes'])],
                     'shapes': {k: v for k, v in game['shapes'].items() if int(k) not in hide}},
            'chat': self.chat}

    # ---------- what the two of them do ----------

    def act(self, role, body):
        what, game = body.get('do'), self.games[self.current]
        steer = role == self.control or self.control == 'both'
        if what in ('move', 'goto', 'shapes', 'cut', 'open', 'load') and not steer:
            raise Refused(403, 'Your coach has the board at the moment' if role == 'student' else 'The student has the board')
        if role == 'student' and (what in ('control', 'question') or self.question and what in ('open', 'load', 'share', 'cut')):
            raise Refused(403, 'Only the coach can do that' if what in ('control', 'question') else 'Answer the question first')
        if what == 'move':
            parent, uci = whole(body.get('at'), -1, len(game['nodes']) - 1), str(body.get('uci'))
            if not MOVE.fullmatch(uci) or parent >= 0 and not game['nodes'][parent] or role == 'student' and parent in self.hidden():
                raise Refused(400, 'That move does not fit the position')
            same = next((i for i, n in enumerate(game['nodes']) if n and n[0] == parent and n[1] == uci), None)
            if same is None:
                if len(game['nodes']) >= NODES:
                    raise Refused(400, 'This game has as many moves as a lesson can hold')
                game['nodes'].append([parent, uci])
                same = len(game['nodes']) - 1
            elif self.question and same in self.hidden():
                self.question['shown'].add(same)                # found by playing it, which is the point
            game['at'] = same
        elif what == 'goto':
            at = whole(body.get('at'), -1, len(game['nodes']) - 1)
            if at >= 0 and not game['nodes'][at] or role == 'student' and at in self.hidden():
                raise Refused(400, 'That move is not there any more')
            game['at'] = at
        elif what == 'cut':
            at = whole(body.get('at'), 0, len(game['nodes']) - 1)
            if not game['nodes'][at]:
                return
            gone, up = self.below(game['nodes'], at) | {at}, game['nodes'][at][0]
            if self.question and self.question['game'] == self.current and self.question['at'] in gone:
                self.question = None
            for i in gone:
                game['nodes'][i] = None
                game['shapes'].pop(str(i), None)
            if game['at'] in gone:
                game['at'] = up
        elif what == 'shapes':
            drawn = []
            for s in (body.get('shapes') or [])[:SHAPES]:
                places = {k: str(s[k]) for k in ('square', 'from', 'to') if s.get(k)}
                if s.get('brand') not in BRANDS or set(places) not in ({'square'}, {'from', 'to'}) \
                        or not all(SQUARE.fullmatch(v) for v in places.values()):
                    raise Refused(400, 'That drawing could not be read')
                drawn.append({**places, 'brand': s['brand']})
            key = str(game['at'])
            if drawn:
                game['shapes'][key] = drawn
            else:
                game['shapes'].pop(key, None)
        elif what in ('load', 'share'):
            if len(self.games) >= GAMES:
                raise Refused(400, 'This lesson already has %d games' % GAMES)
            self.games.append(self.game(body))
            if what == 'load':
                self.current, self.question = len(self.games) - 1, None
        elif what == 'open':
            self.current, self.question = whole(body.get('game'), 0, len(self.games) - 1), None
        elif what == 'control':
            if body.get('who') not in ROLES + ('both',):
                raise Refused(400, 'Choose who has the board')
            self.control = body['who']
        elif what == 'question':
            if body.get('on'):
                self.question = {'text': text(body.get('text'), 300), 'game': self.current, 'at': game['at'],
                                 'mark': len(game['nodes']), 'shown': set()}
                self.control = 'student'
            else:
                self.question, self.control = None, 'both'
        elif what == 'chat':
            said = text(body.get('text'), 500)
            if said:
                self.chat = (self.chat + [{'who': role, 'text': said}])[-CHAT:]
        elif what == 'name':
            self.names[role] = text(body.get('name'), 40)
        else:
            raise Refused(400, 'Unknown action')


class Lessons:
    def __init__(self, clock=time.time):
        self.rooms, self.lock, self.recent, self.clock = {}, threading.Lock(), {}, clock

    def _sweep(self):
        now = self.clock()
        for ident, room in list(self.rooms.items()):
            last = max(room.seen.values()) or room.started
            alone = not all(room.seen.values())
            if room.ended or now - room.started > LONGEST or not any(room.waiting.values()) and \
                    now - last > (UNJOINED if alone else IDLE):
                del self.rooms[ident]
        self.recent = {who: times for who, times in ((w, [t for t in ts if now - t < 3600]) for w, ts in self.recent.items()) if times}

    def start(self, body, address):
        role = body.get('role')
        if role not in ROLES:
            raise Refused(400, 'Say whether you are the coach or the student')
        with self.lock:
            self._sweep()
            times = self.recent.setdefault(address, [])
            if len(times) >= NEW_PER_HOUR:
                raise Refused(429, 'Too many lessons started from here. Try again in an hour.')
            if len(self.rooms) >= ROOMS:
                raise Refused(503, 'Every lesson room is in use. Try again a little later.')
            room = Room(role, text(body.get('name'), 40))
            times.append(self.clock())
            self.rooms[room.id] = room
        other = ROLES[1 - ROLES.index(role)]
        return {'id': room.id, 'role': role, 'key': room.keys[role], 'invite': room.keys[other]}

    def _enter(self, token):
        ident, _, key = str(token or '').partition('.')
        room = self.rooms.get(ident)
        role = next((r for r in ROLES if room and hmac.compare_digest(room.keys[r].encode(), key.encode('utf-8', 'replace'))), None)
        if not role or room.ended:
            raise Refused(404, 'This lesson has ended, or the link is not complete')
        return room, role

    def look(self, token, after=0, wait=WAIT):
        """The lesson as this side sees it, as soon as it differs from what the page has."""
        room, role = self._enter(token)
        with room.change:
            if not room.seen[role]:
                room.rev += 1
                room.change.notify_all()
            room.seen[role] = time.time()
            # A page left open in many tabs must not use up every thread there is.
            if room.rev <= after and room.waiting[role] < 3:
                room.waiting[role] += 1
                try:
                    room.change.wait_for(lambda: room.rev > after or room.ended, wait)
                finally:
                    room.waiting[role] -= 1
            room.seen[role] = time.time()
            if room.ended:
                raise Refused(404, 'This lesson has ended')
            return room.view(role)

    def act(self, token, body):
        room, role = self._enter(token)
        with room.change:
            room.act(role, body)
            room.seen[role] = time.time()
            room.rev += 1
            room.change.notify_all()
            return room.view(role)

    def end(self, token):
        room, role = self._enter(token)
        if role != room.owner:
            raise Refused(403, 'Only the person who started the lesson can end it')
        with room.change:
            room.ended = True
            room.change.notify_all()
        with self.lock:
            self.rooms.pop(room.id, None)
        return {'ended': True}
