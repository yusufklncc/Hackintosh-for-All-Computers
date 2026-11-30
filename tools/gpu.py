"""What the detected graphics hardware means for a build.

The rule this follows, in order:

  a card macOS supports          say so, and give the boot arguments its family
                                 needs
  a card macOS does not support  say so plainly. Offer falling back to the
                                 integrated GPU only if there is one and it is
                                 itself supported - suggesting a fallback that
                                 does not exist wastes somebody's evening. Name
                                 a card that would work either way.
  a card nobody has reported     say that, rather than implying either answer

Everything comes from data/gpu.toml, which carries Dortania's verdict per PCI
id for AMD and per family for the rest.
"""
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deviceids
import ocgen
import oclptable

TABLE = Path('data/gpu.toml')

# Integrated graphics live on the CPU vendor's id at the usual iGPU slot; a
# discrete card is anything else. This only has to be right often enough to
# phrase the advice, and the ids are shown so a wrong guess is visible.
IGPU_HINTS = ('hd graphics', 'uhd graphics', 'iris', 'intel graphics', 'vega')

VERDICT = {
    'works': 'supported',
    'works-spoofed': 'supported with a device-id spoof',
    'untested': 'should work, but nobody has reported it',
    'unsupported': 'not supported',
    'unknown': 'unknown',
}


def load():
    if not TABLE.exists():
        sys.exit(f'{TABLE} missing; run tools/gputable.py')
    d = ocgen.read_toml(TABLE)
    return ({c['id']: c for c in d['card']}, d.get('family', []), d.get('igpu', []),
            d.get('nvidia', []))


FIELD = Path('data/field.toml')
FRAMEBUFFERS = Path('data/framebuffer.toml')


def fakes(generation, device_id=None):
    """What the document says to present this iGPU as, if it says anything.

    Two kinds of sentence: one that names the device ids it is about, and one
    that names a sub-architecture nothing here can read off a machine. The
    first can be matched; the second is offered with its own words, because
    working out which of them applies is the person's job and not this
    program's guess."""
    rows = [row for row in ocgen.read_toml(FRAMEBUFFERS).get('fake', [])
            if generation in row.get('profiles', [])]
    if device_id:
        exact = [r for r in rows if device_id.lower() in
                 [m.lower() for m in r.get('matches', [])]]
        if exact:
            return exact
    # a sentence about specific ids says nothing about an id it does not name
    return [r for r in rows if not r.get('matches')]


def reported_fakes(generation, device_id=None):
    """The same thing, where nobody upstream has written a sentence.

    Weaker evidence and labelled as such wherever it is shown: one person's
    config that reports working is not the project that writes the driver
    saying what to do. It carries the framebuffer that went with it, because a
    faked id beside the real part's framebuffer is a different configuration
    from the one that was reported."""
    out = []
    for row in ocgen.read_toml(FIELD).get('igpu_id', []):
        if row.get('profile') != generation:
            continue
        if device_id and row.get('id', '').lower() != device_id.lower():
            continue
        out.append(row)
    return out


def native_ids(generation):
    """The device ids WhateverGreen says need no faked device-id.

    A generation being supported is not the same as every part in it being
    supported: Whiskey Lake and Coffee Lake Refresh are in supported generations
    and missing from these lists, and the document says what they need instead.
    Absent from the list therefore means "not native", never "unsupported"."""
    if not generation or not FRAMEBUFFERS.exists():
        return set()
    return {e['id'] for e in ocgen.read_toml(FRAMEBUFFERS).get('native', [])
            if generation in e.get('profiles', [])}


AMD_IGPU = Path('data/amdigpu.toml')


def amd_igpu(device_id):
    """What is recorded about one AMD integrated GPU, or None.

    Empty by design. The kexts that drive these are maintained outside this
    repository under terms this repository respects, so no rule here was
    derived from them - the table is for machines somebody has actually run.
    See data/amdigpu.toml."""
    if not device_id or not AMD_IGPU.exists():
        return None
    wanted = device_id.lower()
    for row in ocgen.read_toml(AMD_IGPU).get('igpu', []):
        if row.get('id', '').lower() == wanted:
            return row
    return None


def amd_igpu_source():
    """Where those drivers come from, named and nothing more."""
    if not AMD_IGPU.exists():
        return None
    return ocgen.read_toml(AMD_IGPU).get('source') or None


def guide_for(device_id):
    """The page this repository's own card table came from, for that vendor.

    Read out of data/gpu.toml rather than written here: the AMD cards are
    parsed from one guide page and the NVIDIA and Intel family rules carry
    their own `source`, so a card nothing claims can still be pointed at the
    document that would have claimed it."""
    vendor = (device_id or '').split(':')[0].lower()
    if not TABLE.exists():
        return None
    for row in ocgen.read_toml(TABLE).get('family', []):
        if row.get('vendor', '').lower() == vendor and row.get('source'):
            return row['source']
    if vendor == '1002':
        # the AMD cards are a parsed table rather than a family rule, so the
        # page they came from is in the file's own header
        for line in TABLE.read_text(encoding='utf-8').splitlines()[:20]:
            if line.lower().startswith('# source:'):
                return line.split(':', 1)[1].strip()
    return None


# How an AMD APU names itself, as against a discrete card. The processor's
# graphics report as "Radeon Graphics" or "Radeon Vega Graphics" with no model
# number; a card says "Radeon RX 6600". IGPU_HINTS is not reused because it is
# Intel-shaped, and widening it would change what looks_integrated() answers
# about Intel parts, which several fallback rules turn on.
# "Vega 8 Graphics" and "Vega 3 Graphics" carry a number in the middle, so a
# fixed phrase misses them; the thing they share is the word Graphics with no
# RX in front of it.
AMD_IGPU_MARK = 'graphics'
AMD_IGPU_NOT = (' rx ', 'rx ', 'firepro', 'radeon pro')


def looks_amd_integrated(device):
    """An AMD APU's graphics, by vendor and by the way it names itself.

    Discrete Radeons are in the card table and answered there; this is the one
    on the processor, which that table has never held. A card that IS in the
    table is never this, whatever it is called."""
    ident = (device.get('id') or '').lower()
    if not ident.startswith('1002:'):
        return False
    cards, _, _, _ = load()
    if ident in cards:
        return False              # a known discrete card, answered elsewhere
    name = (device.get('name') or '').lower()
    if AMD_IGPU_MARK not in name:
        return False
    return not any(no in name for no in AMD_IGPU_NOT)


def field_igpu(cpu_name):
    """A field report about this exact processor's iGPU, if there is one.

    Support is documented per generation and per device id, and neither reaches
    a single SKU. A processor whose iGPU behaves differently from the rest of
    its generation can only be recorded from someone having run it, so the entry
    carries who ran it and what they saw."""
    if not cpu_name or not FIELD.exists():
        return None
    haystack = cpu_name.lower()
    for e in ocgen.read_toml(FIELD).get('igpu', []):
        if e['cpu'].lower() in haystack:
            return e
    return None


def igpu_verdict(generation):
    """Intel iGPU support for a CPU generation, or None if not covered.

    Keyed on the CPU rather than the adapter name: the guide writes "UHD
    Graphics for 12th Gen Intel Processors" where Windows reports "UHD Graphics
    770", and guessing across that gap is how a wrong answer gets stated
    confidently. A generation listed both ways has model exceptions, so the
    supported reading wins and the exception is named."""
    if not generation:
        return None, None
    _, _, igpus, _ = load()
    hits = [g for g in igpus if generation in g.get('profiles', [])]
    if not hits:
        return None, None
    works = [g for g in hits if g['status'] == 'works']
    if works:
        excs = [m for g in hits if g['status'] == 'unsupported' for m in g['models']]
        return 'works', excs
    return 'unsupported', hits[0]['models']


def looks_integrated(name):
    n = (name or '').lower()
    return any(h in n for h in IGPU_HINTS) and 'arc' not in n


NVIDIA_CHIP = re.compile(r'\b(G[FKMPVA]|TU|AD|GB|GH)\d{3}\b')


def nvidia_family(device):
    """The NVIDIA family a card belongs to, from its chip codename, or None.

    The guide states support by family and names no device ids. The PCI ID
    Project puts the chip in the device name - 10de:1180 is "GK104 [GeForce GTX
    680]" - and the first two letters are the family. Both halves are read: the
    guide for what a family supports, the id list for which family a card is.

    A card the id list has no name for gets no family, and falls through to the
    whole-vendor rule rather than to a guess."""
    if not (device.get('id') or '').lower().startswith('10de:'):
        return None
    _, name = deviceids.describe(device['id'])
    found = NVIDIA_CHIP.search(name or '')
    if not found:
        return None
    chip, prefix = found.group(0), found.group(1)
    for family in load()[3]:
        chips = family.get('chips', [])
        # an exact chip beats a prefix: the rebranded-Fermi section names three
        # parts, and every other section speaks for a whole two-letter family
        if chip in chips or prefix in chips:
            return family
    return None


# third-party drivers now live in the community registry, data/community.toml
NVIDIA_PREFIX = re.compile(r'\b(G[FKMPVAB]|TU|AD|GH)\d{3}\b')


def third_party(device):
    """A driver from outside Apple and outside this EFI that runs this card.

    Returned as (driver, card) where card is the per-id row when the driver
    names ids, or None when it names chip families. Nothing here is added to a
    build: the answer sits beside Apple's verdict, never in its place, because
    every one of these is experimental by its own project's account."""
    import community
    ident = (device.get('id') or '').lower()
    if not ident:
        return None
    rows = community.graphics()
    got = community.by_device(ident)
    if got and got[0].get('role') == 'graphics':
        return got
    if ident.startswith('10de:'):
        _, name = deviceids.describe(ident)
        found = NVIDIA_PREFIX.search(name or '')
        if found:
            prefix = found.group(1)
            for d in rows:
                if prefix in d.get('chips', []):
                    return d, None
    return None


def third_party_line(device):
    """One sentence for a front end: who drives it, how far, how tested."""
    got = third_party(device)
    if not got:
        return None
    d, card = got
    tested = ''
    if card is not None:
        tested = ', tested on this card' if card.get('tested') else ', not yet run on this card'
    return (f"{d['name']} drives it ({d['stage']}{tested}) - {d['macos']}. "
            f"{into_efi(d)}")


def into_efi(d):
    """Where a community graphics driver goes, as this program treats it. "Nothing
    for it goes in this EFI" was said of every one, and one of them is offered."""
    if d.get('install') == 'efi' and d.get('recipe'):
        return 'It is offered when the EFI is built, and never added unasked'
    return 'Nothing for it goes in this EFI'


def classify(device, generation=None):
    """(verdict, detail) for one detected graphics device."""
    cards, families, _, _ = load()
    # before the whole-vendor rule, which says only "no NVIDIA GPU is currently
    # supported" - true of what is on sale and useless about a GTX 680
    nvidia = nvidia_family(device)
    if nvidia:
        entry = {'family': nvidia['name'], 'source': nvidia['source']}
        if nvidia['status'] == 'works':
            entry['note'] = (f"macOS {nvidia['lowest_name']} "
                             f"{nvidia['lowest_version']} to "
                             f"{nvidia['highest_name']} {nvidia['highest_version']}")
            entry['macos'] = (nvidia['lowest_version'], nvidia['highest_version'])
        else:
            entry['note'] = 'no driver was ever written for this family'
        # what happens past the native ceiling, where somebody else put the
        # drivers back. Information about an installed macOS, not something a
        # build does: OCLP patches the system after the fact.
        patched = oclptable.for_nvidia(nvidia['chips'][0]) if nvidia['chips'] else None
        if patched:
            entry['oclp'] = {'from': patched['from'], 'name': patched['name'],
                             'source': oclptable.table().get('source')}
        return nvidia['status'], entry
    card = cards.get(device.get('id') or '')
    if card:
        return card['status'], card
    name = (device.get('name') or '').lower()
    vendor = (device.get('id') or '').split(':')[0]
    for f in families:
        if f.get('whole_vendor') and f['vendor'] == vendor:
            return f['status'], f
        if f['match'] in name and f['vendor'] == vendor:
            return f['status'], f
    if looks_integrated(name) and vendor == '8086':
        state, models = igpu_verdict(generation)
        if state:
            entry = {'family': f'Intel iGPU, {generation}'}
            notes = []
            if state == 'works' and models:
                notes.append('except ' + ', '.join(models)
                             + ', which the guide lists as unsupported')
            if state == 'works':
                native = native_ids(generation)
                if native and device.get('id'):
                    if device['id'].lower() in native:
                        entry['family'] += ', natively supported'
                    else:
                        entry['family'] += ', not natively'
                        notes.append(
                            f'{device["id"]} is not among the ids this generation '
                            f'supports without a faked device-id')
            if notes:
                entry['note'] = '; '.join(notes)
                # the family string already carries the short form of this, and
                # the section below prints the note in full, so a table row does
                # not need both
                entry['long_note'] = True
            return state, entry
    return 'unknown', None


def report(devices, generation=None, cpu_name=None):
    """Lines describing the graphics situation, and the boot args to add.

    cpu_name is the processor as the machine reports it, which is the only thing
    a field report can be matched on."""
    lines, args = [], []
    if not devices:
        return ['  no graphics hardware was readable here'], args

    field = field_igpu(cpu_name)
    judged = []
    for d in devices:
        verdict, entry = classify(d, generation)
        if field and looks_integrated(d.get('name')):
            verdict = field['status']
            entry = {'family': f'{field["observed"]}, reported by '
                               f'{field["observed_by"]}',
                     'note': field.get('note', '')}
        judged.append((d, verdict, entry))
    igpu_state = field['status'] if field else igpu_verdict(generation)[0]
    igpu_state = 'works' if igpu_state == 'works' else igpu_state
    supported_igpu = [d for d, v, _ in judged
                      if looks_integrated(d.get('name'))
                      and (v in ('works', 'works-spoofed') or igpu_state == 'works')]

    for device, verdict, entry in judged:
        ident = f'  {device["name"]}' + (f'  [{device["id"]}]' if device.get('id') else '')
        lines.append(f'{ident}')
        lines.append(f'      {VERDICT.get(verdict, verdict)}'
                     + (f'   ({entry["family"]})' if entry and entry.get('family') else ''))
        if entry and entry.get('note'):
            lines.append(f'      {entry["note"]}')
        if entry and entry.get('quote'):
            lines.append(f'      "{entry["quote"]}"')

        # Apple's answer stays the answer about the EFI. What it left out is
        # that a driver exists elsewhere, and saying "not supported" about a
        # card somebody runs Metal on is less than the truth.
        if verdict in ('unsupported', 'unknown'):
            got = third_party(device)
            if got:
                d, card = got
                lines.append(f'      but a third-party driver runs it: {d["name"]} '
                             f'({d["stage"]})')
                lines.append(f'      {d["macos"]}; https://github.com/{d["repo"]}')
                if card is not None and card.get('said'):
                    lines.append(f'      {card["name"]}: {card["said"]}')
                elif d.get('caveat'):
                    lines.append(f'      "{d["caveat"]}"')
                elif d.get('quote'):
                    lines.append(f'      "{d["quote"]}"')
                lines.append(f'      nothing for it goes in this EFI - {d["how"]}')

        # `unknown` on a card nothing here claims used to be the whole answer,
        # which reads as "no idea" when what is meant is "no table here has
        # heard of this one". Say that, and name the document that would know.
        if (verdict == 'unknown' and not looks_amd_integrated(device)
                and not looks_integrated(device.get('name'))
                and not third_party(device)):
            lines.append('      no table here claims this card, so nothing is '
                         'added for it')
            guide = guide_for(device.get('id'))
            if guide:
                lines.append(f'      whether it is supported is answered by '
                             f'{guide}')
            lines.append('      the rest of the build applies as normal; this '
                         'is the graphics only')

        # `unknown` on an AMD APU used to read as "no idea". The real answer is
        # narrower and more useful: this repository does not cover these, and
        # the drivers are somebody else's work.
        if verdict == 'unknown' and looks_amd_integrated(device):
            said = amd_igpu(device.get('id'))
            if said:
                lines.append(f'      {said.get("codename", "")} '
                             f'{said.get("status", "")}'.strip())
                if said.get('kext'):
                    lines.append(f'      needs {said["kext"]}')
                if said.get('observed'):
                    lines.append(f'      {said["observed"]}, reported by '
                                 f'{said.get("observed_by", "somebody")}')
            else:
                lines.append('      AMD integrated graphics are not covered by '
                             'this repository')
                where = amd_igpu_source()
                if where and where.get('project'):
                    lines.append(f'      the kexts that drive them are '
                                 f'{where["project"]}\'s work'
                                 + (f' - {where["url"]}' if where.get('url') else ''))
                lines.append('      the rest of the build applies as normal; '
                             'this is the graphics only')
        for arg in (entry or {}).get('boot_args', []):
            if arg not in args:
                args.append(arg)
            lines.append(f'      needs boot argument {arg}')

        if verdict == 'unsupported' and not looks_integrated(device.get('name')):
            others = [d for d in supported_igpu if d is not device]
            integrated = [d for d, _, _ in judged
                          if looks_integrated(d.get('name')) and d is not device]
            if others:
                names = ', '.join(d['name'] for d in others)
                lines.append(f'      you can disable it and use {names} instead, '
                             f'which is supported')
            elif integrated and igpu_state == 'unsupported':
                lines.append('      the integrated GPU is not supported either, so there '
                             'is nothing to fall back to')
            elif integrated:
                # never claim there is no fallback when the answer is unknown
                lines.append('      whether the integrated GPU can be used instead could '
                             'not be determined')
            else:
                lines.append('      there is no integrated GPU here to fall back to')
            lines.append('      a supported card would be AMD Polaris, Vega or Navi 10/21/23')
    return lines, args


if __name__ == '__main__':
    cases = {
        'Arc B580 + supported iGPU': [
            {'name': 'Intel(R) Arc(TM) B580 Graphics', 'id': '8086:e20b'},
            {'name': 'Intel(R) HD Graphics 630', 'id': '8086:5912'}],
        'Arc B580 + Alder Lake iGPU': [
            {'name': 'Intel(R) Arc(TM) B580 Graphics', 'id': '8086:e20b'},
            {'name': 'Intel(R) UHD Graphics 770', 'id': '8086:4680'}],
        'Arc B580 alone': [{'name': 'Intel(R) Arc(TM) B580 Graphics', 'id': '8086:e20b'}],
        'RX 6600': [{'name': 'AMD Radeon RX 6600', 'id': '1002:73ff'}],
        'RX 580 2048SP': [{'name': 'AMD Radeon RX 580 2048SP', 'id': '1002:6fdf'}],
        'GTX 1050': [{'name': 'NVIDIA GeForce GTX 1050', 'id': '10de:1c8d'}],
        'RX 5700 XT': [{'name': 'AMD Radeon RX 5700 XT', 'id': '1002:731f'}],
    }
    gens = {'Arc B580 + supported iGPU': 'kaby-lake',
            'Arc B580 + Alder Lake iGPU': 'alder-lake',
            'Arc B580 alone': None}
    for label, devs in cases.items():
        print(f'\n=== {label} ===')
        lines, args = report(devs, gens.get(label))
        print('\n'.join(lines))
        if args:
            print(f'  -> boot-args: {" ".join(args)}')
