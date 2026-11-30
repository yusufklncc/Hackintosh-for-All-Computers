"""Changing a config.plist somebody has edited since, and keeping the edits.

A community driver is put in and taken out by making the config again from the
one kept from before any of them. That is right about the drivers and wrong
about everything else: the build itself tells people to put their own ROM in
that file, and taking a driver out put the placeholder back. So there are three
configs - what this program wrote, what is there now, and what it would write -
and what differs between the first two is the person's.
"""
MISSING = object()
# what an entry of a list is, in OpenCore's lists of dictionaries
NAMES = ('BundlePath', 'Path', 'Identifier')


def _name(entries):
    """The key that names every one of them, or None."""
    for key in NAMES:
        values = [e.get(key) for e in entries if isinstance(e, dict)]
        if len(values) == len(entries) and all(isinstance(v, str) and v for v in values) \
                and len(set(values)) == len(values):
            return key
    return None


def _after(order, wanted):
    """`order` with what only `wanted` has, each after the one it follows there."""
    out = list(order)
    before = None
    for k in wanted:
        if k not in out:
            out.insert(out.index(before) + 1 if before in out else len(out), k)
        before = k
    return out


def _lists(base, mine, theirs):
    key = next((k for k in NAMES if all(not part or _name(part) == k for part in (base, mine, theirs))
                and any((base, mine, theirs))), None)
    if key is None:
        return mine
    b, m, t = ({e[key]: e for e in part} for part in (base, mine, theirs))
    shared = [k for k in b if k in m]
    moved = [k for k in m if k in b] != shared
    order = _after(m, t) if moved else _after(t, m)
    out = []
    for k in order:
        got = merge(b.get(k, MISSING), m.get(k, MISSING), t.get(k, MISSING))
        if got is not MISSING:
            out.append(got)
    return out


def merge(base, mine, theirs, key=''):
    """theirs, with what changed from base to mine. Where both changed, mine."""
    if type(mine) is type(base) and mine == base:
        return theirs
    if type(theirs) is type(base) and theirs == base:
        return mine
    if isinstance(mine, dict) and isinstance(theirs, dict):
        base = base if isinstance(base, dict) else {}
        out = {}
        for k in _after(theirs, mine):
            got = merge(base.get(k, MISSING), mine.get(k, MISSING), theirs.get(k, MISSING), k)
            if got is not MISSING:
                out[k] = got
        return out
    if isinstance(mine, list) and isinstance(theirs, list):
        return _lists(base if isinstance(base, list) else [], mine, theirs)
    if key == 'boot-args' and all(isinstance(v, str) for v in (mine, theirs)):
        was = base.split() if isinstance(base, str) else []
        ours, new = mine.split(), theirs.split()
        return ' '.join([a for a in ours if a not in was or a in new]
                        + [a for a in new if a not in was and a not in ours])
    return mine
