# The website: download page and live lessons

Live at <https://caissa.hxr.life/>.

This folder is the whole of what gets deployed. It is a page that links to the
builds on GitHub Releases, the page a coach opens for a live lesson, and a standard-library
server for both. There is no engine, no database and no dependency.

```
deploy/
  index.html          the page
  assets/             the logo
  lesson.html         the lesson page
  js/ css/            copies from the app; run tools/sync_lesson.py after changing them
  serve.py            the server, standard library only
  lessons.py          the lessons themselves, in memory
  railway.json        start command and health check
  Procfile            the same, for hosts that read one
  requirements.txt    deliberately empty
```

## Deploying it

**Set the service's root directory to `deploy`.** On Railway that is
*Service → Settings → Source → Root Directory*. The host then builds and copies this
folder alone instead of the whole repository.

Nothing else is needed: `railway.json` supplies the start command, and the server binds
whatever `$PORT` the host provides.

### Live lessons

- **Run one instance.** Lessons are held in memory, so a second replica would not know about them.
- A deploy or restart ends any lesson under way. Nothing is stored.
- The **Lessons** page in Caissa uses `https://caissa.hxr.life` unless another address is set there.
- Anyone can start a lesson. There is a limit per address per hour, and on the number and size of lessons.

A static host such as GitHub Pages can serve the download page, but not lessons. Those need `serve.py`.

## Running it locally

```bash
python deploy/serve.py          # http://localhost:8000
```

## What it links to

Deploying the website does **not** build or upload Caissa.exe. To populate its download
button, run **Actions → Release → Run workflow**, enter a version such as `v2.2.0`,
and enable **Publish the downloads**. Alternatively push a `v*` version tag.
Wait for the Windows build and Publish jobs to finish. A manual run without Publish
only produces Actions artifacts, which are not public release downloads.

Windows uses a portable ZIP containing `Caissa/Caissa.exe` and its `_internal` folder.
Extract the entire ZIP and launch the executable. Distributing the executable alone
does not work: its web view, engine and assets are in the accompanying folder.
An installer is not needed for this layout, and updates retain the external library.

The page queries GitHub's latest published release and chooses an attached asset for
the visitor's platform. It shows a source-install fallback if no build exists.
On API failure it retains the Releases link so downloads remain reachable.

The page never hosts a binary. GitHub serves the selected release asset, so this page
stays the same size however large the builds become.

The asset names come from `.github/workflows/release.yml`. If you rename one there,
keep the platform token (`windows`, `macos`, or `linux`) in the filename so the page
can recognize it.
