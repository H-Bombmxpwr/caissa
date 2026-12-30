"""Position search: which games can be found by position, and keeping it that way.

Each game has to be read through once before it can be found by a position in it. The
reader sees one figure for the library and one switch each for games and studies; the
work itself is Study's.
"""

# A bigger pile than this is only read when asked for: it takes a while and a lot of disk.
AUTO_LIMIT = 20000


class PositionSearch:
    def __init__(self, library, study, sync, study_sync):
        self.library = library
        self.study = study
        self.sync = sync
        self.study_sync = study_sync

    def automatic(self):
        return {"games": bool(self.sync.options()["index"]),
                "studies": bool(self.study_sync.options().get("index", True))}

    def _bases(self):
        # An attached reference base is left out for good: ten million games would be
        # hundreds of millions of positions.
        return {r[0] for r in self.library.connect().execute("SELECT collection_id FROM reference_bases")}

    def _games(self):
        """Every game this covers, once each however many collections it is filed in."""
        bases = self._bases()
        own = sum(c["games"] - c["linked"] for c in self.library.collections() if c["id"] not in bases)
        if not bases:
            return own
        return own + self.library.connect().execute(       # the ones carved out of a base
            "SELECT COUNT(DISTINCT l.game_id) FROM game_collections l JOIN games g ON g.id=l.game_id "
            "WHERE g.collection_id IN (%s)" % ",".join("?" * len(bases)), list(bases)).fetchone()[0]

    def _collections(self):
        bases = self._bases()
        for c in self.library.collections():
            if c["games"] and c["id"] not in bases:
                ready = min(c["games"], c.get("indexed_games", 0))
                yield {"id": c["id"], "name": c["name"], "kind": c["kind"], "games": c["games"], "ready": ready,
                       "missing": c["games"] - ready}

    def status(self):
        held = sorted(self._collections(), key=lambda c: (-c["missing"], c["name"].lower()))
        games, unreadable = self._games(), len(self.study.unreadable)
        missing = max(0, games - self.library.indexed_total()) if any(c["missing"] for c in held) else 0
        return {"games": games, "missing": max(0, missing - unreadable),
                "unreadable": min(missing, unreadable), "collections": held, "automatic": self.automatic(),
                "limit": AUTO_LIMIT, "state": self.study.state.copy()}

    def set_automatic(self, changes):
        if "games" in changes:
            self.sync.set_options({"index": changes["games"]})
        if "studies" in changes:
            self.study_sync.set_options({"index": changes["studies"]})
        self.catch_up()
        return self.status()

    def catch_up(self):
        """Read whatever has arrived or changed, where the reader wants that done by itself."""
        wanted = self.automatic()
        self._read([c for c in self._collections() if c["missing"] <= AUTO_LIMIT
                    and wanted["games" if c["kind"] == "games" else "studies"]])
        return self.status()

    def read(self, collection=None):
        """Read one collection, or everything. Asked for by hand, so failures are tried again."""
        self.study.unreadable.clear()
        self._read([c for c in self._collections() if collection is None or c["id"] == int(collection)])
        return self.status()

    def _read(self, collections):
        behind = [c for c in collections if c["missing"]]
        if behind:
            self.study.index_later([c["id"] for c in behind], behind[0]["name"] if len(behind) == 1 else "Your library")
