# Your lichess account

Connecting your lichess account does two things: it makes your own games easier to
import, and it makes your **private and unlisted studies** reachable at all. Without a
token, lichess will not admit an unlisted study exists.

## Connecting

1. **Settings → lichess account → Open lichess token page.** The link already asks for
   the right permissions.
2. The scopes requested are `study:read` and `preference:read`. Both are read-only —
   nothing here can play a game, write a study, or change your account.
3. Create the token, copy it, paste it into **Personal access token**, and choose
   **Connect account**.

The token is checked with lichess before it is stored, so a mistyped or expired token
fails immediately rather than silently later.

Once connected, the card says **Connected as *you***, and the **Account & connection**
tab carries a green dot so you can see the connection without opening the tab.

Being connected also changes what the rest of Caissa asks you for:

- **Import & sync → Fetch any player’s games** fills in your username and stops asking for a
  token at all — it says which account it will import as and uses the stored token.
- **Player lab → My prep** fills in your username the same way.
- Anywhere a lichess username is wanted, it is already filled in; typing over it is
  always allowed, and what you type is kept.

> **Where the token lives**
>
> In your local library's settings table, on your own disk. It is sent to lichess and
> nowhere else, and it is never handed back to the page: the generic settings endpoint
> refuses to read it, and the account endpoint reports only the username and scopes. Use
> **Forget this token** to remove it.
>
> A token that has been revoked on lichess's side shows as disconnected with the reason,
> rather than looking connected and failing on use.

## All your studies at once

**My lichess studies**, on **Import & sync** and **Study folders**, brings in every study on your
account, private and unlisted ones included. If the account is not connected yet, the same card
takes the token. Each study becomes its own collection, filed in a **Lichess studies** folder, and a
chapter opens from the side its author chose.

Studies can be found by position as soon as they arrive, unless you switch that off under
[Position search](database.md#position-search).

Run it again, or tick **Keep them in step with lichess**, and only studies that changed are read:

- new chapters are added and changed ones updated in place
- a chapter you have edited in Caissa is left exactly as you made it
- nothing is ever sent back to lichess, and nothing you delete there is deleted here

## Choosing studies

**Choose studies…** lists every study lichess will show your token, newest first, with
checkboxes. Use it to pool several studies in one collection or build a repertoire from them.

**Save chapters into** decides the filing. The default, *a collection per study named
after it*, is almost always what you want: pick a study called "john games" and you get a
collection called `john games`. Choose *one collection for all of them* to pool several
studies under a single name instead.

Chapters are saved with kind `studies`, so they stay out of the game database while
remaining fully searchable (choose **Study positions** in the database's Content
dropdown). Because that means they would not appear in the default view, the database
opens on the new collection as soon as the import finishes, so there is nothing to go
hunting for. Tick **Also build drillable repertoire lines** to run the same chapters
through the [repertoire importer](repertoire.md) in one pass.

A chapter you already have elsewhere in the library is
[linked](database.md#one-game-several-collections) rather than skipped, so a study that
collects games you have imported before still lists all of them.

A study that cannot be read — revoked access, or a chapter that exports nothing — is
reported by name and does not stop the others from importing. The whole import is one
undoable batch, listed under **Recent imports**.

## Keeping accounts up to date

Your linked account sits in the top corner of every page, with whether its games are up to date,
syncing, waiting or in trouble. Open it to see games and studies separately, and to **Sync now**. If it
says **Games not syncing**, the account is connected but nothing fetches its games: choose **Keep my games
up to date** there.

**Import & sync → My accounts** saves any lichess or chess.com account by name. For
lichess, Caissa offers to connect your account first: your own games then arrive at up to 60 a second
instead of 25. **Import without connecting** skips that. The first sync brings in the games you ask for, every later one only what was played
since, and it can run by itself while Caissa is open. Each account shows when it last synced
and what arrived.

The auto-import below is the older, lichess-only version of the same idea and needs a
connected account. Use one or the other: running both is harmless, since duplicates are
recognised, but pointless.

## Importing games automatically

**Settings → lichess account → Import my games as they are played** puts new games into
your library on their own. The server asks lichess, on the interval you choose, what has
been played since it last looked, and files the answer.

| Setting | What it does |
| --- | --- |
| How often | 5 minutes to twice a day. Fifteen minutes is a reasonable default. |
| Most games per check | a ceiling, so a marathon blitz session cannot flood a check |
| Collection | where they go — `My lichess games` by default |
| Rated games only | skips casual games |
| Make new games searchable by position after each import | keeps the position search current, so a game you just played turns up under **Library** and **History** on the analysis board |

**Check lichess now** runs a check immediately, whether or not the watcher is on.

> **Switching it on does not backfill**
>
> The window starts from the moment you enable it. Pulling in a decade of blitz because
> somebody ticked a box is not a welcome surprise, so history stays a deliberate act —
> use **Import & sync → Fetch any player’s games** for that.

Three details worth knowing:

- **Each check overlaps the last by ten minutes**, so a game that ended in the gap between
  checks is still caught. The repeat costs nothing: duplicates are recognised by lichess
  game id.
- **A failed check does not move the window forward.** If your connection drops, the next
  check asks for the same period again rather than skipping it.
- **Every run is an undoable batch**, listed under **Import & sync → Recent imports** as
  "Auto-import from lichess", so a run that brought in something you did not want can be
  taken back like any other import.

The watcher stops when you switch it off, when you forget the token, and when the app
closes. It never runs without a connected account.

## Importing your games

**Import & sync → Fetch any player’s games** takes a username and a maximum, or tick **Import
every game on the account** for the lot. There is no ceiling on that: the export is
streamed and written in batches rather than held in memory, progress is reported in the
corner of the window, and the whole thing is one undoable batch. An active account can be
tens of thousands of games and several minutes of download.

If your account is not connected, Caissa offers that first. Once it is, the stored token is used
automatically. lichess sends your own games at up to 60 a second with a token, another player's at 30,
and either at 25 without one.

lichess allows one download at a time, so studies asked for during a game import wait for it, say so,
and then start by themselves.

All lichess requests go through one throttled queue in the server: one request at a time,
with a shared cooldown after a `429`. Clicking "load" repeatedly cannot make it worse.
