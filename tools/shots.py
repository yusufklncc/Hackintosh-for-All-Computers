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
import zlib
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


def themes(keep=None):
    """What still wears the theme it was drawn in after the theme has changed.

    Two windows brought to the same place, one that started in the theme and
    one that changed to it: they have to be the same picture. Returns
    [(pane, theme, how much of it differs)], empty when none does."""
    import shutil
    import tempfile
    out = []
    subprocess.run(['dotnet', 'build', '-c', 'Release', '-v', 'q', '--nologo'], cwd=ROOT / 'gui',
                   check=True, stdout=subprocess.DEVNULL)
    with tempfile.TemporaryDirectory() as tmp:
        for to, other in (('light', 'dark'), ('dark', 'light')):
            got = {}
            for start in (to, other):
                folder = Path(tmp) / f'{start}-{to}'
                folder.mkdir()
                r = subprocess.run(['dotnet', str(ROOT / 'gui/bin/Release/net8.0/HackintoshEFIBuilder.dll'),
                                    '--shots', str(folder), '--theme', to, '--from', start,
                                    '--machine', str(ROOT / REPORT)], cwd=ROOT,
                                   env=dict(os.environ, DOTNET_ROLL_FORWARD='Major'),
                                   stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=240)
                if r.returncode:
                    raise SystemExit(f'{start} to {to}: exit {r.returncode}\n{(r.stdout + r.stderr)[-1200:]}')
                got[start] = folder
            for f in sorted(got[to].glob('*.png')):
                share = differs(f, got[other] / f.name)
                if share:
                    out.append((f.stem, f'{other} to {to}', share))
        if keep:
            shutil.copytree(tmp, keep, dirs_exist_ok=True)
    return out


def differs(a, b):
    """The share of two PNGs' bytes that are not the same, once unpacked."""
    def rows(p):
        data, at, idat = Path(p).read_bytes(), 8, b''
        while at < len(data):
            n = int.from_bytes(data[at:at + 4], 'big')
            kind = data[at + 4:at + 8]
            if kind == b'IHDR':
                head = data[at + 8:at + 8 + n]
            if kind == b'IDAT':
                idat += data[at + 8:at + 8 + n]
            at += 12 + n
        w, h = int.from_bytes(head[:4], 'big'), int.from_bytes(head[4:8], 'big')
        step = {2: 3, 6: 4}[head[9]]
        raw, out, prev = zlib.decompress(idat), bytearray(), bytearray(w * step)
        for y in range(h):
            f = raw[y * (w * step + 1)]
            line = bytearray(raw[y * (w * step + 1) + 1:(y + 1) * (w * step + 1)])
            for x in range(len(line)):
                left = line[x - step] if x >= step else 0
                up, corner = prev[x], prev[x - step] if x >= step else 0
                if f == 1:
                    line[x] = (line[x] + left) & 255
                elif f == 2:
                    line[x] = (line[x] + up) & 255
                elif f == 3:
                    line[x] = (line[x] + (left + up) // 2) & 255
                elif f == 4:
                    p = left + up - corner
                    pa, pb, pc = abs(p - left), abs(p - up), abs(p - corner)
                    line[x] = (line[x] + (left if pa <= pb and pa <= pc else up if pb <= pc else corner)) & 255
            out += line
            prev = line
        return out
    x, y = rows(a), rows(b)
    if len(x) != len(y):
        return 1.0
    return sum(abs(i - j) > 8 for i, j in zip(x, y)) / len(x)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--themes', action='store_true',
                    help='is anything left in the old theme when the theme changes?')
    ap.add_argument('--keep', metavar='DIR', help='with --themes: keep the pictures compared')
    a = ap.parse_args(argv)
    os.chdir(ROOT)
    if a.themes:
        left = themes(a.keep)
        for pane, how, share in left:
            print(f'  {pane}, {how}: {share:.2%} of it is not what it should be')
        print('  ' + ('that is left in the old theme' if left else 'every pane follows the theme'))
        return 1 if left else 0
    if a.check:
        wrong, moved = check()
        print(f'  {wrong or moved or "the pictures are of this window"}')
        return 1 if wrong else 0
    wrong = take()
    print(f'  {wrong or str(len(names())) + " pictures in " + str(FOLDER.relative_to(ROOT))}')
    return 1 if wrong else 0


if __name__ == '__main__':
    sys.exit(main())
