"""Keep saved lichess and chess.com accounts up to date, fetching only what is new.

Each account remembers when it was last read to the end. A sync asks for games since
shortly before that, and the library drops the overlap by game id, so running it twice
costs a request and nothing else. A failed run leaves the cursor alone and is retried.
"""

import json
import threading
import time
import uuid
from datetime import datetime, timezone

from . import importers, lichess

KEY = "sync_accounts"
OPTIONS_KEY = "sync_options"
OVERLAP = 2 * 3600                       # a long game can end after a sync that began earlier
DEFAULT_OPTIONS = {"automatic": True, "minutes": 30, "index": True}
SERVICES = ("lichess", "chesscom")


class AccountSync:
    def __init__(self, library, token, study, import_lock):
        self.library = library
        self.token = token
        self.study = study
        self.import_lock = import_lock
        # Its own, not the one imports from the page use: they come and go meanwhile.
        self.progress = {"running": False, "started": 0}
        self.waiting = None
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.stopping = False
        self.thread = None
        self.current = None

    # ---------- what is stored ----------

    def accounts(self):
        try:
            return json.loads(self.library.setting(KEY) or "[]")
        except ValueError:
            return []

    def options(self):
        out = dict(DEFAULT_OPTIONS)
        try:
            out.update(json.loads(self.library.setting(OPTIONS_KEY) or "{}"))
        except ValueError:
            pass
        return out

    def _store(self, accounts):
        self.library.setting(KEY, json.dumps(accounts))

    def _update(self, ident, **changes):
        # Re-read under the lock: an account removed mid-sync must stay removed.
        with self.lock:
            accounts = self.accounts()
            for account in accounts:
                if account["id"] == ident:
                    account.update(changes)
            self._store(accounts)

    def status(self):
        return {"accounts": self.accounts(), "options": self.options(), "syncing": self.current,
                "waiting": self.waiting, "progress": dict(self.progress)}

    def set_options(self, changes):
        with self.lock:
            values = self.options()
            for flag in ("automatic", "index"):
                if flag in changes:
                    values[flag] = bool(changes[flag])
            if "minutes" in changes:
                values["minutes"] = max(5, min(1440, int(changes["minutes"])))
            self.library.setting(OPTIONS_KEY, json.dumps(values))
        self.apply()
        return self.status()

    def add(self, body):
        service = str(body.get("service", "")).lower()
        user = str(body.get("user", "")).strip()
        if service not in SERVICES:
            raise ValueError("Choose lichess or chess.com")
        if not user or not all(c.isalnum() or c in "-_" for c in user):
            raise ValueError("Enter the account's username")
        label = "chess.com" if service == "chesscom" else "lichess"
        history = str(body.get("history", "all"))
        now = int(time.time())
        cursor = {"all": 0, "year": now - 365 * 86400, "month": now - 31 * 86400, "new": now}.get(history)
        if cursor is None:
            raise ValueError("Choose how much history to bring in")
        with self.lock:
            accounts = self.accounts()
            if any(a["service"] == service and a["user"].lower() == user.lower() for a in accounts):
                raise ValueError("%s is already saved for %s" % (user, label))
            account = {"id": uuid.uuid4().hex[:12], "service": service, "user": user,
                       "collection": str(body.get("collection") or "").strip() or "%s (%s)" % (user, label),
                       "cursor": cursor, "last_synced": None, "last_added": 0, "last_error": None}
            accounts.append(account)
            self._store(accounts)
        self.apply()
        self.sync(account["id"])
        return self.status()

    def remove(self, ident):
        with self.lock:
            self._store([a for a in self.accounts() if a["id"] != ident])
        return self.status()

    # ---------- running ----------

    def sync(self, ident=None):
        """Start a sync in the background. Returns at once."""
        threading.Thread(target=self._sync_thread, args=(ident,), daemon=True, name="account-sync").start()
        return self.status()

    def _sync_thread(self, ident):
        try:
            self.run(ident)
        finally:
            self.library.close()

    def run(self, ident=None):
        added = 0
        for account in self.accounts():
            if ident and account["id"] != ident:
                continue
            if self.stopping:
                break
            added += self._one(account)
        return added

    def _one(self, account):
        # Shares the importer's lock: two downloads at once would break lichess' one
        # request at a time rule and garble the progress card.
        self.waiting = account["id"]
        try:
            while not self.import_lock.acquire(timeout=1):
                if self.stopping:
                    return 0
        finally:
            self.waiting = None
        # The wait can be long: the account may have been removed, or read by another run.
        now = next((a for a in self.accounts() if a["id"] == account["id"]), None)
        if now is None or now.get("last_synced") != account.get("last_synced"):
            self.import_lock.release()
            return 0
        started, batch, result = int(time.time()), None, None
        self.current = account["id"]
        progress = self.progress = {
            "running": True, "started": time.time(), "label": account["user"], "done": 0, "total": 0,
            "added": 0, "duplicates": 0, "skipped": 0, "error": None, "batch_id": None}
        try:
            batch = self.library.begin_import("Sync " + account["user"])
            since = max(0, int(account.get("cursor") or 0) - OVERLAP)
            if account["service"] == "lichess":
                if not since:
                    progress["total"] = lichess.count_user_games(account["user"], self.token())
                result = lichess.import_all_user_games(
                    self.library, account["user"], account["collection"], token=self.token(),
                    since=since * 1000 or None, progress=lambda done: progress.update(done=done))
            else:
                day = datetime.fromtimestamp(since, timezone.utc).strftime("%Y-%m-%d") if since else None
                result = importers.chesscom(self.library, account["user"], account["collection"], 0, since=day,
                                            progress=lambda done, part, parts: progress.update(
                                                done=done, part=part, parts=parts, unit="month"))
            self._update(account["id"], cursor=started, last_synced=started,
                         last_added=result["added"], last_error=None)
            progress.update(added=result["added"], duplicates=0, skipped=result.get("skipped", 0))
        except Exception as err:                            # noqa: BLE001 - reported on the account
            message = "No such account" if isinstance(err, FileNotFoundError) else str(err) or type(err).__name__
            self._update(account["id"], last_error=message, last_checked=started)
            progress["error"] = message
        finally:
            if batch:
                self.library.end_import(batch)
            progress["running"] = False
            self.current = None
            self.import_lock.release()
        if result and result["added"] and self.options()["index"]:
            try:
                self.study.index(account["collection"])
            except (ValueError, KeyError):
                pass                                        # one index at a time; the next sync catches up
        return result["added"] if result else 0

    # ---------- the timer ----------

    def apply(self):
        wanted = self.options()["automatic"] and bool(self.accounts())
        if wanted and not (self.thread and self.thread.is_alive()):
            self.stopping = False
            self.wake.clear()
            self.thread = threading.Thread(target=self._loop, daemon=True, name="account-sync-timer")
            self.thread.start()
        elif not wanted:
            self.wake.set()

    def _loop(self):
        try:
            # Due accounts are read shortly after launch rather than during it.
            pause = 20
            while not self.wake.wait(pause):
                options = self.options()
                if not options["automatic"]:
                    break
                due = time.time() - options["minutes"] * 60
                for account in self.accounts():
                    if max(account.get("last_synced") or 0, account.get("last_checked") or 0) <= due:
                        self._one(account)
                pause = 60
        finally:
            self.library.close()

    def stop(self):
        self.stopping = True
        self.wake.set()
