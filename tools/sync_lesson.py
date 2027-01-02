"""Copy what the lesson page shares with the app into deploy/, which is hosted on its own.

    python tools/sync_lesson.py           # copy
    python tools/sync_lesson.py --check   # only say whether anything differs

tests/test_lessons.py runs the check, so the two cannot drift apart unnoticed.
"""
import filecmp
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ['js/engine.js', 'js/pgn.js', 'js/board.js', 'js/lesson.js', 'js/lesson-page.js',
         'css/style.css', 'css/lesson.css', 'css/lesson-page.css'] + \
    ['assets/piece/cburnett/%s%s.svg' % (c, p) for c in 'wb' for p in 'KQRBNP']


def stale():
    return [f for f in FILES if not (ROOT / 'deploy' / f).is_file()
            or not filecmp.cmp(ROOT / f, ROOT / 'deploy' / f, shallow=False)]


def main():
    found = stale()
    if '--check' not in sys.argv:
        for name in found:
            (ROOT / 'deploy' / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, ROOT / 'deploy' / name)
    print('\n'.join(found) or 'Nothing to copy')
    return 1 if found and '--check' in sys.argv else 0


if __name__ == '__main__':
    sys.exit(main())
