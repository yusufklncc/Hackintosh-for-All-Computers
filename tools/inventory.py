"""What this repository carries, as values.

Two documents a front end can draw: the kexts that are vendored here, and the
standing facts about the program itself. Both are read from the same files the
build reads, so a number on a screen cannot drift from the tree it describes -
the window used to carry "OpenCore 1.0.6" and "41 kexts" written by hand, and
both were wrong.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deviceids
import ocgen
import oclptable
import provenance
import detect
import recovery
import summary
import thirdparty

# One list, named once. It was written twice - the argument parser's and the
# dispatch table's - and they drifted the first time a document was added.
WHAT = ('kexts', 'about', 'devices', 'recovery', 'community', 'efi')

LOCK = Path('vendor/kexts.lock')
CATALOGUE = Path('profiles/catalogue.toml')
SHIPPED = Path('EFI/OC/Kexts')
OPENCORE = Path('vendor/opencore')
LICENCE = Path('LICENSE')
HARDWARE = Path('data/hardware.toml')


def opencore_version():
    """The version vendored here, which is the directory it lives in."""
    if not OPENCORE.is_dir():
        return None
    versions = sorted(p.name for p in OPENCORE.iterdir() if p.is_dir())
    return versions[-1] if versions else None


def _roles():
    """kext -> what it drives, from the table generated out of the kexts."""
    out = {}
    if not HARDWARE.exists():
        return out
    for d in ocgen.read_toml(HARDWARE).get('driver', []):
        entry = out.setdefault(d['kext'], {'roles': [], 'labels': [], 'devices': 0})
        if d['role'] not in entry['roles']:
            entry['roles'].append(d['role'])
        if d['label'] not in entry['labels']:
            entry['labels'].append(d['label'])
        entry['devices'] += len(d.get('ids', []))
    return out


def kexts():
    """Every vendored kext, with where it came from and what it drives.

    A kext with no row in the hardware table is not an omission: the table is
    generated from the kexts that bind to a device id, and several of these -
    Lilu, VirtualSMC - bind to nothing and are there for the ones that do."""
    if not LOCK.exists():
        return {'t': 'kexts', 'kexts': []}
    roles = _roles()
    # what each one is for, in its own project's words, and the group the
    # pane files it under: data/kextroles.toml says where each sentence is from
    told = ocgen.read_toml(KEXTROLES)['kext'] if KEXTROLES.exists() else {}
    out = []
    for bundle in sorted(ocgen.read_toml(LOCK)['kext']):
        facts = summary.kext_facts(bundle)
        drives = roles.get(bundle)
        said = told.get(bundle, {})
        out.append({
            **facts,
            'roles': drives['roles'] if drives else [],
            'label': ', '.join(drives['labels']) if drives else None,
            'devices': drives['devices'] if drives else 0,
            'group': said.get('group', 'Other'),
            'said': said.get('said', ''),
            # the project's line rather than one about this kext
            'said_of_project': bool(said.get('project')),
        })
    order = {g: i for i, g in enumerate(KEXT_GROUPS)}
    out.sort(key=lambda k: (order.get(k['group'], len(order)), k['bundle'].lower()))
    return {'t': 'kexts', 'kexts': out}


KEXTROLES = Path('data/kextroles.toml')
KEXT_GROUPS = ('Core', 'Graphics', 'Audio', 'Network', 'Bluetooth', 'Input', 'USB',
               'Storage', 'Sensors and power', 'Other')


CATEGORIES = ('Ethernet', 'Wi-Fi', 'Bluetooth', 'Trackpad', 'Graphics',
              'Audio', 'Card reader', 'Mac')

ROLE_CATEGORY = {'ethernet': 'Ethernet', 'wifi': 'Wi-Fi',
                 'bluetooth': 'Bluetooth', 'trackpad': 'Trackpad'}


# The tables were written at different times and say the same thing two ways.
# A filter offering both "works" and "supported" asks the reader to know that.
ONE_WORD = {'works': 'supported', 'works-spoofed': 'spoofed'}


def _entry(category, ident, name, note, vendor=None, kext=None, macos=None,
           status='supported'):
    """One row. `status` is its own field, not the first word of a sentence.

    It was inside the note - "works, Polaris 10 and 20 series" - which reads
    fine and cannot be filtered on or coloured. A catalogue of seven hundred
    rows where the verdict is prose is a catalogue nobody can scan."""
    return {'category': category, 'id': ident, 'name': name, 'vendor': vendor,
            'kext': kext, 'note': note, 'macos': macos,
            'status': ONE_WORD.get(status, status)}


def devices():
    """Everything this repository has a name and a verdict for, as a flat list.

    One row per device, in one shape, so a front end can search and filter it
    without knowing which table each row came from. The tables themselves stay
    where they are: this reads them, it does not become a second copy of them.

    An id the upstream name lists do not carry keeps its id as its name. That
    is not a gap in what this repository drives - the kext still matches it -
    only in what anybody has written down about what to call it."""
    named, vendor_names = deviceids.names(), deviceids.vendors()

    def called(ident):
        return named.get(ident.lower()), vendor_names.get(ident.split(':')[0].lower())

    out = []

    # what the kexts themselves bind to, read out of the kexts
    for driver in ocgen.read_toml(HARDWARE).get('driver', []):
        category = ROLE_CATEGORY.get(driver['role'])
        if not category:
            continue
        for ident in driver['ids']:
            name, vendor = called(ident)
            # a kext here binds to this id: that is the whole claim
            out.append(_entry(category, ident, name or ident, driver['label'],
                              vendor=vendor, kext=driver['kext']))

    graphics = ocgen.read_toml(Path('data/gpu.toml'))
    import community
    drivers = community.graphics()
    # cards no Apple driver runs and somebody else's does, by the id the
    # driver itself names - the Arc rows, which the guide's table never had -
    # and every other device a shown community driver declares
    for d in drivers:
        for card in d.get('card', []):
            _, vendor = called(card['id'])
            out.append(_entry('Graphics', card['id'], card['name'],
                              f"{d['name']}, {d['stage']}"
                              + ('' if card.get('tested') else ', not yet run on it'),
                              vendor=vendor, status='third-party'))
    category = {'graphics': 'Graphics', 'wifi': 'Wi-Fi', 'bluetooth': 'Bluetooth',
                'ethernet': 'Ethernet'}
    for d in community.shown():
        if d.get('kind') != 'device' or d.get('card'):
            continue
        for ident in d.get('ids', []):
            name, vendor = called(ident)
            out.append(_entry(category.get(d['role'], d['role'].title()), ident,
                              name or ident, f"{d['name']}, {d['stage']}",
                              vendor=vendor, status='third-party'))
    for card in graphics.get('card', []):
        # the guide's own model name, not the upstream one: nine cards share
        # the id 1002:67df and the upstream list calls all nine "Ellesmere
        # [Radeon RX 470/480/570/580/590]". The model is the thing somebody is
        # looking for.
        _, vendor = called(card['id'])
        note = card['status']
        if card.get('family'):
            note = f"{card['status']}, {card['family']}"
        patched = oclptable.for_card_family(card.get('family') or '')
        top = oclptable.upper_bound()
        out.append(_entry('Graphics', card['id'], card.get('name') or card['id'],
                          card.get('family') or '', vendor=vendor,
                          status=card['status'],
                          macos=({'from': None, 'to': None, 'oclp': patched['from'],
                                  'oclp_to': top[1] if top else None}
                                 if patched else None)))
    for family in graphics.get('family', []):
        out.append(_entry('Graphics', family.get('vendor'), family.get('label')
                          or family.get('match'), family.get('note') or '',
                          status=family['status']))
    for family in graphics.get('nvidia', []):
        span = ('never supported' if family['status'] != 'works'
                else f"macOS {family['lowest_name']} {family['lowest_version']} to "
                     f"{family['highest_name']} {family['highest_version']}")
        short = family['name'].split(' Series')[0].split('(')[0].strip()
        # a row per card, the way the AMD table reads. The page names no device
        # ids for NVIDIA, so the chip family stands in the id column - it is
        # what the verdict is actually keyed on.
        patched = (oclptable.for_nvidia(family['chips'][0])
                   if family['chips'] else None)
        if patched:
            span += f", OCLP from macOS {patched['from']}"
        top = oclptable.upper_bound()
        macos = (None if family['status'] != 'works' else
                 {'from': family['lowest_version'], 'to': family['highest_version'],
                  'oclp': patched['from'] if patched else None,
                  'oclp_to': top[1] if (patched and top) else None})
        # Turing and newer: no Apple driver, but NullMoth's runs them. The row
        # says so rather than leaving "unsupported" as the whole story.
        other = next((d for d in drivers
                      if set(d.get('chips', [])) & set(family['chips'])), None)
        status, note = family['status'], short
        if other and family['status'] != 'works':
            status = 'third-party'
            note = f"{short}; {other['name']}, {other['stage']}, {other['macos']}"
        for card in family['cards']:
            out.append(_entry('Graphics', ', '.join(family['chips']), card, note,
                              vendor='NVIDIA Corporation', macos=macos,
                              status=status))
        if not family['cards']:
            out.append(_entry('Graphics', ', '.join(family['chips']),
                              family['name'], short, vendor='NVIDIA Corporation',
                              macos=macos, status=family['status']))
    for igpu in graphics.get('igpu', []):
        patched = next((oclptable.for_igpu(pr) for pr in igpu.get('profiles', [])
                        if oclptable.for_igpu(pr)), None)
        top = oclptable.upper_bound()
        out.append(_entry('Graphics', None, igpu.get('label') or 'Intel iGPU',
                          ', '.join(igpu.get('profiles', [])), vendor='Intel Corporation',
                          status=igpu['status'],
                          macos=({'from': None, 'to': None, 'oclp': patched['from'],
                                  'oclp_to': top[1] if top else None}
                                 if patched else None)))

    for codec in ocgen.read_toml(Path('data/audio.toml')).get('audio', []):
        layouts = codec.get('layout') or []
        # hda_id, not id: the codec table keys on the HD audio pair and the
        # column was empty for all hundred and ten of them
        out.append(_entry('Audio', codec.get('hda_id'),
                          f"{codec.get('vendor', '')} {codec.get('codec', '')}".strip(),
                          f'{len(layouts)} layout'
                          + ('s' if len(layouts) != 1 else '') + ' to try',
                          kext='AppleALC.kext', vendor=codec.get('vendor')))

    readers = ocgen.read_toml(Path('data/cardreader.toml'))
    driver = readers.get('driver', {})
    for reader in readers.get('device', []):
        name, vendor = called(reader['id'])
        out.append(_entry('Card reader', reader['id'], name or reader['id'],
                          ('since ' + str(reader.get('since'))
                           if reader.get('supported') else 'listed, not driven yet'),
                          vendor=vendor, kext=driver.get('kext'),
                          status='supported' if reader.get('supported')
                                 else 'unsupported'))

    macs = ocgen.read_toml(Path('data/mac.toml'))
    for mac in macs.get('mac', []):
        out.append(_entry('Mac', mac['board'], mac['board'],
                          'Apple silicon' if mac['board'].startswith('J') else 'Intel',
                          vendor='Apple',
                          macos={'from': mac['floor'], 'to': mac['ceiling'] or None},
                          # Apple still lists it, or it fell off the list
                          status='supported' if not mac['ceiling'] else 'dropped'))
    # One row per device, not one per kext that claims it. Broadcom Bluetooth
    # is three kexts in a relay and every adapter was appearing three times;
    # the same card listed twice in the card table appeared twice as well.
    merged = {}
    for entry in out:
        # keyed on the name for graphics, where one id covers many models, and
        # on the id everywhere else, where one device has many claimants
        key = ((entry['category'], entry['name']) if entry['category'] == 'Graphics'
               else (entry['category'], entry['id'] or entry['name']))
        if key in merged:
            kept = merged[key]
            for kext in (entry['kext'] or '').split(', '):
                if kext and kext not in (kept['kext'] or ''):
                    kept['kext'] = f"{kept['kext']}, {kext}" if kept['kext'] else kext
            continue
        merged[key] = entry
    out = list(merged.values())
    return {'t': 'devices', 'devices': out,
            'categories': [c for c in CATEGORIES
                           if any(d['category'] == c for d in out)],
            'vendors': sorted({d['vendor'] for d in out if d['vendor']}),
            'statuses': sorted({d['status'] for d in out})}


def about():
    """The standing facts, each read from the file that decides it."""
    configs = (len(ocgen.read_toml(CATALOGUE)['config'])
               if CATALOGUE.exists() else 0)
    vendored = len(ocgen.read_toml(LOCK)['kext']) if LOCK.exists() else 0
    sources = [
        {'area': row['area'], 'kind': row['kind'], 'file': row['file'],
         'source': row['source'], 'count': row['count'],
         'covers': row['covers'], 'gap': row['gap']}
        for row in provenance.catalogue()
    ]
    tally = {}
    for row in sources:
        tally[row['kind']] = tally.get(row['kind'], 0) + 1
    return {
        't': 'about',
        'opencore': opencore_version(),
        'configs': configs,
        'kexts': vendored,
        'shipped': len(list(SHIPPED.iterdir())) if SHIPPED.is_dir() else 0,
        # Building needs no network, because the machine being converted
        # usually has none. That is not the same as reaching nothing, and this
        # list went stale twice by being read as if it were: the updater, the
        # community drivers and UnPlugged were added and it still named two
        # things. Anything that opens a connection at run time goes here; the
        # README and the guide are checked against it.
        'offline': True,
        'network': ('when it opens, one question to GitHub: whether a newer '
                    'build is out (the switch is above). And when you ask for '
                    'it: that update; the recovery installer, and which macOS '
                    'Apple is serving today; the list of full installers and '
                    'the one you pick, from Apple, with UnPlugged from GitHub; '
                    'a community driver you say yes to, and what its steps '
                    'fetch; and the AirportItlwm build for a macOS the one '
                    'inside does not cover, when you add Intel Wi-Fi'),
        'sources': sources,
        'tally': tally,
        'tools': thirdparty.vendored_tools(),
        # the licence on this repository itself, read from the file rather
        # than written into a sentence that can go stale
        'licence': (LICENCE.read_text(encoding='utf-8').splitlines()[0].strip()
                    if LICENCE.exists() else None),
        'repo': 'https://github.com/yusufklncc/Hackintosh-for-All-Computers',
    }


def recoveries(hw=None):
    """What Apple will serve, where it would go, and whether it can land.

    Offline: the list is macrecovery's own boards.json, which travels with the
    OpenCore release. Only the download itself needs a network.

    `network` is the answer to the question the pane never asked: recovery
    downloads macOS on the machine being installed, so a stick made for a
    laptop whose only card is a Realtek Wi-Fi boots and then stops. Read from
    the report when there is one, and honest about not knowing when there is
    not."""
    if hw is None:
        try:
            hw = detect.probe()
        except Exception:
            hw = None
    verdict, said = recovery.carries(hw)
    return {
        't': 'recovery',
        'folder': recovery.FOLDER,
        'available': recovery.vendored() is not None,
        'choices': _fitted(recovery.choices(), hw),
        'network': verdict,
        'network_note': said,
    }


def _fitted(choices, hw):
    """Each choice marked with whether the machine's macOS range takes it.

    The range the Machine pane shows, from the same tables: a release past its
    ceiling is said to be, with the part that sets it, so the pane can dim it
    and start on the newest that fits rather than on whatever is newest.
    Nothing is removed - a person may know better than the tables."""
    window = summary.macos_range(hw) if hw else None
    darwin = {r['name']: r['darwin'] for r in ocgen.read_toml(Path('data/macos.toml'))['release']}
    for c in choices:
        c['fits'], c['beyond'] = None, ''
        d = darwin.get(c.get('name') or c.get('art') or '')
        if d is None or not window:
            continue
        floor, ceiling = window
        if ceiling and d > ceiling[2]:
            c['fits'], c['beyond'] = False, f'past {summary.name_for(ceiling[2])}: {ceiling[0]}'
        elif d < floor[1]:
            c['fits'], c['beyond'] = False, f'before {summary.name_for(floor[1])}: {floor[0]}'
        else:
            c['fits'] = True
    return choices


# the same names WHAT lists, so a document cannot be offered and then not
# exist - which is how --inventory devices came to be rejected by the parser
def community(hw=None):
    import community as _community
    return _community.document(hw)


def efi(folder):
    """What a written EFI holds, for the cards the EFI pane shows when a build
    ends: read from the folder itself, so the cards say what is on disk and
    not what the build meant to put there."""
    import plistlib
    folder = Path(folder)
    try:
        with open(folder / 'OC' / 'config.plist', 'rb') as fh:
            config = plistlib.load(fh)
    except (OSError, plistlib.InvalidFileException, ValueError) as exc:
        return {'t': 'efi', 'complaint': f'{folder}: {exc}'}
    generic = config.get('PlatformInfo', {}).get('Generic', {})
    args = (config.get('NVRAM', {}).get('Add', {})
            .get('7C436110-AB2A-4BBB-A880-FE41995C9F82', {}).get('boot-args') or '')
    alcid = next((a.split('=', 1)[1] for a in args.split() if a.startswith('alcid=')), None)
    kexts = []
    for e in config.get('Kernel', {}).get('Add', []):
        top = (e.get('BundlePath') or '').split('/')[0]
        if e.get('Enabled') and top and top not in kexts:
            kexts.append(top)
    # the headings of the follow-up file written beside the EFI: what is left
    # to do by hand, in the order it was written
    steps = folder.parent / 'NEXT-STEPS.txt'
    left = []
    if steps.exists():
        lines = steps.read_text(encoding='utf-8').splitlines()
        for i, line in enumerate(lines[2:], start=2):
            if line and not line.startswith(' ') and not set(line) <= {'=', '-'}:
                left.append(line.strip())
    import community
    return {'t': 'efi', 'folder': str(folder),
            'smbios': generic.get('SystemProductName') or '',
            'kexts': kexts, 'boot_args': args, 'alcid': alcid,
            'secure_boot_model': config.get('Misc', {}).get('Security', {}).get('SecureBootModel'),
            'community': [e['name'] for e in community.added(folder)],
            'next': left, 'next_file': str(steps) if steps.exists() else ''}


DOCUMENTS = {'kexts': kexts, 'about': about, 'devices': devices,
             'recovery': recoveries, 'community': community,
             # the folder a build writes when nobody names one
             'efi': lambda: efi(Path('build/EFI'))}


def main(argv=None):
    import argparse
    import json
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('what', choices=WHAT)
    a = ap.parse_args(argv)
    document = DOCUMENTS[a.what]()
    print(json.dumps(document,
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
