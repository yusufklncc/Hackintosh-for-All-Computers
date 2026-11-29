"""The pictures of the window that the README and the site show.

    python3 tools/shots.py            # build the window and take them all
    python3 tools/shots.py --check    # are the ones here of this window?

They used to be taken by hand and went three months stale: OpenCore 1.0.7, a
menu that no longer existed, and "Network: never" beside an updater. So the
window takes them itself, of a real laptop's report, in both themes at twice
the size, and the record beside them says what they are of. name.png is dark,
name-light.png light. What the pages cannot survive - another OpenCore, a
missing picture - fails the self-test; a window that has changed since is said.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / 'Resources' / 'App'
RECORD = FOLDER / 'shots.json'
PANES = ('machine', 'builder', 'built', 'usb', 'hardware', 'community', 'kexts', 'about')
REPORT = 'tools/fixtures/thinkpad-e570.json'


def names():
    return [f'{p}{s}.png' for p in PANES for s in ('', '-light')]


def window_hash():
    """What the window is drawn from: its views and its styles."""
    h = hashlib.sha256()
    for f in sorted((ROOT / 'gui' / 'Views').glob('*')) + [ROOT / 'gui' / 'App.axaml']:
        h.update(f.name.encode() + b'\0' + f.read_bytes().replace(b'\r\n', b'\n') + b'\0')
    return h.hexdigest()


def check():
    """(what is wrong, what has moved since they were taken)."""
    sys.path.insert(0, str(ROOT / 'tools'))
    import inventory
    missing = [n for n in names() if not (FOLDER / n).exists()]
    if missing or not RECORD.exists():
        return f'missing: {", ".join(missing) or RECORD.name}', ''
    taken = json.loads(RECORD.read_text(encoding='utf-8'))
    changed = [n for n in names()
               if hashlib.sha256((FOLDER / n).read_bytes()).hexdigest() != taken['files'].get(n)]
    if changed:
        return f'not the files that were taken: {", ".join(changed)}', ''
    now = inventory.opencore_version()
    if taken['opencore'] != now:
        return f'taken of OpenCore {taken["opencore"]}, this is {now}', ''
    return '', '' if taken['window'] == window_hash() else 'the window has changed since they were taken'


def take():
    env = dict(os.environ, DOTNET_ROLL_FORWARD='Major')
    subprocess.run(['dotnet', 'build', '-c', 'Release', '-v', 'q', '--nologo'], cwd=ROOT / 'gui', check=True)
    FOLDER.mkdir(parents=True, exist_ok=True)
    for theme in ('dark', 'light'):
        r = subprocess.run(['dotnet', str(ROOT / 'gui/bin/Release/net8.0/HackintoshEFIBuilder.dll'),
                            '--shots', str(FOLDER), '--theme', theme, '--machine', str(ROOT / REPORT)],
                           cwd=ROOT, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=420)
        if r.returncode:
            return f'{theme}: exit {r.returncode}\n{(r.stdout + r.stderr)[-1500:]}'
    sys.path.insert(0, str(ROOT / 'tools'))
    import inventory
    RECORD.write_text(json.dumps({
        'report': REPORT, 'opencore': inventory.opencore_version(), 'window': window_hash(),
        'files': {n: hashlib.sha256((FOLDER / n).read_bytes()).hexdigest() for n in names()},
    }, indent=1) + '\n', encoding='utf-8')
    return ''


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args(argv)
    os.chdir(ROOT)
    if a.check:
        wrong, moved = check()
        print(f'  {wrong or moved or "the pictures are of this window"}')
        return 1 if wrong else 0
    wrong = take()
    print(f'  {wrong or str(len(names())) + " pictures in " + str(FOLDER.relative_to(ROOT))}')
    return 1 if wrong else 0


if __name__ == '__main__':
    sys.exit(main())
