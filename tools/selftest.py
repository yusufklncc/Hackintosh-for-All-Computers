"""Assertions about the advice the tools give.

These live here rather than inline in the workflow because YAML plus a shell
plus embedded Python is three levels of quoting, and getting one wrong breaks
the whole file before a single step runs - which is exactly what happened.

    python3 tools/selftest.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audio
import detect
import gpu
import ocgen
from hwtable import name_ids as hwtable_name_ids

FAILED = []


def run(cmd, may_fail=False):
    """Run a tool and, if it fails, say what it said.

    capture_output with check=True raises a CalledProcessError carrying only the
    command line, so a failure here used to reach CI as 'exit status 1' with the
    reason discarded - which is worse than no test. may_fail is for the checks
    whose point is that a tool refuses: printing that as a failure would put a
    page of alarming output in a log where everything went right."""
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 and not may_fail:
        print(f'\n  --- {" ".join(cmd)} exited {r.returncode} ---')
        for stream in (r.stdout, r.stderr):
            for line in (stream or '').strip().splitlines():
                print(f'  | {line}')
        print('  ---')
    return r


def check(name, condition, detail=''):
    print(f'  {"ok  " if condition else "FAIL"}  {name}' + (f'   {detail}' if not condition else ''))
    if not condition:
        FAILED.append(name)


# VoodooI2C's two libraries are inside it and load before it, or it never does
I2C_KEXTS = ['VoodooI2C.kext/Contents/PlugIns/VoodooGPIO.kext',
             'VoodooI2C.kext/Contents/PlugIns/VoodooI2CServices.kext',
             'VoodooI2C.kext', 'VoodooI2CHID.kext']


def graphics():
    real, virt = detect.split_graphics([
        r'PCI\VEN_8086&DEV_E20B&SUBSYS_1&REV_08\6&a&0|Intel(R) Arc(TM) B580 Graphics',
        r'ROOT\DISPLAY\0000|Virtual Display Driver'])
    check('a virtual display driver is not the graphics card',
          [g['name'] for g in real] == ['Intel(R) Arc(TM) B580 Graphics'], real)
    check('the real card carries its pci id', real and real[0]['id'] == '8086:e20b', real)
    check('the virtual one is named, not dropped',
          [g['name'] for g in virt] == ['Virtual Display Driver'], virt)


def graphics_advice():
    arc = {'name': 'Intel Arc B580', 'id': '8086:e20b'}
    igpu_ok = {'name': 'Intel HD Graphics 630', 'id': '8086:5912'}
    igpu_no = {'name': 'Intel UHD Graphics 770', 'id': '8086:4680'}

    out = ' '.join(gpu.report([arc, igpu_ok], 'kaby-lake')[0])
    check('a supported igpu is offered as the fallback', 'you can disable it and use' in out)

    out = ' '.join(gpu.report([arc, igpu_no], 'alder-lake')[0])
    check('an unsupported igpu is not offered',
          'not supported either' in out and 'you can disable' not in out)

    out = ' '.join(gpu.report([arc], None)[0])
    check('with no igpu, no fallback is implied', 'no integrated GPU here' in out)

    out = ' '.join(gpu.report([arc, {'name': 'Intel HD Graphics 630', 'id': '8086:5912'}], None)[0])
    check('an unknown igpu is reported as unknown, not as absent',
          'could not be determined' in out, out)

    check('a supported card brings its boot argument',
          gpu.report([{'name': 'RX 6600', 'id': '1002:73ff'}], None)[1] == ['agdpmod=pikera'])


def _boards_say_latest():
    """Whether macrecovery's board list still has a board on `latest`.

    Until OpenCore 1.0.8 the Macs Apple kept current were `latest`; from 1.0.8
    every Intel board has a number, because macOS 27 left Intel behind and
    Tahoe is the last release any of them gets. The tests hold either way."""
    import glob
    import json as _json
    found = sorted(glob.glob('vendor/opencore/*/Utilities/macrecovery/boards.json'))
    return bool(found) and 'latest' in _json.loads(Path(found[-1]).read_text()).values()


def audio_advice():
    lines, alcid, steps = audio.report(['10ec:0255'], 'lenovo')
    check('the brand a contributor named decides where to start', alcid == 28, alcid)
    check('the notes name that machine', 'Lenovo' in steps)
    check('without a brand it is the lowest id', audio.report(['10ec:0255'], None)[1] == 3)
    check('every layout reaches the notes, not just the three shown',
          steps.count('alcid=') >= 27, steps.count('alcid='))
    check('an unknown codec picks nothing', audio.report(['8086:2809'], None)[1] is None)
    # the table is read from an AppleALC release and the EFI carries a kext from
    # one; when they differ, a layout can be offered that the kext does not have.
    # They had drifted to 1.9.7 against 1.9.5 before anyone looked.
    ref = ocgen.read_toml('data/audio.toml')['source']['ref']
    kext = ocgen.read_toml('vendor/kexts.lock')['kext']['AppleALC.kext']['version']
    check('the layout table is from the AppleALC release the EFI carries',
          ref == kext, f'table {ref}, kext {kext}')


def boot_args():
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / 'EFI'
        # from the fixture, so the questions do not depend on whether the
        # machine running the test happens to have an NVMe drive
        r = run([sys.executable, 'tools/setup.py',
                 '--machine', 'tools/fixtures/no-hardware.json',
                 '--hda-ids', '10ec:0255',
                 '--answers', '2,10,3,9', '--out', str(out)])
        check('the guided build succeeds', r.returncode == 0)
        if r.returncode != 0:
            return
        cfg = ocgen.load_plist(out / 'OC' / 'config.plist')
        args = cfg['NVRAM']['Add']['7C436110-AB2A-4BBB-A880-FE41995C9F82']['boot-args']
        check('alcid replaces the one the profile ships',
              'alcid=3' in args and args.count('alcid=') == 1, args)
        check('the follow-up notes are written beside the EFI',
              (out.parent / 'NEXT-STEPS.txt').exists())


def storage():
    import netkexts
    third, _ = netkexts.storage_entries(['Samsung SSD 970 EVO Plus'])
    check('a third-party NVMe gets NVMeFix',
          [e['BundlePath'] for e in third] == ['NVMeFix.kext'], third)
    check('an Apple NVMe does not, being the case it is not for',
          netkexts.storage_entries(['APPLE SSD AP0512'])[0] == [])
    check('a machine with no NVMe does not', netkexts.storage_entries([])[0] == [])
    check('NVMeFix is bounded to the version its README requires',
          third and third[0]['MinKernel'] == '18.0.0', third)


def peripherals():
    found = detect.peripherals(
        'Camera|USB\\VID_04F2&PID_B67C&MI_00\\6&a|Integrated Camera\n'
        'Image|PCI\\VEN_8086&DEV_9D32\\3&b|Intel Imaging Signal Processor\n'
        'SDHost|PCI\\VEN_10EC&DEV_5229\\4&c|Realtek PCIE CardReader\n'
        'Keyboard|ACPI\\PNP0303\\4&d|Standart PS/2 Klavye\n'
        'Mouse|ACPI\\ALP0021\\4&e|Alps Pointing-device')
    kinds = [(d['kind'], d['usb']) for d in found]
    check('a usb camera is told apart from an on-board sensor',
          ('camera', True) in kinds and ('camera', False) in kinds, kinds)
    check('a card reader is recognised as one', ('card reader', False) in kinds, kinds)
    by_name = {d['name']: d for d in found}
    check('a keyboard is not called a card reader',
          by_name['Standart PS/2 Klavye']['kind'] == 'keyboard', by_name)
    check('nor is a trackpad',
          by_name['Alps Pointing-device']['kind'] == 'pointing device', by_name)
    check('the hardware id is kept and the instance path is not',
          by_name['Alps Pointing-device']['id'] == 'ACPI\\ALP0021', by_name)

    # a real Toshiba: neither device uses a standard PnP id, so matching ids
    # reported no PS/2 hardware on a machine whose keyboard and trackpad are both
    # on the PS/2 controller
    listing = ('Keyboard|ACPI\\TOS7407\\4&a|Standart PS/2 Klavye|i8042prt\n'
               'Mouse|ACPI\\TTP1000\\4&b|Alps Pointing-device|i8042prt\n'
               'Keyboard|TERMINPUT_BUS\\UMB\\1&c|Uzak Masaustu Klavye Aygiti|terminpt')
    check('PS/2 is read from the driver Windows bound, not from the PnP id',
          detect.ps2_present({'peripherals': listing}))
    check('and on Linux from the kernel bus number',
          detect.ps2_present({'input': 'I: Bus=0011 Vendor=0001 Product=0001'}))
    check('a machine with neither says so',
          not detect.ps2_present({'peripherals':
                                  'Camera|USB\\VID_04F2&PID_B3B2\\6&d|Cam|usbvideo'}))
    remote = [d for d in detect.peripherals(listing) if d['virtual']]
    check('remote desktop input is set aside, like a virtual display adapter',
          [d['name'] for d in remote] == ['Uzak Masaustu Klavye Aygiti'], remote)


def trackpad():
    import inputdev
    lines, kexts = inputdev.entries(['8086:9d60'], False)
    check('an I2C controller brings VoodooI2C and its HID plugin',
          [k['BundlePath'] for k in kexts] == I2C_KEXTS, kexts)
    check('the keyboard warning is repeated, since PS2 is separate',
          any('Most laptop keyboards are PS2' in l for l in lines))
    check('a machine with no I2C controller gets nothing',
          inputdev.entries(['8086:15b8'], False)[1] == [])
    check('a PS/2 device present is called out as making it doubtful',
          any('may well be PS/2' in l for l in inputdev.entries(['8086:9d60'], True)[0]))


def framebuffer():
    import igpu
    lines, props, steps = igpu.report('ivy-bridge', True, True)
    ids = [c['value'] for c in igpu.candidates('ivy-bridge', True)]
    check('the recommended id comes before the alternatives',
          ids and ids[0] == '0x01660004', ids)
    check('it is written byte-swapped, as DeviceProperties wants',
          props[igpu.IGPU_PATH]['AAPL,ig-platform-id'] == 'hex:04006601', props)
    listed = [l for l in steps.splitlines() if l.strip().startswith('0x')]
    # every candidate plus the no-acceleration id, which is offered but is not a
    # candidate: nothing lists it as a framebuffer because nothing claims it
    check('every candidate reaches the notes, and the fallback with them',
          len(listed) == len(ids) + 1, f'{len(listed)} listed, {len(ids)} candidates')
    check('headless is never the one to start with',
          igpu.candidates('kaby-lake', False)[0]['value'] == '0x59160000')
    check('an unsupported generation is offered nothing',
          igpu.report('alder-lake', False, False)[1] == {})


def other_machine():
    """A report has to survive the trip and be refused when it is not one."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'machine.json'
        written = detect.write_report(path)
        back, complaint = detect.read_report(path)
        check('a report reads back as it was written', complaint is None, complaint)
        if back:
            check('the ids survive the round trip',
                  back['pci_ids'] == written['pci_ids']
                  and back['usb_ids'] == written['usb_ids']
                  and back['hda_ids'] == written['hda_ids'])
            check('it says which machine and when it was taken',
                  bool(back.get('written')) and 'system' in back)
        check('the raw device dump is not carried into a file meant to be sent',
              'pci' not in json.loads(path.read_text()))

        junk = Path(tmp) / 'junk.json'
        junk.write_text('{"cpu": "something"}')
        check('a file that is not a report is refused, not half-read',
              detect.read_report(junk)[0] is None)
        check('a missing file is refused', detect.read_report(Path(tmp) / 'no.json')[0] is None)

        ahead = json.loads(path.read_text())
        ahead['report_version'] = detect.REPORT_VERSION + 1
        newer = Path(tmp) / 'newer.json'
        newer.write_text(json.dumps(ahead))
        check('a report from a newer tool is refused rather than guessed at',
              detect.read_report(newer)[0] is None)

        # named by hand, because nothing about that machine can be detected
        out = Path(tmp) / 'EFI'
        r = run([sys.executable, 'tools/setup.py', '--answers', '3,2,10,3,9,1,3,1,1',
                 '--out', str(out)])
        check('naming the hardware of another machine builds', r.returncode == 0)
        if r.returncode == 0:
            have = {p.name for p in (out / 'OC' / 'Kexts').iterdir()}
            check('what was named is added', 'IntelMausi.kext' in have
                  and 'IntelBluetoothFirmware.kext' in have, sorted(have))
            check('what was declined is not', 'AirportItlwm.kext' not in have)
            written = (out.parent / 'NEXT-STEPS.txt')
            # the USB follow-up applies to every machine, so the file exists;
            # what must not be there is advice about hardware nobody described
            check('the follow-up is written even with nothing detected',
                  written.exists())
            body = written.read_text() if written.exists() else ''
            check('and it claims nothing about graphics it cannot see',
                  'Intel graphics' not in body and 'framebuffer id' not in body)


def undecodable_output():
    """A byte the encoding cannot name must cost that byte, not the listing.

    On a Turkish Windows the PnP listing carries names in a code page Python was
    decoding without an error handler, and the reader thread inside subprocess
    died on the first bad byte: stdout came back empty and a laptop full of PCI
    devices reported none of them."""
    out = detect._run([sys.executable, '-c',
                       "import sys; sys.stdout.buffer.write("
                       "b'8086:0a16 \\x81\\x8d name\\n')"])
    check('output survives a byte the encoding has no character for',
          '8086:0a16' in out and out.endswith('name\n'), repr(out))
    check('nothing comes back as None, which no caller checks for',
          isinstance(detect._run(['definitely-not-a-command-here']), str))


def scripted_answers():
    """One answer string has to work whether the extra question appears or not.

    The line in CI that builds from real detection cannot know what the runner
    has, so it ends in a decline. That only works if a spare answer is harmless
    when the question it was for never came - which is what this pins down. It
    is checked here rather than left to whichever runner happens to be handed
    out, since a runner with no NVMe drive proves nothing."""
    fixture = 'tools/fixtures/no-hardware.json'
    with tempfile.TemporaryDirectory() as tmp:
        with_drive = Path(tmp) / 'with' / 'EFI'
        without = Path(tmp) / 'without' / 'EFI'
        a = run([sys.executable, 'tools/setup.py', '--machine', fixture,
                 '--nvme', 'Samsung SSD 970 EVO',
                 '--answers', '2,10,3,9,3', '--out', str(with_drive)])
        b = run([sys.executable, 'tools/setup.py', '--machine', fixture,
                 '--answers', '2,10,3,9,3', '--out', str(without)])
        check('the same answers build with the extra question', a.returncode == 0)
        check('and without it, the spare answer being harmless', b.returncode == 0)
        if a.returncode == 0:
            check('declining leaves the kext out',
                  not (with_drive / 'OC' / 'Kexts' / 'NVMeFix.kext').exists())
        short = run([sys.executable, 'tools/setup.py', '--machine', fixture,
                     '--nvme', 'Samsung SSD 970 EVO',
                     '--answers', '2,10,3,9', '--out', str(Path(tmp) / 'short' / 'EFI')],
                    may_fail=True)
        check('running out of answers says so instead of reading a closed stdin',
              short.returncode != 0 and 'ran out' in (short.stdout + short.stderr),
              short.returncode)


def hardware_summary():
    """The screen shown before any question, composed from the same tables."""
    import summary
    toshiba = {
        'cpu': 'Intel(R) Core(TM) i5-4200U CPU @ 1.60GHz', 'generation': 'haswell',
        'laptop': True, 'ps2': True, 'nvme': [], 'hda_ids': ['10ec:0283'],
        'gpu_devices': [{'id': '8086:0a16', 'name': 'Intel(R) HD Graphics Family'}],
        'pci_ids': ['8086:1559', '8086:08b3'], 'usb_ids': ['8087:07dc'],
        'peripherals': [
            {'kind': 'pointing device', 'name': 'Alps Pointing-device',
             'usb': False, 'virtual': False, 'driver': 'i8042prt'},
            {'kind': 'card reader', 'name': 'Realtek PCIE CardReader',
             'usb': False, 'virtual': False, 'driver': 'rtsper'},
            {'kind': 'keyboard', 'name': 'Uzak Masaustu Klavye',
             'usb': False, 'virtual': True, 'driver': 'terminpt'}]}
    by_part = {}
    for r in summary.rows(toshiba):
        by_part.setdefault(r['part'], []).append(r)
    check('a machine that works says so on every row it has data for',
          not [r for rs in by_part.values() for r in rs
               if r['verdict'] == summary.UNSUPPORTED], by_part)
    check('the network rows name the kext, not just a yes',
          'IntelMausi.kext' in by_part['Ethernet'][0]['detail'], by_part.get('Ethernet'))
    check('a PS/2 trackpad is covered by the profile, and says which',
          by_part['Trackpad'][0]['verdict'] == summary.SUPPORTED, by_part.get('Trackpad'))
    check('a card reader stays unknown rather than being guessed at',
          by_part['Card reader'][0]['verdict'] == summary.UNKNOWN)

    desktop = dict(toshiba, laptop=False, ps2=False, peripherals=[],
                   cpu='Intel(R) Core(TM) i9-14900K', generation='raptor-lake',
                   hda_ids=['ffff:ffff'],
                   # an Alchemist A770, not a B580: a B580 runs on
                   # intel-gpu-macos-driver now and is reported as such, so it
                   # is no longer an example of a card nothing drives
                   gpu_devices=[{'id': '8086:56a0', 'name': 'Intel Arc A770'},
                                {'id': '8086:a780', 'name': 'Intel UHD Graphics 770'}])
    parts = [r['part'] for r in summary.rows(desktop)]
    verdicts = {(r['part'], r['what']): r['verdict'] for r in summary.rows(desktop)}
    # the UHD 770 has no Apple driver, and WhateverXe, a community one, lists
    # its id: Apple's answer and the community's, side by side, as for a B580
    check('an unsupported card is called out, and a UHD 770 is the driver WhateverXe lists',
          [v for (p_, _), v in verdicts.items() if p_ == 'Graphics']
          == [summary.UNSUPPORTED, summary.THIRD_PARTY], verdicts)
    check('a codec AppleALC does not carry is not called supported',
          verdicts[('Audio', 'ffff:ffff')] == summary.UNSUPPORTED, verdicts)
    check('a desktop with no pointing device gets no trackpad row',
          'Trackpad' not in parts, parts)

    blank, complaint = detect.read_report('tools/fixtures/no-hardware.json')
    check('a machine nothing is known about renders without claiming anything',
          complaint is None and not [r for r in summary.rows(blank)
                                     if r['verdict'] == summary.SUPPORTED])
    check('and it still renders', len(summary.render(blank, 'nothing')) > 3)
    check('a table of nothing but unknown is not worth printing',
          not summary.worth_showing(blank))
    check('one that says something is', summary.worth_showing(toshiba))

    # the model the machine printed, rather than the name of the driver set
    named = dict(toshiba, pci_ids=['8086:1559', '10ec:8168', '8086:08b3'],
                 device_names={'8086:1559': 'Intel(R) Ethernet Connection I218-V',
                               '10ec:8168': 'Realtek PCIe GBE Family Controller',
                               '8086:08b3': 'Intel(R) Dual Band Wireless-AC 3160'})
    net = {}
    for r in summary.rows(named):
        net.setdefault(r['part'], []).append(r)
    check('a card is named as the machine names it, not as its driver set',
          [r['what'] for r in net['Wi-Fi']] == ['Intel(R) Dual Band Wireless-AC 3160'],
          net.get('Wi-Fi'))
    check('two cards of one kind are both listed, not just the first',
          len(net['Ethernet']) == 2, net.get('Ethernet'))
    check('the device id survives however long the note is',
          all('[' in r['detail'] for rs in
              (net['Ethernet'], net['Wi-Fi'], net['Bluetooth']) for r in rs), net)
    check('Intel Wi-Fi says it is built per release, since that is why it is asked',
          'one build per macOS' in net['Wi-Fi'][0]['detail'], net['Wi-Fi'])
    check('a set with version-bounded extras says how many',
          '+3' in net['Bluetooth'][0]['detail'], net['Bluetooth'])
    # a DW1820A: the Wi-Fi half came out unrecognised while the Bluetooth half
    # was found, because AirportBrcmFixup declares its devices in IONameMatch
    brcm = dict(toshiba, pci_ids=['14e4:43a3'], usb_ids=['0a5c:6412'],
                device_names={'14e4:43a3': 'Dell Wireless 1820A 802.11ac'})
    rows_by = {}
    for r in summary.rows(brcm):
        rows_by.setdefault(r['part'], []).append(r)
    check('a Broadcom Wi-Fi card is recognised, not left unknown',
          rows_by['Wi-Fi'][0]['verdict'] == summary.SUPPORTED, rows_by['Wi-Fi'])
    check('and it names the kext that patches it',
          'AirportBrcmFixup.kext' in rows_by['Wi-Fi'][0]['detail'], rows_by['Wi-Fi'])
    check('the bluetooth row names the kext the build keys on, not a sibling',
          'BrcmPatchRAM3.kext' in rows_by['Bluetooth'][0]['detail'], rows_by['Bluetooth'])

    check('falling back to the set label when the machine named nothing',
          summary.rows(dict(named, device_names={}))[3]['what'] == 'Intel Ethernet')


def device_names():
    """The model beside each id, from each source's own shape."""
    windows = ('PCI\\VEN_8086&DEV_1559&SUBSYS_00011179&REV_04\\3&x|'
               'Intel(R) Ethernet Connection I218-V')
    lspci = ('00:19.0 Ethernet controller: Intel Corporation Ethernet Connection '
             'I218-V [8086:1559] (rev 04)')
    lsusb = 'Bus 001 Device 004: ID 8087:07dc Intel Corp. Bluetooth wireless interface'
    check('Windows names the device after the pipe',
          detect._names(windows, detect.PCI_PATTERNS) ==
          {'8086:1559': 'Intel(R) Ethernet Connection I218-V'})
    check('lspci names it before the bracketed id, not the revision after it',
          detect._names(lspci, detect.PCI_PATTERNS) ==
          {'8086:1559': 'Intel Corporation Ethernet Connection I218-V'})
    check('lsusb names it after the id',
          detect._names(lsusb, detect.USB_PATTERNS) ==
          {'8087:07dc': 'Intel Corp. Bluetooth wireless interface'})
    check('a line with no id contributes nothing',
          detect._names('some heading', detect.PCI_PATTERNS) == {})


def xeons_that_name_their_generation():
    """Issue #110: a Xeon E-2176M laptop read as an unknown processor.

    Most Xeon names say nothing a table here can use, and those still get no
    guess. E-2100/E-2200 and E3 vN say it in a numbering of their own."""
    import summary
    cases = [
        ('Intel(R) Xeon(R) E-2176M  CPU @ 2.70GHz', True, 'coffee-lake-whiskey-lake'),
        ('Intel(R) Xeon(R) E-2276M CPU @ 2.80GHz', True, 'coffe-lake-plus'),
        ('Intel(R) Xeon(R) E-2146G CPU @ 3.50GHz', False, 'coffe-lake'),
        ('Intel(R) Xeon(R) E-2176M CPU @ 2.70GHz', False, 'coffee-lake-whiskey-lake'),
        ('Intel(R) Xeon(R) CPU E3-1505M v5 @ 2.80GHz', True, 'sky-lake'),
        ('Intel(R) Xeon(R) CPU E3-1230 v3 @ 3.30GHz', False, 'haswell'),
        ('Intel(R) Xeon(R) CPU E5-2680 v4 @ 2.40GHz', False, None),
        ('Intel(R) Xeon(R) W-2135 CPU @ 3.70GHz', False, None),
    ]
    for brand, laptop, want in cases:
        got = detect.cpu_generation(brand, laptop)
        check(f'{brand.split("(R) ")[-1][:22]} -> {want}', got == want, got)
    hw = {'cpu': cases[0][0], 'generation': cases[0][2], 'laptop': True}
    cpu = summary.rows(hw)[0]
    check('and the E-2176M laptop is a supported processor on the Machine pane',
          cpu['part'] == 'CPU' and cpu['verdict'] == summary.SUPPORTED, cpu)


def a_wifi_download_is_the_file_that_was_recorded():
    """AirportItlwm runs in the kernel, and it was downloaded unchecked."""
    import hashlib
    import io
    import zipfile
    import itlwm
    s = itlwm.variant_set()
    check('every Wi-Fi build it can download has its SHA-256 recorded',
          all(re.fullmatch(r'[0-9a-f]{64}', v.get('sha256', '')) for v in s['variant'])
          and len({v['sha256'] for v in s['variant']}) == len(s['variant']))

    def made(*names):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            for n in names:
                z.writestr(n, b'x')
        return buf.getvalue()
    whole = ('AirportItlwm.kext/Contents/Info.plist', 'AirportItlwm.kext/Contents/MacOS/AirportItlwm')
    good = made(*whole)
    real, cache = itlwm.variant_set, itlwm.CACHE
    asked = []

    def serve(blob):
        def get(address):
            asked.append(address)
            if isinstance(blob, Exception):
                raise blob
            return blob
        return get

    def recorded(blob):
        fake = dict(s, variant=[dict(v, sha256=hashlib.sha256(blob).hexdigest())
                                if v['asset'] == 'Ventura' else v for v in s['variant']])
        itlwm.variant_set = lambda: fake
    with tempfile.TemporaryDirectory() as tmp:
        try:
            itlwm.CACHE = Path(tmp) / 'cache'
            left = lambda: sorted(p.name for p in itlwm.CACHE.glob('*')) if itlwm.CACHE.exists() else []  # noqa: E731
            path, note = itlwm.resolve(22, get=serve(good))
            check('a file that is not the recorded one is refused, and nothing is kept',
                  path is None and 'not the file that was recorded' in note and left() == [], (note, left()))
            # an unchecked copy from before this was checked
            old = itlwm.CACHE / f'{s["release"]}-Ventura' / 'AirportItlwm.kext'
            (old / 'Contents').mkdir(parents=True)
            path, note = itlwm.resolve(22, allow_download=False)
            check('a cached copy nothing vouches for is not used', path is None, note)
            path, note = itlwm.resolve(22, get=serve(OSError('no network')))
            check('nor when there is no network to fetch it again', path is None
                  and 'could not be downloaded' in note, note)
            recorded(good)
            path, note = itlwm.resolve(22, get=serve(good))
            check('the recorded file is used, from the release that is named', path is not None
                  and (path / 'Contents/MacOS/AirportItlwm').exists()
                  and asked[-1].endswith(f'/{s["release"]}/AirportItlwm_{s["release"]}_stable_Ventura.kext.zip'),
                  (note, asked[-1]))
            check('and nothing half-made is left beside it', left() == [f'{s["release"]}-Ventura'], left())
            n = len(asked)
            path, note = itlwm.resolve(22, get=serve(OSError()))
            check('the second time it comes from the cache', path is not None and len(asked) == n, note)
            for blob, what in ((b'not a zip', 'not a zip'), (made('AirportItlwm.kext/Contents/Info.plist'), 'has no driver in it'),
                               (made(*whole, '../outside'), 'reaches outside its folder')):
                shutil.rmtree(itlwm.CACHE, ignore_errors=True)
                recorded(blob)
                path, note = itlwm.resolve(22, get=serve(blob))
                check(f'a download that {what} is refused even at the recorded hash',
                      path is None and left() == [] and not (Path(tmp) / 'outside').exists(), (note, left()))
            itlwm.variant_set = lambda: dict(s, variant=[{k: x for k, x in v.items() if k != 'sha256'}
                                                         for v in s['variant']])
            n = len(asked)
            path, note = itlwm.resolve(22, get=serve(good))
            check('and one with no hash recorded is never asked for', path is None and len(asked) == n, note)
        finally:
            itlwm.variant_set, itlwm.CACHE = real, cache


def detection_gaps():
    """Four things the tables knew and the tools were not reading."""
    import inputdev
    from hwtable import acpi_ids as hwtable_acpi_ids
    from hwtable import pci_ids as hwtable_pci_ids

    # a masked term covers a range, and the mask is not a second device
    got = hwtable_pci_ids('0x9d608086&0xFFFCFFFF')
    check('a masked IOPCIMatch expands to the range it covers',
          got == {'8086:9d60', '8086:9d61', '8086:9d62', '8086:9d63'}, sorted(got))
    check('the mask itself never becomes a device id',
          not any(i.startswith('ffff') or i.endswith(':ffff') for i in got), sorted(got))
    check('an unmasked term is unchanged', hwtable_pci_ids('0x8cb18086') == {'8086:8cb1'})
    check('a term matching a whole vendor is not expanded into 65536 of them',
          hwtable_pci_ids('0x000010de&0x0000ffff') == set())

    check('ACPI names are read from IONameMatch',
          hwtable_acpi_ids(['INT33C2', 'AMDI0010', 'pci14e4,43a3']) ==
          {'INT33C2', 'AMDI0010'})
    check('an instance path is not mistaken for an ACPI id',
          detect.acpi_names('ACPI\\PNP0C0C\\2&daba3ff&2') == ['PNP0C0C'])
    check('Linux names them its own way, and only the ones shaped like an id',
          detect.acpi_names('INT3433:00\nLNXSYSTM:00') == ['INT3433'])

    # Haswell and Broadwell put the controller on ACPI, and AMD only ever does
    check('an ACPI-only I2C controller is found', inputdev.controllers([], ['INT33C2']))
    check('including AMD, which has no PCI id at all',
          inputdev.controllers([], ['AMDI0010']))
    check('a PCI one still is', inputdev.controllers(['8086:9d60'], []))
    check('and something unrelated is not',
          not inputdev.controllers(['8086:15b8'], ['PNP0C0C']))
    kexts = inputdev.entries([], False, ['INT33C2'])[1]
    check('and it brings the kexts',
          [k['BundlePath'] for k in kexts] == I2C_KEXTS, kexts)

    # the machines most likely to have an SMBus trackpad heard nothing about it
    ps2_only = inputdev.notes([], [])
    check('a machine with no I2C controller is told about SMBus anyway',
          'VoodooRMI.kext' in ps2_only and 'VoodooSMBus.kext' in ps2_only)
    check('and told that neither was added for it',
          'Neither kext is added automatically' in ps2_only)

    # nothing gets cut off a verdict
    import summary
    long_note = {'part': 'Graphics', 'what': 'card', 'verdict': summary.UNSUPPORTED,
                 'detail': 'x' * 40 + ' ' + 'y' * 40}
    out = summary.render({'cpu': None, 'pci_ids': []})
    check('the summary still renders with nothing to say', len(out) > 2)
    # An NVIDIA id no name list carries, so no chip family can claim it and the
    # whole-vendor rule is what answers. That rule used to need the word
    # "nvidia" in the reported name, so a card the machine called anything else
    # came out unknown.
    nvidia = {'generation': 'raptor-lake', 'laptop': False, 'pci_ids': [],
              'gpu_devices': [{'id': '10de:ffff', 'name': 'Some Card'}]}
    graphics = [r for r in summary.rows(nvidia) if r['part'] == 'Graphics']
    check('a card is judged on its vendor id, not on what it happens to be called',
          graphics and graphics[0]['verdict'] == summary.UNSUPPORTED, graphics)
    check('a long verdict wraps instead of losing its caveat',
          any('Turing' in l for l in summary.render(nvidia)))

    # and a card the chip family does claim is answered by the family, which is
    # the whole point: a GTX 760 is Kepler and ran until Big Sur
    kepler = dict(nvidia, gpu_devices=[{'id': '10de:1187', 'name': 'GTX 760'}])
    row = [r for r in summary.rows(kepler) if r['part'] == 'Graphics'][0]
    check('a card the family claims is not swept up by the vendor rule',
          row['verdict'] == summary.SUPPORTED, row)


def broadcom_wifi():
    """A Lilu plugin declares its devices somewhere else, and it was being missed."""
    import advise
    import netkexts
    check('IONameMatch is read the way IOKit writes it',
          hwtable_name_ids('pci14e4,43a3') == {'14e4:43a3'})
    check('anything that is not a pci name is left alone',
          hwtable_name_ids(['IOResourceMatch', 'pci8086,1559']) == {'8086:1559'})
    matched = advise.matched_kexts(['14e4:43a3'], [])
    check('a Broadcom card matches the kext that covers it',
          matched == {'AirportBrcmFixup.kext'}, matched)
    added, _ = netkexts.entries(matched, None)
    check('and it goes in with the bound its README gives',
          [(e['BundlePath'], e['MinKernel']) for e in added]
          == [('AirportBrcmFixup.kext', '14.0.0')], added)
    check('so it is left out of a release older than that',
          netkexts.entries(matched, 13)[0] == [])


def framebuffers():
    """Two sources, and they have to agree where they overlap."""
    import igpu
    import setup as guided
    fb = ocgen.read_toml('data/framebuffer.toml')['framebuffer']
    check('the whole list is parsed, not one table', len(fb) > 100, len(fb))
    check('every entry carries what tells it apart',
          all(e['type'] in ('mobile', 'desktop') and 'stolen' in e for e in fb))
    check('the byte-swapped form is right',
          [e['data'] for e in fb if e['value'] == '0x591B0000'] == ['00001b59'],
          [e['data'] for e in fb if e['value'] == '0x591B0000'])
    known = {e['value'].lower() for e in fb}
    guide = [c['value'].lower() for g in ocgen.read_toml('data/gpu.toml')['igpu']
             for key in ('laptop_platform_id', 'desktop_platform_id')
             for c in g.get(key, [])]
    check('every id the guide names is in the manual too, so neither has drifted',
          all(v in known for v in guide), [v for v in guide if v not in known])

    cands = igpu.candidates('kaby-lake', True)
    check('a laptop generation now has more than the one the guide names',
          len(cands) > 1, len(cands))
    check("the guide's pick is still first", cands[0]['value'] == '0x591b0000', cands[0])
    check('headless is last however it was spelled',
          all('headless' not in c['label'].lower()
              for c in cands[:len([c for c in cands
                                   if 'headless' not in c['label'].lower()])]))
    check('a desktop generation gets desktop framebuffers',
          all(e['type'] == 'desktop' for e in igpu.documented('kaby-lake', False)))

    check('leaving the key out asks for it to be removed, not merely unset',
          igpu.props_for(None)[igpu.IGPU_PATH]['AAPL,ig-platform-id'] is None)
    check('the no-acceleration id says whose testing it rests on',
          'maintainer' in igpu.NO_ACCELERATION['note'])
    check('and it is offered as a choice, not written by default',
          igpu.report('kaby-lake', True, True)[1][igpu.IGPU_PATH]['AAPL,ig-platform-id']
          != 'hex:' + igpu.NO_ACCELERATION['data'])

    # the fast path must never be reachable on a guess
    check('a machine with no generation gets no fast path',
          guided.profile_from({'laptop': True}) is None)
    check('nor one where the form factor is unknown',
          guided.profile_from({'generation': 'kaby-lake'}) is None)
    check('nor an AMD laptop, which has no profile',
          guided.profile_from({'laptop': True,
                               'generation': 'ryzen-threadripper'}) is None)
    check('nor an AMD desktop with an unusable core count',
          guided.profile_from({'laptop': False, 'cores': 3,
                               'generation': 'ryzen-threadripper'}) is None)
    ok = guided.profile_from({'laptop': True, 'generation': 'kaby-lake', 'oem': 'hp'})
    check('a machine with all of it does', ok == ('laptop', None, 'kaby-lake', None, 'hp'), ok)
    unknown_oem = guided.profile_from({'laptop': True, 'generation': 'kaby-lake',
                                       'oem': 'toshiba'})
    check('and a brand with no overlay falls back rather than failing',
          unknown_oem and unknown_oem[4] is None, unknown_oem)


def native_device_ids():
    """A generation being supported is not every part in it being supported."""
    import gpu
    native = ocgen.read_toml('data/framebuffer.toml')['native']
    check('every generation with framebuffers has its device ids too',
          len(native) == 58, len(native))
    # the Ivy Bridge section writes "DevIDs :" with a space; matching strictly
    # dropped that whole generation and said nothing
    check('including Ivy Bridge, whose heading is punctuated differently',
          gpu.native_ids('ivy-bridge') == {'8086:0152', '8086:0156',
                                           '8086:0162', '8086:0166'},
          sorted(gpu.native_ids('ivy-bridge')))
    check('Comet Lake is read apart from Coffee Lake, though they share a section',
          gpu.native_ids('comet-lake') == {'8086:9bc8', '8086:9bc5', '8086:9bc4'},
          sorted(gpu.native_ids('comet-lake')))
    check('and Coffee Lake does not inherit Comet Lake ids',
          '8086:9bc4' not in gpu.native_ids('coffe-lake'))

    listed = gpu.classify({'id': '8086:5916', 'name': 'Intel HD Graphics 620'},
                          'kaby-lake')
    check('an id on the list is called natively supported',
          listed[0] == 'works' and 'natively supported' in listed[1]['family'], listed)

    # Whiskey Lake sits in a supported generation and is not on the list, and
    # the document says exactly what it needs: a faked device-id
    whiskey = gpu.classify({'id': '8086:3ea0', 'name': 'Intel UHD Graphics 620'},
                           'coffee-lake-whiskey-lake')
    check('an id off the list is still supported, not condemned',
          whiskey[0] == 'works', whiskey)
    check('and the reason it is flagged is the faked device-id, not support',
          'faked device-id' in whiskey[1]['note'], whiskey[1])
    check('the table row stays one line about it',
          whiskey[1]['family'].endswith('not natively'), whiskey[1]['family'])

    check('an unsupported generation is untouched by any of this',
          gpu.classify({'id': '8086:4680', 'name': 'Intel UHD Graphics 770'},
                       'alder-lake')[0] == 'unsupported')
    check('and a generation with no list gets no claim either way',
          gpu.native_ids('rocket-lake') == set())


def workflow_flags():
    """Every flag CI passes has to be one the tool actually has, spelled in full.

    argparse accepts an unambiguous prefix, so --acpi worked until --acpi-ids
    and --acpi-tables both existed and it became "ambiguous option". Nothing
    fails at the point the flag is added; it fails later, in a job that only
    runs on dispatch."""
    import ast
    declared = {}
    for tool in sorted(Path('tools').glob('*.py')):
        names = set()
        for node in ast.walk(ast.parse(tool.read_text())):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == 'add_argument'):
                for arg in node.args:
                    if isinstance(arg, ast.Constant) and str(arg.value).startswith('--'):
                        names.add(arg.value)
        if names:
            declared[tool.name] = names | {'--help'}

    used, bad = 0, []
    for wf in sorted(Path('.github/workflows').glob('*.yml')):
        for line in wf.read_text().splitlines():
            line = line.strip()
            if line.startswith('#'):
                continue
            for tool, names in declared.items():
                if f'tools/{tool}' not in line and not (
                        tool == 'setup.py' and 'HackintoshEFIBuilder.exe' in line):
                    continue
                for flag in re.findall(r'(?<![\w-])--[a-z][a-z-]*', line):
                    used += 1
                    if flag not in names:
                        bad.append(f'{wf.name}: {flag} is not a flag of {tool}')
    check('every flag the workflows pass is spelled in full', not bad, bad)
    check('and there were flags to check', used > 20, used)


def runner_independence():
    """No job may answer menus against whatever machine it lands on.

    A fixed --answers string only means one thing if the questions are fixed,
    and they are not: they depend on what was detected. The Windows job answered
    a laptop's questions on a Hyper-V Xeon and ran out halfway."""
    bad = []
    for wf in sorted(Path('.github/workflows').glob('*.yml')):
        # a command can be split over lines with a backslash or a backtick, and
        # the --machine that makes it deterministic is often on the first of them
        joined, buffer = [], ''
        for number, line in enumerate(wf.read_text().splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith('#'):
                continue
            start = number if not buffer else start          # noqa: F821 - set below
            buffer += ' ' + stripped
            if stripped.endswith(('\\', '`')):
                continue
            joined.append((start, buffer))
            buffer = ''
        for number, command in joined:
            if '--answers' not in command:
                continue
            answers = re.search(r'--answers\s+(\S+)', command)
            first = answers.group(1).split(',')[0] if answers else ''
            fixed = ('--machine' in command or '--no-detect' in command
                     or re.search(r'\$[A-Z0-9]+', command)
                     # 2 and 3 at the scope question are "another machine", which
                     # takes the report or the by-name path and detects nothing
                     or first in ('2', '3'))
            if not fixed:
                bad.append(f'{wf.name}:{number} {command.strip()[:70]}')
    # no exceptions: the one job that wanted to build from real detection uses
    # --check instead, which asks nothing
    check('no job answers menus against a machine it cannot predict', not bad, bad)


def frozen_build():
    """What PyInstaller cannot see, and therefore has to be told."""
    import ast
    spec = Path('tools/pyinstaller.spec').read_text()
    named = set(re.findall(r"'([\w.]+)'", spec))
    for tree in ('SSDTTime', 'gibMacOS'):
        wanted = set()
        for f in sorted(Path('vendor/tools', tree).rglob('*.py')):
            for node in ast.walk(ast.parse(f.read_text(encoding='utf-8', errors='replace'))):
                if isinstance(node, ast.Import):
                    wanted |= {a.name.split('.')[0] for a in node.names}
                elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                    wanted.add(node.module.split('.')[0])
        # only the standard library: the Python 2 fallbacks in its try blocks
        # are not there to be found, and the frozen build is Python 3
        wanted = {m for m in wanted if m in sys.stdlib_module_names}
        missing = sorted(wanted - named)
        check(f'every module {tree} imports is named in the spec', not missing, missing)
    check('and the offline tools are in the bundle',
          all(f"'{m}'" in spec for m in ('fullinstaller', 'offline', 'unplugged')))

    r = run([sys.executable, 'tools/setup.py', '--check-tools'])
    check('and the builder can load the tools on demand', r.returncode == 0)


def window_stays_open():
    """A console the program opened for itself dies with it, taking the summary.

    Somebody who double-clicks the executable sees a window flash and nothing
    else: the warnings, the path to the EFI and the ROM reminder all go with it.
    So the frozen build waits for a key - and only the frozen build, only on a
    terminal, and never under --answers, or CI would hang."""
    import setup as guided
    src = Path('tools/setup.py').read_text()
    check('the pause is only for the frozen build',
          "if not getattr(sys, 'frozen', False) or SCRIPTING or UI.protocol:" in src)
    # a front end has no key to press and no window to keep open; waiting for
    # one would hang the build behind a prompt nobody can see
    check('and never when a front end is driving', 'or UI.protocol:' in src)
    check('and a refusal is printed before it, not swallowed',
          'if isinstance(exc.code, str):' in src)

    # unfrozen, it must be a no-op whatever stdin is
    check('nothing waits when running from a clone', guided.hold() is None)

    r = run([sys.executable, 'tools/setup.py', '--machine', '/tmp/nope.json'],
            may_fail=True)
    check('a refusal still exits non-zero', r.returncode == 1, r.returncode)
    check('and says why', 'does not exist' in (r.stdout + r.stderr))


def unattended_ssdts():
    """Six patches decide from the tables alone; the rest ask, and must not be
    answered for somebody.

    Run against tools/fixtures/acpi, a DSDT written here rather than dumped, so
    this works on every platform and not only where tables can be read."""
    import acpi
    check('the automatic set is named and described',
          all(len(row) == 3 and all(row) for row in acpi.AUTOMATIC), acpi.AUTOMATIC)
    check('a press-enter is answered', acpi._auto_grab('Press [enter] to go on') == '')
    for prompt in ('Please select an option:', 'Enter the model identifier: ', ''):
        try:
            acpi._auto_grab(prompt)
            check(f'a real question is refused: {prompt!r}', False, 'it answered')
        except acpi._Unattended:
            check(f'a real question is refused: {prompt!r}', True)

    # SSDTTime shows every table it writes in Finder, through osascript. A
    # recent macOS asks whether this program may control Finder and the build
    # waits on that dialog for ever - this section hung on it before anything
    # failed. The tool's reveal has to be gone before it is run.
    class _Tool:
        class u: pass
        class re:
            @staticmethod
            def reveal(*_a, **_k): raise RuntimeError('reveal was called')
    quiet = acpi.quiet_screen(_Tool())
    try:
        quiet.re.reveal('/nowhere', True)
        check('the tool is stopped from opening Finder', True)
    except RuntimeError:
        check('the tool is stopped from opening Finder', False, 'reveal still runs')
    if not acpi.available():
        return
    import contextlib
    import io
    with tempfile.TemporaryDirectory() as tmp:
        with contextlib.redirect_stdout(io.StringIO()):
            results, complaint = acpi.run(Path(tmp) / 'acpi',
                                          tables='tools/fixtures/acpi',
                                          unattended=True, laptop=False)
        check('it runs against a DSDT and writes a Results folder',
              results is not None, complaint)
        if not results:
            return
        made = {p.name for p in Path(results).iterdir()}
        # the fixture has an EC, an RTC, an SMBus device and two Processors
        for want in ('SSDT-EC.aml', 'SSDT-PLUG.aml', 'SSDT-SBUS-MCHC.aml'):
            check(f'{want} was worked out from the tables', want in made, sorted(made))
        aml, add, patches = acpi.collect(results)
        check('and they collect into Add entries', len(add) == len(aml) and add)

    # the fixture's HPET IRQs conflict on purpose, which makes fix_hpet ask -
    # and the guard has to refuse rather than send it a blank line
    with tempfile.TemporaryDirectory() as tmp:
        work = acpi.prepare(Path(tmp) / 'w')
        module = acpi.load(work)
        ssdt = module.SSDT()
        # the real tool, as any caller gets it, with what it would run counted
        ran = []
        ssdt.re.r.run = lambda *a, **_k: ran.append(a) or ('', '', 0)
        ssdt.re.reveal(str(work), True)
        check('and the real tool asks nothing of Finder, however it is made', not ran, ran)
        ssdt.u.grab = acpi._auto_grab
        with contextlib.redirect_stdout(io.StringIO()):
            ssdt.dsdt = ssdt.load_dsdt(str(Path('tools/fixtures/acpi').resolve()))
            outcomes = {n: o for n, o, _ in acpi.automatic(ssdt, laptop=False)}
        check('a patch that asks is reported, not answered',
              outcomes.get('SSDT-HPET') == acpi.ASKED, outcomes)
        check('and the ones that do not ask still ran',
              outcomes.get('SSDT-EC') in (acpi.WROTE, acpi.NOT_NEEDED), outcomes)


def ssdt_flow():
    """One question, then the facts, then one question about what is left.

    Three answers up front read as a puzzle to solve before anything has
    happened. The choice belongs after the outcomes, not before them."""
    import acpi
    src = Path('tools/setup.py').read_text()
    check('there is one question to start with, not three',
          "'Work out the SSDTs for this machine?'" in src)
    check('and one about the rest, after the outcomes',
          "'Open SSDTTime to work through those too?'" in src)
    check('every patch never attempted is named',
          len(acpi.ASKS) >= 6 and all(len(x) == 2 and all(x) for x in acpi.ASKS),
          acpi.ASKS)
    named = {n for n, _ in acpi.ASKS} | {n for _, n, _ in acpi.AUTOMATIC}
    check('so nothing the tool can do is invisible', len(named) >= 12, sorted(named))

    src = Path('tools/setup.py').read_text()
    # offering to work out the SSDTs and then saying "no ACPI tables were
    # loaded" is offering something and not doing it. Building for this machine
    # means the tables are right here.
    flow = src[src.index('def run_ssdts('):src.index('def profile_from(')]
    check('the tables are dumped when none were handed in',
          'acpi.dump(' in flow and 'if not tables:' in flow)
    check('and the menu run uses the same ones',
          "acpi.run(Path(a.out).parent / 'ssdt-menus', tables," in flow)
    # the menus used to be refused under a front end, because the tool reads
    # its own input and there was no terminal to read from. It has one input
    # function and this passes a replacement into it.
    check('a front end is offered the menus rather than sent to a console',
          'ask=tool_answer if UI.protocol' in flow
          and 'Run the console builder' not in src)
    check('and the answer goes back through the same path as every other',
          "_answer(t='prompt'" in src[src.index('def tool_answer('):
                                      src.index('def run_ssdts(')])
    import acpi as _acpi
    import inspect
    check('the tool takes the replacement where its own input goes',
          'ask' in inspect.signature(_acpi.run).parameters)

    if not acpi.available():
        return
    import contextlib
    import io
    with tempfile.TemporaryDirectory() as tmp:
        outcomes = []
        with contextlib.redirect_stdout(io.StringIO()):
            acpi.run(Path(tmp) / 'a', tables='tools/fixtures/acpi',
                     unattended=True, outcomes=outcomes)
        kinds = {o for _, o, _ in outcomes}
        check('the outcomes are the three plain ones',
              kinds <= {acpi.WROTE, acpi.NOT_NEEDED, acpi.ASKED}, kinds)
        wrote = [n for n, o, _ in outcomes if o == acpi.WROTE]
        check('and "written" means a file appeared', wrote, outcomes)
        # the fixture's HPET conflicts, so exactly this is what the person sees
        asked = [n for n, o, _ in outcomes if o == acpi.ASKED]
        check('a patch that wants an answer is one of them', asked == ['SSDT-HPET'],
              asked)


def frozen_names():
    """Names a frozen build takes away, which the vendored code still uses.

    And names it takes for itself: PyInstaller ships hooks for packages on
    PyPI, and a hook fires on the module name alone. `tools/usb.py` made the
    frozen build die inside pyusb's hook, in a traceback naming a package this
    repository has never heard of. It is `tools/stick.py` now.

    PyInstaller does not run site.py, so `exit` and `quit` do not exist. SSDTTime
    quits with `exit(0)`: unfrozen that is a SystemExit and is caught, frozen it
    is a NameError that killed the whole builder the moment somebody finished
    making their SSDTs. Reproduced with a one-line frozen probe before fixing."""
    import builtins
    import acpi
    had = {n: getattr(builtins, n, None) for n in ('exit', 'quit')}
    try:
        for name in had:
            if hasattr(builtins, name):
                delattr(builtins, name)
        acpi.restore_site_builtins()
        check('exit is put back when it is not there', hasattr(builtins, 'exit'))
        try:
            builtins.exit(0)
            check('and calling it raises SystemExit', False, 'it returned')
        except SystemExit:
            check('and calling it raises SystemExit', True)
        except BaseException as exc:                # noqa: BLE001
            check('and calling it raises SystemExit', False, repr(exc))
    finally:
        for name, value in had.items():
            if value is not None:
                setattr(builtins, name, value)

    # a module here that shares a name with a hooked package on PyPI breaks
    # the frozen build and nothing else, so it is invisible until a release
    try:
        import _pyinstaller_hooks_contrib.stdhooks as hooks
        where = Path(hooks.__file__).parent
    except Exception:                               # noqa: BLE001 - optional
        where = None
    if where is None:
        check('PyInstaller is not here, so its hook names cannot be checked',
              True, 'skipped')
    else:
        hooked = {h.stem[len('hook-'):].split('.')[0]
                  for h in where.glob('hook-*.py')}
        ours = {f.stem for f in Path('tools').glob('*.py')}
        clash = sorted(ours & hooked)
        check('no module here is named after a package PyInstaller hooks',
              not clash, clash)

    # the tool must not take the builder down with it whatever it does
    src = Path('tools/acpi.py').read_text()
    check('and nothing the tool throws is left to reach the builder',
          'except BaseException' in src)


def the_windows_only_ways_this_broke():
    """Every one of these was invisible on the machine this is written on.

    A window on Windows showed raw JSON in the middle of the ACPI step, then
    skipped it, then - once that was fixed - dumped a second set of tables on
    top of the first and refused them all. Three faults, none reachable from
    macOS or Linux, each found by somebody running it."""
    # a pipe on Windows is cp1252, and BroadTek's README says `Kernel → Add`:
    # the engine stopped with exit 1 while quoting it. Reproduced here by
    # giving a pipe the same code page.
    env = dict(os.environ, PYTHONIOENCODING='cp1252')
    said = subprocess.run([sys.executable, '-c',
                           "import sys; sys.path.insert(0, 'tools'); import ui; "
                           "print('Kernel \u2192 Add, T\u00fcrk\u00e7e \u0131')"],
                          capture_output=True, env=env)
    check('a quote with an arrow in it does not stop the engine on a cp1252 pipe',
          said.returncode == 0, said.stderr.decode(errors='replace')[-200:])
    check('  and it arrives as the UTF-8 the window reads',
          said.stdout.decode('utf-8', errors='strict').startswith('Kernel \u2192 Add, T\u00fcrk\u00e7e'))
    import io as _io
    import ui as _ui
    out = _io.StringIO()
    _ui.Protocol(out=out).emit(t='text', text='Kernel \u2192 Add')
    check('  and the window\'s JSON channel is plain ASCII either way',
          out.getvalue().isascii() and '\\u2192' in out.getvalue())
    import acpi as acpimod
    import shutil

    # 1. the tool clears the screen by asking the shell to, and that process
    # inherits stdout - which under a front end is the JSON protocol
    source = Path('tools/acpi.py').read_text()
    check('the screen-clearing is turned off before the tool runs',
          'def quiet_screen' in source)
    check('and both ways in go through it',
          source.count('quiet_screen(module.SSDT())') == 2,
          source.count('quiet_screen(module.SSDT())'))

    class Pretend:
        class u:
            @staticmethod
            def cls():
                raise AssertionError('it cleared the screen')
    acpimod.quiet_screen(Pretend)
    Pretend.u.cls()          # no longer the one that raises

    # 2. the working copy is emptied before it is filled, and "acpi" and
    # "ACPI" are one directory on Windows and macOS. A dump of 22 tables
    # became "no valid .aml files were found".
    with tempfile.TemporaryDirectory() as where:
        base = Path(where)
        tables = base / 'ACPI'
        tables.mkdir()
        shutil.copy2('tools/fixtures/acpi/DSDT.aml', tables / 'DSDT.aml')
        got, complaint = acpimod.run(base / 'acpi', str(tables),
                                     unattended=True, outcomes=[])
        if (base / 'acpi').exists() and os.path.samefile(base / 'acpi', tables):
            check('a working copy that is the tables folder is refused',
                  got is None and 'same folder' in complaint, complaint[:80])
            check('and the tables are still there afterwards',
                  (tables / 'DSDT.aml').exists())
        else:
            check('this filesystem tells the two names apart, so nothing to '
                  'collide', True, 'case-sensitive here')

    # 3. the dumper does not replace what is already in the folder: run it
    # twice and both DSDT.AML and dsdt.dat survive, and SSDTTime then refuses
    # the lot - "multiple files with DSDT signature passed"
    with tempfile.TemporaryDirectory() as where:
        into = Path(where) / 'ACPI'
        into.mkdir()
        (into / 'DSDT.AML').write_bytes(b'x')
        (into / 'dsdt.dat').write_bytes(b'x')
        ok, said = acpimod.clear_dump(into)
        check('a dump empties the folder it writes into',
              ok and not list(into.iterdir()), said)
        (into / 'notes.md').write_text('somebody put this here')
        ok, said = acpimod.clear_dump(into)
        check('but not a folder holding anything else', not ok, said)
        check('and it says what stopped it', 'notes.md' in said, said)
        # the folder somebody actually hit had SSDTTime's own tree in it,
        # uppercased, left by a build from before the ACPI/acpi collision was
        # fixed. Saying so beats leaving them to work out why LICENSE is there.
        for name in ('LICENSE', 'README.MD', 'SSDTTIME.PY'):
            (into / name).write_text('from an older build')
        ok, said = acpimod.clear_dump(into)
        check('and names an older build when that is what it looks like',
              not ok and 'an older build left here' in said, said)
        check('missing is fine, there is nothing to clear',
              acpimod.clear_dump(Path(where) / 'nope')[0])

    # and the builder does not name them so they can collide in the first place
    flow = Path('tools/setup.py').read_text()
    check('the dump and the working copy have names that cannot collide',
          "'ssdt-work'" in flow and "/ 'ACPI'" in flow)
    # every call, not only the first: the one behind "open the menus" was
    # missed, so answering yes got the refusal and carried on as though no
    check('and no call still uses the colliding name',
          "parent / 'acpi'" not in flow,
          [l for l in flow.splitlines() if "parent / 'acpi'" in l])
    # and what CI looks for has to be where the rename put it: the Windows
    # job checked acpi/Results and the folder is ssdt-work/Results now
    for made in (Path('.github/workflows/windows-exe.yml'),
                 Path('.github/workflows/validate.yml')):
        said = made.read_text()
        check(f'{made.name} looks for Results where the rename put it',
              '/acpi/Results' not in said and 'acpi/Results' not in said,
              [l for l in said.splitlines() if 'acpi/Results' in l])


def acpi_tables():
    """SSDTTime is driven, not reimplemented, so the wiring is what is checked."""
    import acpi
    check('the tree is vendored', (Path('vendor/tools/SSDTTime/SSDTTime.py')).exists())
    check('with its licence beside it',
          (Path('vendor/tools/SSDTTime/LICENSE')).exists())
    check('and the ACPICA notice travels with the binaries, as 3.3 requires',
          'Intel Corp' in Path('vendor/tools/iasl/ACPICA-LICENSE.txt').read_text())
    if acpi.available():
        ok, detail = acpi.verify()
        check('every compiler is the file that was checked', ok, detail)
        with tempfile.TemporaryDirectory() as tmp:
            work = acpi.prepare(Path(tmp) / 'w')
            names = {p.name for p in (work / 'Scripts').iterdir()}
            # the tool looks for iasl beside its own Scripts and nowhere else
            check('the compiler lands where the tool looks for it',
                  any(n.startswith('iasl') for n in names), sorted(names))
            # and the legacy one is there so it never reaches for the network
            check('including the legacy one, so nothing is downloaded',
                  any('legacy' in n for n in names), sorted(names))
            module = acpi.load(work)
            ssdt = module.SSDT()
            check('which the tool then finds', ssdt.d.iasl and
                  str(work) in str(ssdt.d.iasl), ssdt.d.iasl)
            check('and the legacy one too', bool(ssdt.d.iasl_legacy))

    # two SSDTs doing the same job is not additive
    check('a generic SSDT and a tailored one are the same job',
          acpi.same_purpose('SSDT-PLUG-DRTNIA.aml', 'SSDT-PLUG.aml'))
    check('so are the EC ones',
          acpi.same_purpose('SSDT-EC-USBX-LAPTOP.aml', 'SSDT-EC.aml'))
    check('but PNLF and PLUG are not',
          not acpi.same_purpose('SSDT-PNLF.aml', 'SSDT-PLUG.aml'))

    with tempfile.TemporaryDirectory() as tmp:
        results = Path(tmp) / 'Results'
        results.mkdir()
        (results / 'SSDT-PLUG.aml').write_bytes(b'SSDT' + bytes(32))
        import plistlib
        with open(results / 'patches_OC.plist', 'wb') as fh:
            plistlib.dump({'ACPI': {'Patch': [{'Comment': 'x', 'Find': b'EC0_',
                                               'Replace': b'EC__'}]}}, fh)
        aml, add, patches = acpi.collect(results)
        check('the SSDTs and the patches are read out of what it wrote',
              [p.name for p in aml] == ['SSDT-PLUG.aml'] and len(patches) == 1,
              (aml, patches))
        # the fixture above writes three keys of the fifteen OpenCore wants,
        # which is what a config that ocvalidate rejects looks like
        check('a patch missing keys is completed rather than passed through',
              set(patches[0]) == set(acpi.PATCH_DEFAULTS), sorted(patches[0]))
        check('and the Add entry points at the file by name',
              add[0]['Path'] == 'SSDT-PLUG.aml' and add[0]['Enabled'])

        out = Path(tmp) / 'EFI'
        r = run([sys.executable, 'tools/build.py', '--platform', 'laptop',
                 '--cpu', 'kaby-lake', '--acpi', str(results), '--out', str(out)])
        check('a build folds them in', r.returncode == 0)
        if r.returncode == 0:
            cfg = ocgen.load_plist(out / 'OC' / 'config.plist')
            by_path = {e['Path']: e for e in cfg['ACPI']['Add']}
            check('the tailored SSDT goes in',
                  by_path.get('SSDT-PLUG.aml', {}).get('Enabled'), sorted(by_path))
            check('the generic one it replaces is turned off, not left fighting it',
                  by_path.get('SSDT-PLUG-DRTNIA.aml', {}).get('Enabled') is False,
                  sorted(by_path))
            check('and the file is copied in beside the others',
                  (out / 'OC' / 'ACPI' / 'SSDT-PLUG.aml').exists())
            found = [p for p in cfg['ACPI']['Patch'] if bytes(p['Find']) == b'EC0_']
            check('the patch is the tool\'s own, not one rebuilt from reading it',
                  len(found) == 1, found)
            again = run([sys.executable, 'tools/build.py', '--platform', 'laptop',
                         '--cpu', 'kaby-lake', '--acpi', str(results),
                         '--out', str(Path(tmp) / 'twice')])
            cfg2 = ocgen.load_plist(Path(tmp) / 'twice' / 'OC' / 'config.plist')
            check('and building twice does not add it twice',
                  len([p for p in cfg2['ACPI']['Patch']
                       if bytes(p['Find']) == b'EC0_']) == 1)


def usb_mapping():
    """The tool is vendored whole and driven, so what matters is the wiring."""
    import usbmap
    tool = usbmap.available()
    check('the tool is here', tool is not None, tool)
    if tool:
        ok, detail = usbmap.verify(tool)
        check('and it is the file that was checked', ok, detail)
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / 'Windows.exe'
            fake.write_bytes(b'not the tool')
            check('a file that is not would be refused', not usbmap.verify(fake)[0])
    check('it is only offered where it can run',
          usbmap.runnable_here() == (sys.platform == 'win32'))

    # which map was written decides what comes out of the EFI, and the native
    # ones do not ride on USBToolBox.kext
    utb = usbmap.OUTPUTS['UTBMap.kext']
    native = usbmap.OUTPUTS['USBMap.kext']
    check('a UTBMap keeps USBToolBox.kext and drops the catch-all',
          utb['needs'] == ['USBToolBox.kext'] and utb['drops'] == ['UTBDefault.kext'])
    check('a native map drops both',
          set(native['drops']) == {'UTBDefault.kext', 'USBToolBox.kext'}
          and not native['needs'])
    lock = ocgen.read_toml('vendor/tools.lock')['tool']['USBToolBox/Windows.exe']
    check('the lock records the licence, since it is somebody else\'s binary',
          lock['license'] == 'MIT' and (Path('vendor/tools/USBToolBox/LICENSE')).exists())


def third_party():
    """What we ship that somebody else wrote, and under what."""
    import thirdparty
    ours = thirdparty.upstreams()
    lic = thirdparty.read_licences()
    check('every vendored kext with an upstream has that licence read',
          set(ours) <= set(lic), sorted(set(ours) - set(lic)))
    check('and the answer is recorded, not guessed',
          all(e.get('licence') for e in lic.values()))
    # the point of the report: these are not a problem to be fixed, they are a
    # fact to be visible
    stated = {r for r, e in lic.items() if e['licence'] != thirdparty.NONE_STATED}
    check('some are copyleft, which is an obligation and not an error',
          any(e['licence'].startswith('GPL') for e in lic.values()))
    check('and some state nothing at all', len(stated) < len(lic), sorted(lic))

    cands = thirdparty.candidates()
    check('every candidate names a licence, since that decides vendoring',
          all(c.get('licence') for c in cands), cands)
    check('and says what it would cover', all(c.get('covers') for c in cands))
    counted = [c for c in cands if c.get('ids')]
    check('the ones with a release carry ids read from the kext itself',
          counted and all(all(':' in i for i in c['ids']) for c in counted))
    have = {i for d in ocgen.read_toml('data/hardware.toml')['driver'] for i in d['ids']}
    check('and every one of those ids is genuinely new',
          all(set(c['ids']) - have for c in counted),
          [c['name'] for c in counted if not set(c['ids']) - have])
    check('an archived project with no release says so rather than looking uncounted',
          any(c.get('unreleased') for c in cands))

    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()) as out:
        rc = thirdparty.main([])
    text = out.getvalue()
    check('the report runs offline', rc == 0 and 'What this repository ships' in text)
    check('and names the kexts with no upstream recorded at all',
          'no upstream recorded' in text)


def card_readers():
    """macOS ships no driver for these; one project does and publishes a table."""
    import summary
    d = ocgen.read_toml('data/cardreader.toml')
    check('the device table is parsed, not retyped', len(d['device']) >= 15,
          len(d['device']))
    check('and it keeps the ones the project does not drive yet',
          any(not e['supported'] for e in d['device']))
    check('with the systems it says it was tested on',
          any('Monterey' in s for s in d['driver']['systems']), d['driver']['systems'])
    check('and its licence, since vendoring it would need one',
          d['driver']['license'] == 'BSD-3-Clause')

    base, _ = detect.read_report('tools/fixtures/thinkpad-e570.json')
    def reader(hw_id):
        hw = dict(base, peripherals=base['peripherals'] + [
            {'kind': 'card reader', 'name': 'Realtek PCIE CardReader',
             'id': hw_id, 'driver': 'rtsper', 'usb': False, 'virtual': False}])
        return [r for r in summary.rows(hw) if r['part'] == 'Card reader'][0]

    good = reader('PCI\\VEN_10EC&DEV_5227')
    check('a reader the driver drives is called supported',
          good['verdict'] == summary.SUPPORTED, good)
    check('and the row says the kext is not shipped here',
          'not shipped here' in good['detail'], good)
    notyet = reader('PCI\\VEN_10EC&DEV_5261')
    check('one the project lists and does not drive is not called unknown',
          notyet['verdict'] == summary.UNSUPPORTED, notyet)
    other = reader('PCI\\VEN_1217&DEV_8621')
    check('and one no driver here knows stays unknown',
          other['verdict'] == summary.UNKNOWN, other)


def load_order():
    """OpenCore loads kexts in list order, so a dependency listed late is inert.

    Not a rule anybody here invented: the reference manual states it and says to
    read OSBundleLibraries for the answer, which is where the graph comes from.
    A config that gets this wrong does not fail loudly - the dependent kext just
    never loads, and whatever it was for does not work."""
    import kextorder
    deps = kextorder.graph()
    check('the graph is read from the kexts, not written down',
          deps.get('WhateverGreen.kext') == {'Lilu.kext'}, deps.get('WhateverGreen.kext'))
    check('a plugin is a bundle path of its own, as the manual says',
          'VoodooRMI.kext' in deps.get(
              'VoodooRMI.kext/Contents/PlugIns/RMISMBus.kext', set()),
          deps.get('VoodooRMI.kext/Contents/PlugIns/RMISMBus.kext'))
    check('and a kext with no libraries needs nothing',
          not deps.get('Lilu.kext'), deps.get('Lilu.kext'))

    wrong = [{'BundlePath': 'WhateverGreen.kext', 'Enabled': True},
             {'BundlePath': 'Lilu.kext', 'Enabled': True}]
    found = kextorder.check(wrong, deps)
    check('the wrong way round is caught', len(found) == 1 and
          found[0][:2] == ('WhateverGreen.kext', 'Lilu.kext'), found)
    right = list(reversed(wrong))
    check('and the right way round is not', not kextorder.check(right, deps))
    off = [{'BundlePath': 'WhateverGreen.kext', 'Enabled': True},
           {'BundlePath': 'Lilu.kext', 'Enabled': False}]
    check('a dependency that is present but disabled counts as absent',
          kextorder.check(off, deps)[0][2] == 'is not in the config',
          kextorder.check(off, deps))

    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()) as printed:
        rc = kextorder.main([])
    check('every published config is in order', rc == 0, printed.getvalue())

    # and a build that adds kexts keeps it that way
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / 'EFI'
        r = run([sys.executable, 'tools/setup.py',
                 '--machine', 'tools/fixtures/thinkpad-e570.json',
                 '--answers', '1,9,1,1', '--out', str(out)])
        check('a build with kexts added succeeds', r.returncode == 0,
              (r.stdout or r.stderr)[-200:])
        if r.returncode == 0:
            cfg = ocgen.load_plist(out / 'OC' / 'config.plist')
            problems = kextorder.check(cfg['Kernel']['Add'], deps)
            check('and what was added is still in order', not problems, problems)


def smbus_trackpad():
    """The machine names its own SMBus controller, which says which bus it is on.

    A Synaptics or ELAN trackpad on SMBus puts its vendor's driver on the SMBus
    device, and Windows reports the device under that name. Until this, nothing
    read here could tell an SMBus trackpad from a PS/2 one, so both kexts were
    only ever named in the notes."""
    import inputdev
    import summary
    real = {'8086:9d23': 'Synaptics SMBus Driver'}
    check('a vendor on the SMBus is read as the trackpad being there',
          inputdev.smbus_trackpad(real)[0] == 'smbus-synaptics',
          inputdev.smbus_trackpad(real))
    check('ELAN too',
          inputdev.smbus_trackpad({'8086:9d23': 'ELAN SMBus Device'})[0] == 'smbus-elan')
    check('an SMBus controller nobody claimed says nothing',
          inputdev.smbus_trackpad({'8086:9d23': 'Intel(R) SMBus - 9D23'})[0] is None)
    check('nor does a Synaptics device that is not on the SMBus',
          inputdev.smbus_trackpad({'8086:9d60': 'Synaptics Pointing Device'})[0] is None)
    # saying yes is not "add one kext": the project gives an ordered set and one
    # plugin that has to come out, and two VoodooInput kexts at once is the
    # failure it is warning about
    rule = inputdev.smbus_rule('smbus-synaptics')
    check('the rule carries the whole ordered set',
          rule['kexts'] == ['VoodooRMI.kext',
                            'VoodooRMI.kext/Contents/PlugIns/VoodooInput.kext',
                            'VoodooSMBus.kext',
                            'VoodooRMI.kext/Contents/PlugIns/RMISMBus.kext'],
          rule['kexts'])
    check("and what the profile's has to stop doing",
          rule['disable'] == ['VoodooPS2Controller.kext/Contents/PlugIns/'
                              'VoodooInput.kext'], rule.get('disable'))
    check('every plugin it names is in the vendored kext',
          all((Path('EFI/OC/Kexts') / k).exists() for k in rule['kexts']),
          [k for k in rule['kexts'] if not (Path('EFI/OC/Kexts') / k).exists()])
    check('and the check to run in macOS afterwards is quoted',
          'Intertouch Support' in rule['macos_check'])

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / 'EFI'
        r = run([sys.executable, 'tools/build.py', '--platform', 'laptop',
                 '--cpu', 'kaby-lake', '--disable-kexts', rule['disable'][0],
                 '--out', str(out)])
        check('a build can turn one off without taking it out', r.returncode == 0)
        if r.returncode == 0:
            cfg = ocgen.load_plist(out / 'OC' / 'config.plist')
            by = {k['BundlePath']: k for k in cfg['Kernel']['Add']}
            check('it is off', by[rule['disable'][0]]['Enabled'] is False)
            check('and still there, so turning it back on is one edit',
                  rule['disable'][0] in by)

    base, _ = detect.read_report('tools/fixtures/thinkpad-e570.json')
    ps2_only = {r['part']: r for r in summary.rows(base)}['Trackpad']
    check('without it the row still says PS/2', 'PS/2' in ps2_only['detail'], ps2_only)
    on_smbus = dict(base, device_names={**base['device_names'], **real})
    row = {r['part']: r for r in summary.rows(on_smbus)}['Trackpad']
    check('with it the row names the kext instead',
          'VoodooRMI.kext' in row['detail'], row)
    # both controllers are present on these laptops; only one carries the pad
    check('and the PS/2 controller being there too does not win',
          'PS/2' not in row['detail'], row)


def macos_window():
    """Where each part bounds macOS, and what the intersection of those is."""
    import summary
    e570, _ = detect.read_report('tools/fixtures/thinkpad-e570.json')

    ranges = ocgen.read_toml('data/framebuffer.toml')['support']
    check('every generation states its macOS range', len(ranges) == 7, len(ranges))
    skl = [r for r in ranges if r['codename'] == 'SKL']
    check('including the one that writes "Officially supported"',
          skl and (skl[0]['min_darwin'], skl[0]['max_darwin']) == (15, 21), skl)
    ivy = [r for r in ranges if r['codename'] == 'Capri']
    check('and one whose floor is older than data/macos.toml lists',
          ivy and ivy[0]['min_darwin'] == 12, ivy)
    kbl = [r for r in ranges if r['codename'] == 'KBL/ABL']
    check('a generation with no ceiling records none rather than inventing one',
          kbl and kbl[0]['max_darwin'] == 0, kbl)

    parts = {w[0]: w for w in summary.macos_windows(e570)}
    check('the iGPU bounds it', 'Intel graphics' in parts, sorted(parts))
    check('so does a kext the card actually needs',
          parts.get('Broadcom Wi-Fi', (None, None, None))[1] == 14, parts)
    check('but a kext that only improves a device does not',
          'Non-Apple NVMe' not in parts, sorted(parts))

    floor, ceiling = summary.macos_range(e570)
    check('the oldest is the highest floor of them all',
          floor[1] == 16 and floor[0] == 'Intel graphics', floor)
    # This used to read "with nothing capped, there is no ceiling". Something
    # is capped now: AirportBrcmFixup patches Apple's Broadcom driver, and its
    # own README lists that driver as removed from macOS 14 ("[14+] Use with
    # OCLP"), so data/network.toml stops the set at Ventura. The card in this
    # machine is a DW1820A, so the machine really does top out there - and
    # saying so is the point. The part that sets it has to be named.
    check('the newest is the lowest ceiling of them all',
          ceiling and ceiling[0] == 'Broadcom Wi-Fi' and ceiling[2] == 22, ceiling)

    haswell = dict(e570, generation='haswell',
                   gpu_devices=[{'id': '8086:0a16', 'name': 'Intel HD Graphics 4400'}])
    floor, ceiling = summary.macos_range(haswell)
    check('a generation macOS dropped does cap it',
          ceiling and ceiling[2] == 21, ceiling)

    # an iGPU that has been run and found not to accelerate bounds nothing
    cml, _ = detect.read_report('tools/fixtures/comet-lake-h.json')
    check('a field report takes the iGPU out of the reckoning',
          'Intel graphics' not in {w[0] for w in summary.macos_windows(cml)},
          summary.macos_windows(cml))

    rendered = '\n'.join(summary.render(e570, 'test'))
    check('the range reaches the screen', 'Sierra 10.12 to Ventura 13' in rendered,
          [l for l in rendered.splitlines() if 'macOS' in l])
    check('and the kext that stops it says so on its own row',
          'up to Ventura' in rendered,
          [l for l in rendered.splitlines() if 'Brcm' in l])
    check('with what these tables cannot see said next to it',
          'SMBIOS' in rendered and 'discrete card' in rendered)


def field_reports():
    """An observation outranks a rule written for the generation, and says so."""
    import gpu
    import summary
    ten = {'cpu': 'Intel(R) Core(TM) i5-10200H CPU @ 2.40GHz',
           'generation': 'comet-lake', 'laptop': True, 'pci_ids': [], 'ps2': False,
           'gpu_devices': [{'id': '8086:9bc4', 'name': 'Intel(R) UHD Graphics'}]}
    other = dict(ten, cpu='Intel(R) Core(TM) i5-10210U CPU @ 1.60GHz')

    check('the generation rule alone would call this one supported',
          gpu.igpu_verdict('comet-lake')[0] == 'works')
    found = gpu.field_igpu(ten['cpu'])
    check('the field report is matched on the processor', found and
          found['status'] == 'unsupported', found)
    check('and it names who observed it and what they saw',
          found and found['observed_by'] and 'acceleration' in found['observed'])
    check('another processor of the same generation is untouched',
          gpu.field_igpu(other['cpu']) is None)

    rows = {r['part']: r for r in summary.rows(ten)}
    check('so the summary calls it unsupported',
          rows['Graphics']['verdict'] == summary.UNSUPPORTED, rows['Graphics'])
    check('with the observation as the reason, not a table',
          'reported by' in rows['Graphics']['detail'], rows['Graphics'])
    check('and the rest of the generation still reads supported',
          {r['part']: r for r in summary.rows(other)}['Graphics']['verdict']
          == summary.SUPPORTED)

    lines = gpu.report(ten['gpu_devices'], 'comet-lake', ten['cpu'])[0]
    check('the graphics section agrees with the summary',
          any('not supported' in l for l in lines), lines)


def provenance():
    """The report has to be readable off the files, not off a memory of them."""
    import provenance as prov
    table = prov.catalogue()
    kinds = {r['kind'] for r in table}
    check('every row declares one of the kinds',
          kinds <= {prov.DERIVED, prov.QUOTED, prov.MEASURED,
                    prov.REPORTED, prov.NONE}, kinds)
    check('every row names what it does not cover',
          all(r['gap'] for r in table))
    hardware = [r for r in table if r['file'] == 'data/hardware.toml'][0]
    real = sum(len(d['ids']) for d in ocgen.read_toml('data/hardware.toml')['driver'])
    check('the counts are read from the files, not typed',
          str(real) in hardware['count'], hardware['count'])
    # AMD integrated graphics moves between the two as the table fills: it is
    # NONE while nobody has run one and REPORTED once somebody has, so pinning
    # a frozen set here would fail the day a row is added.
    empty = {r['area'] for r in table if r['kind'] == prov.NONE}
    check('the areas with no source are named as such',
          empty >= {'Camera', 'Drivers OpenCore does not build'}, sorted(empty))
    amd = [r for r in table if r['area'] == 'AMD integrated graphics'][0]
    rows = int(re.search(r'\d+', amd['count']).group())
    check('and AMD integrated graphics is one of them only while it is empty',
          (amd['kind'] == prov.NONE) == (rows == 0), (amd['kind'], amd['count']))
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()) as printed:
        rc = prov.main([])
    check('and it runs', rc == 0 and 'Where the answers come from' in printed.getvalue())


def tables_match_sources():
    with tempfile.TemporaryDirectory() as tmp:
        gen = Path(tmp) / 'hardware.toml'
        r = run([sys.executable, 'tools/hwtable.py', 'EFI/OC/Kexts', '--out', str(gen)])
        if r.returncode != 0:
            check('the hardware table regenerates', False)
            return
        check('the hardware table still matches the kexts',
              gen.read_text() == Path('data/hardware.toml').read_text())
        table = ocgen.read_toml('data/hardware.toml')['driver']
        roles = {d['role'] for d in table}
        check('every role the tools read is in it',
              {'ethernet', 'wifi', 'bluetooth', 'trackpad'} <= roles, sorted(roles))
        check('no id is a leftover mask',
              not [i for d in table for i in d['ids']
                   if i.startswith('ffff') or i.endswith(':ffff')])


def front_end_protocol():
    """The same flow, driven as a front end would drive it.

    Two surfaces is two things to get wrong, so what is checked here is that
    there are not two: the same questions in the same order, and a config that
    differs from the console's only where it is meant to - the SMBIOS serials,
    which are generated fresh every run."""
    import json
    import ui

    check('a line keeps the tone the console would have shown it in',
          ui.spans('\033[32mdone\033[0m') == [{'tone': 'green', 'text': 'done'}],
          ui.spans('\033[32mdone\033[0m'))
    check('and a line with no codes is one plain span',
          ui.spans('plain') == [{'tone': 'plain', 'text': 'plain'}])

    with tempfile.TemporaryDirectory() as tmp:
        console = Path(tmp) / 'console' / 'EFI'
        front = Path(tmp) / 'front' / 'EFI'
        typed = run([sys.executable, 'tools/setup.py', '--no-detect',
                     '--answers', '2,10,3,9', '--out', str(console)])
        check('the console still builds', typed.returncode == 0)

        # answered by name rather than by number, which is the point of the
        # event: a front end draws the rows and never has to count them
        want = {'What kind of machine is this?': 'laptop',
                'Which CPU generation?': 'kaby-lake',
                'Board or laptop brand?': 'hp',
                'Which macOS are you installing?': 22}
        proc = subprocess.Popen(
            [sys.executable, 'tools/setup.py', '--no-detect', '--protocol',
             '--out', str(front)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
            encoding='utf-8', bufsize=1)
        asked, events, built, rc = [], [], None, None
        for line in proc.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                check('every line is one JSON object', False, line[:70])
                break
            events.append(event['t'])
            if event['t'] == 'ask':
                asked.append(event['question'])
                pick = want.get(event['question'])
                n = next((o['n'] for o in event['options'] if o['value'] == pick), 1)
                proc.stdin.write(json.dumps({'id': event['id'], 'value': str(n)}) + '\n')
                proc.stdin.flush()
            elif event['t'] == 'prompt':
                proc.stdin.write(json.dumps({'id': event['id'], 'value': ''}) + '\n')
                proc.stdin.flush()
            elif event['t'] == 'built':
                built = event['out']
            elif event['t'] == 'done':
                rc = event['rc']
        proc.wait()

        check('it says what it is before anything else', events[:1] == ['hello'], events[:1])
        check('and how it ended, last', events[-1] == 'done', events[-1])
        check('the front end was asked the same four questions', len(asked) == 4, asked)
        check('and one of them was which macOS',
              'Which macOS are you installing?' in asked, asked)
        check('it built', rc == 0 and proc.returncode == 0, rc)
        check('and said where', built and Path(built).exists(), built)

        if typed.returncode == 0 and rc == 0:
            import plistlib

            def without_serials(path):
                """The config, minus what is generated fresh on every run.

                Counting differing lines instead was wrong in a way that only
                showed in CI: two runs can draw the same serial, and then two
                lines match by luck and the count is short."""
                with open(path, 'rb') as fh:
                    plist = plistlib.load(fh)
                generic = plist.get('PlatformInfo', {}).get('Generic', {})
                for key in ('SystemUUID', 'SystemSerialNumber', 'MLB'):
                    generic.pop(key, None)
                return plist

            a = without_serials(console / 'OC' / 'config.plist')
            b = without_serials(front / 'OC' / 'config.plist')
            check('the two configs are the same everywhere else', a == b,
                  [k for k in set(a) | set(b) if a.get(k) != b.get(k)])

    # every module that prints in colour asks the same question about it
    for name in ('advise', 'kextorder', 'provenance', 'summary', 'thirdparty', 'setup'):
        source = Path('tools') / f'{name}.py'
        check(f'{name} takes its colours from one place',
              'ui.colours(' in source.read_text()
              and "os.environ.get('NO_COLOR')" not in source.read_text())


def machine_document():
    """What a front end opens on: the same summary, as values.

    The risk here is two answers to one question - a screen that says something
    the printed table does not. So the document is built from the same rows,
    and what is checked is that they cannot drift apart."""
    import json
    import summary

    hw = json.loads(Path('tools/fixtures/thinkpad-e570.json').read_text())
    hw = hw.get('hardware', hw)
    doc = summary.document(hw, 'a fixture')

    printed = summary.rows(hw)
    check('a row for every row the table has', len(doc['rows']) == len(printed))
    check('and the same verdicts',
          [r['verdict'] for r in doc['rows']] == [r['verdict'] for r in printed])

    # the sentence and the field have to agree: pulling the kext out of the
    # prose is what this replaced, and a row where they disagree would be a
    # screen contradicting the text underneath it
    for r in doc['rows']:
        for k in r['kexts']:
            check(f"{r['part']}: {k['bundle']} is the one the sentence names",
                  k['bundle'].replace('.kext', '') in r['detail']
                  or k['bundle'] in r['detail'], r['detail'])

    # the note is what the columns cannot say. A screen that draws the kext in
    # its own column and repeats it underneath has said one thing twice.
    for r in doc['rows']:
        for k in r['kexts']:
            check(f"{r['part']}: the note does not repeat {k['bundle']}",
                  k['bundle'].replace('.kext', '') not in r['note'], r['note'])
        for i in r['ids']:
            check(f"{r['part']}: the note does not repeat {i}", i not in r['note'])
    check('and the console sentence is untouched',
          'AirportBrcmFixup.kext' in next(
              r for r in doc['rows'] if r['part'] == 'Wi-Fi')['detail'])

    wifi = next(r for r in doc['rows'] if r['part'] == 'Wi-Fi')
    facts = wifi['kexts'][0]
    check('a vendored kext carries its upstream', facts['upstream'], facts)
    check('and a link built from it',
          facts['url'] == f"https://github.com/{facts['upstream']}", facts['url'])
    check('and the licence this repository read from that project',
          facts['licence'] and facts['licence'] != 'none stated', facts['licence'])
    check('and whether it is actually here', facts['shipped'] is True)
    check('the version is the vendored one, not a remembered one',
          facts['version'] == ocgen.read_toml(
              Path('vendor/kexts.lock'))['kext'][facts['bundle']]['version'])

    check('the macOS floor names what set it',
          doc['macos']['from']['version'] == '10.12'
          and doc['macos']['from_because'] == 'Intel graphics', doc['macos'])

    # a Mac reports none of its own hardware, and eight unknown rows is noise
    blank = json.loads(Path('tools/fixtures/no-hardware.json').read_text())
    blank = blank.get('hardware', blank)
    check('a machine nothing is known about says so instead',
          summary.document(blank)['worth_showing'] is False)

    with tempfile.TemporaryDirectory() as tmp:
        r = run([sys.executable, 'tools/setup.py', '--describe',
                 '--machine', 'tools/fixtures/thinkpad-e570.json',
                 '--out', str(Path(tmp) / 'EFI')])
        check('--describe writes one JSON object and stops', r.returncode == 0
              and len(r.stdout.strip().splitlines()) == 1, r.returncode)
        if r.returncode == 0:
            written = json.loads(r.stdout)
            check('naming the report it was given as the source',
                  written['source'].startswith('report'), written['source'])
            check('and it is the same document', written['rows'] == doc['rows'])


def machine_name():
    """What a machine calls itself, and when that is worth repeating.

    A vendor who left the field at its default has said nothing, and printing
    "To Be Filled By O.E.M." as a machine's name is worse than printing the
    processor: it looks like an answer."""
    import detect

    check('a laptop is named by the field Lenovo puts the name in',
          detect.model_name({'laptop': True, 'version': 'ThinkPad E570',
                             'model': '20H5006TTX'}) == 'ThinkPad E570')
    check('and by the product name where that field is a version',
          detect.model_name({'laptop': True, 'version': '1.0',
                             'model': 'Inspiron 5570'}) == 'Inspiron 5570')
    check('a desktop is named by its board, which is what it is',
          detect.model_name({'laptop': False, 'model': 'System Product Name',
                             'board': 'ASUSTeK PRIME Z390-A'}) == 'ASUSTeK PRIME Z390-A')
    for empty in ('To Be Filled By O.E.M.', 'Default string', 'System Product Name',
                  '', '   ', 'Rev 1.02', 'x.x'):
        check(f'{empty!r} names nothing',
              detect.model_name({'laptop': True, 'version': empty}) is None)
    check('and nothing at all is nothing', detect.model_name({}) is None)

    # this machine, whatever it is: the point is that it does not throw
    named = detect.probe().get('model')
    check('probing this machine returns a name or None',
          named is None or isinstance(named, str), named)


def embedded_fonts():
    """Two faces travel inside the window, so two licences travel with them."""
    fonts = Path('gui/Assets/Fonts')
    if not fonts.exists():
        check('the fonts directory is there', False)
        return
    have = {p.name for p in fonts.glob('*.ttf')}
    check('the faces the window asks for are present',
          have == {'InstrumentSans-Regular.ttf', 'InstrumentSans-SemiBold.ttf',
                   'IBMPlexMono-Regular.ttf'}, sorted(have))
    # "Plex" is a Reserved Font Name, so that file has to be the published one
    check('nothing asks for a Plex weight that is not published',
          'IBMPlexMono-Medium' not in Path('gui/App.axaml').read_text())
    for licence in ('OFL-InstrumentSans.txt', 'OFL-IBMPlexMono.txt'):
        text = (fonts / licence).read_text(encoding='utf-8', errors='replace')
        check(f'{licence} is the licence it claims to be',
              'SIL OPEN FONT LICENSE' in text.upper())
    # a modified font under the OFL may not keep the original's reserved name,
    # and these two were cut from a variable font
    readme = (fonts / 'README.md').read_text(encoding='utf-8')
    check('the modified files say they are modified',
          'instancer' in readme and 'renamed' in readme)
    check('and the build embeds them rather than asking the system',
          'AvaloniaResource Include="Assets/Fonts/*.ttf"'
          in Path('gui/Shell.csproj').read_text())


def macos_registry():
    """A Mac's own devices, read from the registry rather than the report of it.

    system_profiler answers with nothing at all on Apple silicon - measured on
    an M1 Pro, SPPCIDataType printed zero lines - while the IORegistry on the
    same machine had the Wi-Fi, the Bluetooth and the card reader. This matters
    on a PC already running macOS, where the machine being described is the
    machine being converted."""
    import detect

    check('an id is little-endian in the registry and big-endian everywhere else',
          detect._le(b'\xe4\x14\x00\x00') == '14e4', detect._le(b'\xe4\x14'))
    check('and nothing is not an id', detect._le(None) is None and detect._le(b'\x01') is None)
    check('a name stops at the first NUL', detect._text(b'BCM4387\x00junk') == 'BCM4387')

    plist = b"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><array><dict>
  <key>vendor-id</key><data>axAAAA==</data>
  <key>device-id</key><data>DBAAAA==</data>
  <key>IOName</key><string>pci-bridge</string>
  <key>IORegistryEntryChildren</key><array><dict>
    <key>vendor-id</key><data>5BQAAA==</data>
    <key>device-id</key><data>M0QAAA==</data>
    <key>model</key><data>QkNNNDM4NwA=</data>
  </dict></array>
</dict></array></plist>"""

    was = detect._run
    try:
        detect._run = lambda cmd, shell=False: (
            plist.decode() if 'IOPCIDevice' in cmd else '')
        pci, usb, hda, roles, drivers = detect.macos_devices()
    finally:
        detect._run = was

    check('a nested device is found, not only the bridge above it',
          '[14e4:4433]|BCM4387' in pci, pci)
    check('and the bridge as well, since it is a device with an id',
          '[106b:100c]' in pci, pci)
    check('an id with no name has no trailing bar',
          '[106b:100c]|' not in pci, pci)
    check('the lines parse with the reader that already exists',
          detect._pairs(pci, detect.PCI_PATTERNS) == {'14e4:4433', '106b:100c'},
          detect._pairs(pci, detect.PCI_PATTERNS))
    check('and the name comes back with the id it was beside',
          detect._names(pci, detect.PCI_PATTERNS).get('14e4:4433') == 'BCM4387',
          detect._names(pci, detect.PCI_PATTERNS))
    check('nothing is invented for the classes that answered nothing',
          usb == '' and hda == '')

    # a combo chip gives both halves the same `compatible`, so the entry name
    # has to win or the Bluetooth is reported as a second Wi-Fi
    wifi = {'IORegistryEntryName': 'wlan', 'compatible': b'wlan-pcie,bcm4387\x00'}
    bt = {'IORegistryEntryName': 'bluetooth-pcie', 'compatible': b'wlan-pcie,bcm4387\x00'}
    check('the machine naming a device wlan means Wi-Fi',
          detect._pci_role(wifi) == 'wifi')
    check('and naming one bluetooth means Bluetooth, whatever it is compatible with',
          detect._pci_role(bt) == 'bluetooth', detect._pci_role(bt))
    check('a device it does not name is not given a role',
          detect._pci_role({'IORegistryEntryName': 'pci-bridge0'}) is None)

    # and the row that comes of it
    import summary
    rows = summary.network_rows({
        'pci_ids': ['14e4:4433'],
        'machine_roles': {'14e4:4433': 'wifi'},
        'device_names': {'14e4:4433': 'wlan, bcm4387'},
    })
    said = next(r for r in rows if r['part'] == 'Wi-Fi')
    check('a device only the machine named still gets a row',
          said['what'] == 'wlan, bcm4387' and said['verdict'] == summary.UNKNOWN, said)
    check('and it is not claimed to be supported', not said['kexts'])

    # the same device, on a machine that has handed it to a driver
    driven = summary.network_rows({
        'system': 'Darwin', 'pci_ids': ['14e4:4433'],
        'machine_roles': {'14e4:4433': 'wifi'},
        'machine_drivers': {'14e4:4433': 'AppleBCMWLANCore'},
        'device_names': {'14e4:4433': 'wlan, bcm4387'},
    })
    wifi_row = next(r for r in driven if r['part'] == 'Wi-Fi')
    check('a device macOS is driving says which driver has it',
          wifi_row['verdict'] == summary.DRIVEN
          and 'AppleBCMWLANCore' in wifi_row['detail'], wifi_row)
    check('and it is still not a kext this repository ships',
          not wifi_row['kexts'])
    check('"driven by macOS" is never said about a machine that is not one',
          summary.DRIVEN not in [r['verdict'] for r in summary.rows(
              {'pci_ids': ['8086:1559'], 'system': 'Windows'})])

    # and on the machine this is running on, whatever that is
    hw = detect.probe()
    if hw.get('system') == 'Darwin':
        check('this Mac reports at least its own PCI devices',
              len(hw['pci_ids']) > 0, hw['pci_ids'])
        check('and says which system it was read on', hw['system'] == 'Darwin')


def genuine_macs():
    """Which macOS a real Mac runs, from the list Apple publishes.

    Every other verdict here comes from what a kext claims. A Mac's hardware is
    claimed by nothing, so the only honest answer about it is Apple's own - and
    it is keyed on the board name the machine reports of itself, which is the
    same string on both sides."""
    import detect
    import mactable
    import summary

    table = mactable.table()
    check('the table exists and names its source',
          table.get('source', '').startswith('https://gdmf.apple.com'), table.get('source'))
    check('with more than a handful of machines', len(table.get('mac', [])) > 50,
          len(table.get('mac', [])))
    check('and the lines are in order, oldest first',
          [int(v.split('.')[0]) for v in table['lines']]
          == sorted(int(v.split('.')[0]) for v in table['lines']), table['lines'])

    # an Apple silicon board and an Intel board, both from the same file
    silicon = [r for r in table['mac'] if r['board'].startswith('J')]
    intel = [r for r in table['mac'] if r['board'].startswith('Mac-')]
    check('both kinds of board are in it', silicon and intel,
          (len(silicon), len(intel)))
    check('a board with no ceiling is one the newest line still lists',
          all(r['lines'][-1] == table['lines'][-1]
              for r in table['mac'] if not r['ceiling']))
    check('and a board with a ceiling is not in the newest line',
          all(r['lines'][-1] != table['lines'][-1]
              for r in table['mac'] if r['ceiling']))

    check('an unknown board is not guessed at', mactable.window('nope') is None)
    check('and no board at all is not either', mactable.window('') is None)

    # what this table answers, said in its own terms: which lines Apple still
    # publishes for a board. Reading it as a support range is what told a 2019
    # machine it stopped at Big Sur.
    check('the lines a board is served come back newest first',
          mactable.serves(silicon[0]['board'])
          == list(reversed(silicon[0]['lines'])))
    check('and an unlisted board is served nothing', mactable.serves('nope') == [])

    # and how far a Mac goes comes from the other list entirely
    made = summary.genuine_mac({'system': 'Darwin',
                                'board_id': 'Mac-B4831CEBD52A0C4C'})
    check('a Mac that stopped says where it stopped',
          made['listed'] and made['to']['name'] == 'Ventura', made)
    check('and it has no floor, because nothing here knows one',
          'from' not in made, made)
    made = summary.genuine_mac({'system': 'Darwin',
                                'board_id': 'Mac-E1008331FDC96864'})
    if made['current']:
        check('a Mac Apple keeps current has no ceiling either',
              made['to'] is None, made)
    else:
        # macrecovery's list since OpenCore 1.0.8: this board, like every Intel
        # Mac, is pinned to 26.7 rather than `latest`, so it now has a last
        # release, and that is Tahoe
        check('an Intel Mac Apple stopped at Tahoe is told so',
              made['to'] and made['to']['name'] == 'Tahoe', made)
    check('and its served lines are a separate fact', made['serving'], made)
    # the Kexts pane: every vendored kext filed, each sentence with a source
    import inventory
    roles = ocgen.read_toml(Path('data/kextroles.toml'))
    lock = ocgen.read_toml(Path('vendor/kexts.lock'))['kext']
    check('every vendored kext has a group on the Kexts pane',
          set(roles['kext']) == set(lock), sorted(set(lock) ^ set(roles['kext'])))
    check('  and every sentence says where it is from, a README at a recorded commit',
          all(v.get('from') in ('@description', 'README.md') for v in roles['kext'].values() if v.get('said'))
          and all(lock[k]['upstream'] in roles['sources'] for k, v in roles['kext'].items()
                  if v.get('from') == 'README.md'))
    check('  and a kext with no upstream is not given words of its own',
          not any(v.get('said') for k, v in roles['kext'].items() if not lock[k].get('upstream')))
    listed = inventory.kexts()['kexts']
    check('  listed group by group, in the pane\'s order',
          [k['group'] for k in listed] == sorted((k['group'] for k in listed),
                                                 key=inventory.KEXT_GROUPS.index))

    # a written EFI, read back for the cards the EFI pane shows after a build
    with tempfile.TemporaryDirectory() as tmp:
        run([sys.executable, 'tools/build.py', '--platform', 'laptop', '--cpu', 'kaby-lake',
             '--out', str(Path(tmp) / 'EFI'), '--no-validate'])
        facts = inventory.efi(Path(tmp) / 'EFI')
        check('a built EFI is read back: its identity, its kexts, its audio layout',
              facts.get('smbios', '').startswith('Mac') and 'Lilu.kext' in facts['kexts']
              and facts['alcid'] and facts['community'] == [], facts)
        check('  and a folder with no config says so rather than inventing one',
              'complaint' in inventory.efi(Path(tmp) / 'nothing'))

    # the window draws the hardware table itself; the console still lines it up
    hw, _ = detect.read_report('tools/fixtures/thinkpad-e570.json')
    full = summary.render(hw)
    short = summary.render(hw, table_too=False)
    check('the hardware summary can leave out its table for a window that draws it',
          len(short) == len(full) - len(summary.rows(hw)) - sum(
              1 for l in full if l.startswith(' ' * 20)) or len(short) < len(full))
    setup_src = Path('tools/setup.py').read_text(encoding='utf-8')
    builder_src = Path('gui/Views/BuilderView.axaml.cs').read_text(encoding='utf-8')
    check('  and a protocol run sends the rows instead',
          "UI.emit(t='hardware'" in setup_src and 'session.Hardware +=' in builder_src)
    # bound, not read: read once, a colour is the theme's it was read in, and
    # the panes could not be read once the system changed from one to the other
    by_hand = [f.name for f in sorted(Path('gui/Views').glob('*.cs'))
               if re.search(r'TryFindResource\(\s*(?:key|"(?!Mono|Sans)|advice)|GetResourceObservable|IBrush\?? Brush\(',
                            f.read_text(encoding='utf-8'))]
    check('no view reads a theme colour once and keeps it', not by_hand, by_hand)
    check('they are bound to the theme, in one place',
          'new DynamicResourceExtension(key)' in Path('gui/Views/Paint.cs').read_text(encoding='utf-8'))

    shown = summary.audio_row({'hda_ids': ['8086:281e']})
    check('an Intel codec alone is the display outputs\' audio, not unsupported sound',
          'HDMI' in str(shown) and summary.UNSUPPORTED not in shown.values(), shown)
    shown = summary.audio_row({'hda_ids': ['8086:281e', '10ec:0897']})
    check('  and beside a Realtek one, the Realtek one is the machine\'s audio',
          'ALC897' in str(shown), shown)
    import inventory as _inv
    e570, _ = detect.read_report('tools/fixtures/thinkpad-e570.json')
    rows = {c['label']: c for c in _inv.recoveries(e570)['choices']}
    check('a macOS past the machine\'s range is said to be, with the part that sets it',
          rows['Tahoe']['fits'] is False and 'Broadcom Wi-Fi' in rows['Tahoe']['beyond']
          and rows['Ventura']['fits'] is True, {k: v['fits'] for k, v in rows.items()})
    pane = Path('gui/Views/RecoveryView.axaml.cs').read_text(encoding='utf-8')
    check('  the pane starts on the newest that fits, and leaves the rest pickable',
          'FindIndex(c => c.Fits != false)' in pane
          and 'Past ? 0.72' in Path('gui/Engine/Inventory.cs').read_text(encoding='utf-8'))
    m1 = summary.document({'system': 'Darwin', 'board_id': 'J314sAP', 'cpu': 'Apple M1 Pro',
                           'gpu_devices': [{'name': 'Apple M1 Pro'}]})
    check('a Mac read as itself gets no graphics warning: macOS already drives it',
          m1['graphics_advice'] is None, m1['graphics_advice'])
    view = Path('gui/Views/MachineView.axaml.cs').read_text(encoding='utf-8')
    check('the limits are drawn as strips, the part that sets an end marked',
          'Control RangeRow(' in view and '"sets the oldest"' in view
          and 'Control ChipRow(' in view)
    made = summary.genuine_mac({'system': 'Darwin', 'board_id': 'J314sAP'})
    check('an Apple silicon Mac, in no recovery list, has no ceiling rather than one named None',
          made['listed'] and made['to'] is None and not made['current'] and made['serving'], made)
    view = Path('gui/Views/MachineView.axaml.cs').read_text(encoding='utf-8')
    check('  and the Machine pane says it is not read, rather than "Up to" nothing',
          'var unread = !m.Mac.Current && last is null;' in view and '"Not read here"' in view)
    check('a machine with no board is not a Mac',
          summary.genuine_mac({}) is None)
    check('and neither is a PC that happens to name its baseboard',
          summary.genuine_mac({'system': 'Linux',
                               'board_id': 'Microsoft Corporation Virtual Machine'})
          is None)
    check('a board nothing lists says so rather than nothing',
          summary.genuine_mac({'system': 'Darwin', 'board_id': 'nope'}) == {
              'board': 'nope', 'to': None, 'current': False,
              'serving': [], 'listed': False})

    # this machine, if it happens to be a Mac. A PC has a baseboard name and
    # no board id, and asking Apple about one is the bug this used to have.
    here = detect.probe()
    board = here.get('board_id')
    check('only a Mac has a board id',
          board is None or here.get('system') == 'Darwin', (board, here.get('system')))
    if board:
        check('this Mac names its own board', board and ' ' not in board, board)
        check('and the table has something to say about it',
              isinstance(mactable.serves(board), (tuple, list, dict, str, type(None))), board)


def the_processor_bounds_it_too():
    """An AMD machine runs on kernel patches, and those patches have bounds.

    They were not counted, so a Ryzen desktop with no recognised network card
    said "not bounded here" while its own profile said 10.13 to 26. Above the
    patches the machine does not boot at all, which is a harder limit than any
    kext imposes."""
    import coverage
    import summary

    ryzen = {'cpu': 'AMD Ryzen 5 5600', 'generation': 'ryzen-threadripper',
             'cores': 6, 'laptop': False}
    window = summary.profile_window(ryzen)
    check('a Ryzen profile is bounded by its patches', window is not None)
    check('from High Sierra', window[0] == 17, window)
    check('to whatever the newest patch covers', window[1] and window[1] >= 24, window)

    named = summary.macos_range(ryzen)
    check('and the machine range now says so rather than nothing', named is not None)
    check('with the patches named as what set it',
          'kernel patches' in named[0][0], named)

    intel = {'cpu': 'i5', 'generation': 'comet-lake', 'laptop': False}
    check('an Intel profile carries no kernel patches, so it bounds nothing',
          summary.profile_window(intel) is None)

    check('a machine whose generation is unknown is not guessed at',
          summary.profile_window({'cpu': 'something'}) is None)

    # the envelope, not the intersection: grouping by capability read a renamed
    # successor patch as the capability having stopped, and bounded Ryzen at 11
    row = dict(path='', platform='desktop', vendor='amd', cpu='ryzen-threadripper',
               cores=6, chipset=None, oem=None, variant=None)
    check('the ceiling is the furthest any patch reaches',
          coverage.window_for(row)[1] >= 24, coverage.window_for(row))


def graphics_and_the_range():
    """What the graphics mean for the macOS range: not a bound, a warning.

    An unsupported card does not narrow which macOS runs - it decides whether
    the machine has a display at all. Folding it into the range would read as a
    version limit, which is a different and wrong thing to tell somebody."""
    import summary

    arc = {'id': '8086:56a0', 'name': 'Intel(R) Arc(TM) A770'}
    igpu = {'id': '8086:9bc4', 'name': 'Intel(R) UHD Graphics'}
    radeon = {'id': '1002:67df', 'name': 'Radeon RX 580'}

    nothing = summary.graphics_advice({'generation': 'comet-lake',
                                       'gpu_devices': [radeon]})
    check('a supported card is not warned about', nothing is None, nothing)
    check('and neither is a machine with no graphics at all',
          summary.graphics_advice({'gpu_devices': []}) is None)

    fallback = summary.graphics_advice({'generation': 'comet-lake',
                                        'gpu_devices': [arc, igpu]})
    check('an unsupported card with a working iGPU says to use the iGPU',
          fallback['tone'] in (summary.UNSUPPORTED, summary.UNKNOWN)
          and 'UHD Graphics' in fallback['text']
          and 'range above still holds' in fallback['text'], fallback)

    alone = summary.graphics_advice({'generation': 'comet-lake',
                                     'gpu_devices': [arc]})
    check('an unsupported card with no iGPU seen says none was seen, not none exists',
          'no integrated graphics was seen' in alone['text'].lower()
          and 'switched off in the firmware' in alone['text'], alone)
    check('  on a generation whose iGPU works, that turning it on is the way out',
          'Turned on, macOS could run on it' in alone['text'], alone)
    check('and that it has to be replaced', 'replaced' in alone['text'])
    b580 = {'id': '8086:e20b', 'name': 'Intel(R) Arc(TM) B580 Graphics'}
    z790 = summary.graphics_advice({'generation': 'raptor-lake', 'gpu_devices': [b580]})
    check('a card a community driver runs is Apple-less, not unsupported, and amber',
          'no driver of its own' in z790['text'] and z790['tone'] == summary.UNKNOWN
          and 'replaced' not in z790['text'], z790)
    check('  the driver the Graphics row names is named here too, with how far it was run',
          'intel-gpu-macos-driver, a community driver, runs' in z790['text']
          and 'tested on this card' in z790['text'], z790)
    check('  and a Raptor Lake iGPU switched off is told what turning it on is worth',
          'WhateverXe' in z790['text'] and 'switched off in the firmware' in z790['text'], z790)

    # the field report about this processor says its iGPU does not accelerate,
    # so the iGPU cannot be offered as the way out
    dead = summary.graphics_advice({'cpu': 'i5-10200H', 'generation': 'comet-lake',
                                    'gpu_devices': [arc, igpu]})
    check('an unsupported card and a dead iGPU says Apple has a driver for neither',
          'Apple has none for' in dead['text'] and 'replaced' in dead['text'], dead)

    unheard = summary.graphics_advice({
        'generation': 'comet-lake',
        'gpu_devices': [{'id': 'abcd:1234', 'name': 'Something Nobody Ships'}]})
    check('a card in no table is unknown and says that is not a verdict',
          unheard['tone'] == summary.UNKNOWN
          and 'not the same as unsupported' in unheard['text'], unheard)


def what_the_machine_calls_its_network():
    """A card no kext claims is still a card the machine can name.

    Windows classes every device it enumerates and Linux puts the class in the
    lspci line. Wi-Fi against Ethernet is not in the class, so the model name
    settles that - a card calling itself "Wireless LAN WiFi 6" is not a port."""
    import detect

    lines = '\n'.join([
        r'Net|PCI\VEN_10EC&DEV_B852&SUBSYS_1234|Realtek 8852BE Wireless LAN WiFi 6 PCI-E NIC',
        r'Bluetooth|USB\VID_0BDA&PID_B85B|Realtek Bluetooth 5.3 Adapter',
        r'Net|PCI\VEN_8086&DEV_15F3|Intel(R) Ethernet Controller I225-V',
        r'Net|ROOT\VMS_MP|Hyper-V Virtual Switch Extension Adapter',
    ])
    found = detect.named_roles(lines, detect.PCI_PATTERNS + detect.USB_PATTERNS)
    check('a Realtek card that says WiFi is Wi-Fi', found.get('10ec:b852') == 'wifi',
          found)
    check('its Bluetooth half is Bluetooth', found.get('0bda:b85b') == 'bluetooth')
    check('a card that says Ethernet is Ethernet', found.get('8086:15f3') == 'ethernet')
    check('and a virtual adapter with no hardware id is not a device',
          len(found) == 3, found)

    # and the row it produces
    import summary
    rows = summary.network_rows({
        'pci_ids': ['10ec:b852'],
        'machine_roles': {'10ec:b852': 'wifi'},
        'device_names': {'10ec:b852': 'Realtek 8852BE Wireless LAN WiFi 6 PCI-E NIC'},
    })
    wifi = next(r for r in rows if r['part'] == 'Wi-Fi')
    check('the card is named rather than called unrecognised',
          '8852BE' in wifi['what'], wifi['what'])
    check('and nothing is claimed to drive it',
          wifi['verdict'] == summary.UNKNOWN and not wifi['kexts'], wifi)


def the_device_catalogue():
    """Every device the tables know, in one list, once each.

    The risk is a catalogue that disagrees with the build: it must read the
    same tables rather than become a second copy of them, and it must not
    invent a device or lose one."""
    import deviceids
    import inventory

    named = deviceids.table()
    check('the name table says where its names came from',
          'pci-ids' in named.get('source', {}).get('pci', ''), named.get('source'))
    check('and it took the USB list from a source that states a licence',
          'hwdata' in named.get('source', {}).get('usb', ''), named.get('source'))
    check('an id nobody has written a name for keeps its id',
          isinstance(named.get('unnamed'), list))

    # a module soldered into a laptop is in no public list, but the kext that
    # claims it names it: BrcmPatchRAM carries a DisplayName per device
    import deviceids
    by_kext = [r for r in named.get('device', []) if r.get('bus') == 'kext']
    check('what the public lists miss is asked of the kext that claims it',
          len(by_kext) > 40, len(by_kext))
    check('and the kext source is named', 'Info.plist' in
          named.get('source', {}).get('kext', ''), named.get('source'))
    check('a real laptop module comes back with its own name',
          'Bluetooth' in (deviceids.describe('0a5c:6412')[1] or ''),
          deviceids.describe('0a5c:6412'))
    check('and fewer than fifty are left with no name at all',
          len(named.get('unnamed', [])) < 50, len(named.get('unnamed', [])))

    catalogue = inventory.devices()
    rows = catalogue['devices']
    check('there are devices in it', len(rows) > 400, len(rows))
    check('every one has a category the list declares',
          all(r['category'] in catalogue['categories'] for r in rows))
    check('and a name, never an empty cell',
          all(r['name'] for r in rows))
    # one vocabulary. The tables were written at different times and said
    # "works" and "supported" for the same thing.
    check('every verdict is one of the words the filter offers',
          {r['status'] for r in rows} <= set(catalogue['statuses']),
          sorted({r['status'] for r in rows}))
    check('and "works" is not one of them, because "supported" is',
          'works' not in catalogue['statuses'], catalogue['statuses'])

    # one row per device. Broadcom Bluetooth is three kexts in a relay and
    # every adapter used to appear three times.
    keyed = [(r['category'], r['id']) for r in rows if r['id'] and r['category'] != 'Graphics']
    check('a device claimed by several kexts is listed once',
          len(keyed) == len(set(keyed)),
          [k for k in keyed if keyed.count(k) > 1][:3])

    # graphics are keyed the other way: nine cards share 1002:67df and the
    # model is the thing somebody is looking for
    cards = [r for r in rows if r['category'] == 'Graphics' and r['id'] == '1002:67df']
    check('cards sharing an id are listed by model', len(cards) > 1,
          [c['name'] for c in cards])
    # the verdict is a field now, not the first word of the note, so that is
    # where the models differ from each other
    check('and each model keeps its own verdict',
          len({c['status'] for c in cards}) > 1, [(c['name'], c['status']) for c in cards])

    # what the tables hold has to survive the trip
    ids_in_table = {i.lower() for d in ocgen.read_toml(Path('data/hardware.toml'))['driver']
                    for i in d['ids'] if d['role'] in inventory.ROLE_CATEGORY}
    # the community registry's devices come from its own kexts' Info.plist,
    # not from a kext this EFI ships, and are listed as third-party
    import community
    ids_in_community = {i.lower() for p in community.shown() for i in p.get('ids', [])}
    ids_in_catalogue = {r['id'].lower() for r in rows
                        if r['id'] and r['category'] in inventory.ROLE_CATEGORY.values()
                        and r['status'] != 'third-party'}
    check('the third-party rows are the community registry\'s own ids',
          {r['id'].lower() for r in rows if r['status'] == 'third-party'
           and r['category'] in inventory.ROLE_CATEGORY.values()} <= ids_in_community)
    check('no device the kexts claim is missing from the catalogue',
          not (ids_in_table - ids_in_catalogue),
          sorted(ids_in_table - ids_in_catalogue)[:5])
    check('and none is invented',
          not (ids_in_catalogue - ids_in_table),
          sorted(ids_in_catalogue - ids_in_table)[:5])

    check('the vendor filter has something to filter by',
          len(catalogue['vendors']) > 5, catalogue['vendors'][:4])

    # the builder takes --inventory and hands it to this module. The two lists
    # of what that argument accepts were written twice and drifted: the window
    # asked for "devices" and the builder had never heard of it. There is one
    # list now, and this is what holds it to one.
    import inventory as _inv
    source = Path('tools/setup.py').read_text()
    check('the builder takes its choices from the one list',
          'choices=inventory.WHAT' in source)
    check('and every choice on it has a document',
          set(_inv.WHAT) == set(_inv.DOCUMENTS), sorted(_inv.WHAT))
    for what in _inv.WHAT:
        r = run([sys.executable, 'tools/setup.py', '--inventory', what])
        check(f'--inventory {what} answers with JSON', r.returncode == 0
              and r.stdout.lstrip().startswith('{'), r.stdout[:60])


def nvidia_by_family():
    """Which NVIDIA cards macOS drove, and until when.

    The guide states this per family and names no device ids; the PCI ID
    Project names the chip in every device name. Joining the two turns one
    sentence about the whole vendor into a verdict per card - a GTX 680 ran
    until Big Sur and an RTX 4090 never ran at all, and both used to read
    the same."""
    import gpu
    import ocgen as _ocgen

    families = _ocgen.read_toml(Path('data/gpu.toml')).get('nvidia', [])
    check('the families were parsed from the page', len(families) >= 8, len(families))
    named = {f['name'].split(' Series')[0].split('(')[0].strip() for f in families}
    check('and the ones people actually own are among them',
          {'Kepler', 'Maxwell', 'Pascal', 'Turing'} <= named, sorted(named))

    def verdict(device_id):
        return gpu.classify({'id': device_id, 'name': 'NVIDIA'})

    kepler, entry = verdict('10de:1180')          # GK104, GTX 680
    check('a Kepler card is supported', kepler == 'works', (kepler, entry))
    check('and says where it stops', entry['macos'][1] == '11', entry.get('macos'))

    pascal, entry = verdict('10de:1b06')          # GP102, GTX 1080 Ti
    check('a Pascal card stops at High Sierra',
          pascal == 'works' and entry['macos'][1] == '10.13.6', entry.get('macos'))

    ada, entry = verdict('10de:2684')             # AD102, RTX 4090
    check('a card whose family never had a driver says so',
          ada == 'unsupported' and 'no driver was ever written' in entry['note'],
          entry)

    # the rebranded-Fermi section speaks for three chips it names, and a real
    # Fermi is not one of them
    fermi_rebrand, entry = verdict('10de:0f00')   # GF108, GT 630
    check('a rebranded Fermi is claimed by the section that names its chip',
          fermi_rebrand == 'works' and 'GF108' in str(entry['family']), entry)
    real_fermi, entry = verdict('10de:0e22')      # GF104, GTX 460
    check('and a real Fermi is left to the whole-vendor rule rather than mislabelled',
          real_fermi == 'unsupported' and 'Fermi rebranded' not in str(entry), entry)

    # the page lists its cards under each family, so the catalogue reads card
    # by card the way the AMD one does rather than family by family
    listed = {c for f in families for c in f['cards']}
    check('the families name their cards', len(listed) > 100, len(listed))
    check('including the ones people ask about',
          {'GTX 1080 Ti', 'GTX 980', 'RTX 4090'} <= listed,
          sorted(c for c in listed if '1080' in c or '4090' in c))
    check('and the section that lists them without a header is not empty',
          any(f['cards'] for f in families if 'Fermi' in f['name']),
          [f['name'] for f in families if 'Fermi' in f['name']])
    check('no sub-heading was read as a card',
          not [c for c in listed if c.endswith(':')],
          [c for c in listed if c.endswith(':')][:3])
    # a list ends where the prose resumes and the page marks that nowhere, so
    # every entry has to look like a card or the footnote comes in with them
    import gputable
    check('and no prose was',
          all(gputable.CARD_SHAPE.match(c) for c in listed),
          [c for c in listed if not gputable.CARD_SHAPE.match(c)][:2])

    import inventory
    rows = inventory.devices()['devices']
    nvidia = [r for r in rows if r['vendor'] == 'NVIDIA Corporation']
    check('the catalogue lists NVIDIA card by card', len(nvidia) > 100, len(nvidia))
    check('each carrying its family', all(r['note'] for r in nvidia))
    check('and its range as values rather than prose',
          any(r['macos'] and r['macos']['to'] == '11' for r in nvidia),
          [r['macos'] for r in nvidia[:2]])
    check('with the patched range beside it where there is one',
          any((r['macos'] or {}).get('oclp') for r in nvidia))
    check('and that range has both ends',
          all(r['macos'].get('oclp_to') for r in nvidia
              if (r['macos'] or {}).get('oclp')))

    # AMD cards and Intel iGPUs are patched too, and the catalogue used to say
    # so only for NVIDIA
    polaris = next(r for r in rows if r['name'] == 'RX 580')
    check('an AMD card OCLP patches says so as well',
          (polaris['macos'] or {}).get('oclp') == '13.0', polaris['macos'])

    check('an id the name list does not carry gets no family',
          gpu.nvidia_family({'id': '10de:ffff'}) is None)
    check('and a card that is not NVIDIA is not looked up at all',
          gpu.nvidia_family({'id': '1002:67df'}) is None)

    # and it reaches the range the machine screen shows
    import summary
    machine = {'cpu': 'i5', 'generation': 'comet-lake', 'laptop': False,
               'gpu_devices': [{'id': '10de:1180', 'name': 'GeForce GTX 680'}]}
    window = summary.macos_range(machine)
    check('a supported NVIDIA card bounds the machine range', window is not None)
    check('at the release its family stops on',
          window[1] and window[1][2] == 20, window)


def what_the_two_programs_are_called():
    """A folder of two programs has to say which one to open.

    They were HackintoshEFIBuilder and HackintoshEFIBuilderShell, and the one
    with the product name was the part nobody runs. The window carries the
    name now; the engine is named for what it does."""
    spec = Path('tools/pyinstaller.spec').read_text()
    check('the engine is named for its job',
          "name='EFIBuilderEngine'" in spec)
    csproj = Path('gui/Shell.csproj').read_text()
    check('and the window carries the product name',
          '<AssemblyName>HackintoshEFIBuilder</AssemblyName>' in csproj)
    check('the window looks for the engine under the name it is built with',
          'EFIBuilderEngine' in Path('gui/Engine/Builder.cs').read_text())

    # the avares authority is the assembly name; spelling it wrong loses the
    # fonts silently, which is how this went wrong the first time
    layout = Path('gui/App.axaml').read_text()
    check('and the embedded fonts are addressed by that same name',
          'avares://HackintoshEFIBuilder/Assets/Fonts' in layout
          and 'HackintoshEFIBuilderShell' not in layout)


def the_vendored_opencore():
    """One OpenCore release, whole, and runnable.

    Everything a build rests on comes out of one release, so half an update is
    worse than none. And a program has to be executable: git records the bit,
    the release zip does not set it on the Linux builds, and a build that
    shells out to an unrunnable ocvalidate stops with nothing to read."""
    import subprocess as _sub

    versions = sorted(p.name for p in Path('vendor/opencore').iterdir() if p.is_dir())
    check('exactly one version is vendored', len(versions) == 1, versions)
    here = Path('vendor/opencore') / versions[0]
    check('with the sample every config is layered onto',
          (here / 'Sample.plist').exists())

    listed = _sub.run(['git', 'ls-files', '-s', str(here)],
                      capture_output=True, text=True).stdout.splitlines()
    programs = [l for l in listed
                if any(f'/{t}' in l for t in ('ocvalidate', 'macserial'))
                and not l.endswith(('.md', '.exe'))]
    check('both tools are vendored for every system', len(programs) >= 4,
          len(programs))
    unrunnable = [l.split('\t')[-1] for l in programs if not l.startswith('100755')]
    check('and every one of them is recorded executable', not unrunnable, unrunnable)

    # the version the About page shows is this directory's name, so a stale
    # number cannot survive an update
    import inventory
    check('the version reported is the one vendored',
          inventory.about()['opencore'] == versions[0])

    # the drivers OpenCore does not build ship here too, and are recorded
    lock = Path('vendor/ocbinarydata.lock')
    check('the drivers from elsewhere are pinned', lock.exists())
    if lock.exists():
        recorded = ocgen.read_toml(lock)
        check('by hash', all(len(d['sha256']) == 64 for d in recorded['driver']))
        check('and their licence position is written down, not assumed',
              recorded.get('licence') == 'none stated', recorded.get('licence'))
        on_disk = {f"OC/Drivers/{p.name}" for p in
                   Path('EFI/OC/Drivers').glob('Hfs*.efi')}
        check('every one that ships is in the lock',
              on_disk == {d['file'] for d in recorded['driver']}, sorted(on_disk))

    # the write-up of how to do this next time names the tools that do it. A
    # document that names a tool which does not exist is worse than none.
    doc = Path('docs/RELEASING.md')
    check('there is a write-up of how to move to the next one', doc.exists())
    if doc.exists():
        text = doc.read_text()
        for tool in ('tools/opencore.py', 'tools/verify.py', 'tools/matrix.py',
                     'tools/fetch_oc.py', 'tools/selftest.py'):
            check(f'{tool} is named in it and exists',
                  tool in text and Path(tool).exists())
        check('and it says the release is tagged, not pushed by hand',
              'git tag' in text and 'release.yml' in text)
        # the number means the OpenCore it builds, not a count of features
        # here, and the document has to say so: it is the one thing about a
        # release nobody can see from the outside
        check('and what the version number means',
              'follows OpenCore' in text and 'not a count of features' in text)
        check('and how to publish when OpenCore has not moved',
              'Republish' in text or 'republish' in text)


def what_the_readme_shows():
    """The front page and the guide, and the counts they both make.

    The process moved to the site; the README is the landing page that points
    at it. Both still draw the window and both still count things that move,
    and both rot the same two ways: the picture is renamed and the page draws a
    hole, or the number beside it drifts from what the program now holds.
    Neither is visible to anyone who wrote the page and never reloads it.

    The counts are checked across README and every guide page at once, so a
    number can live in either place - but a number that is there has to be
    right."""
    import inventory

    readme = Path('README.md').read_text(encoding='utf-8')
    guide = Path('guide')
    pages = {p: p.read_text(encoding='utf-8') for p in sorted(guide.glob('*.md'))}
    check('the guide has pages', pages, len(pages))
    written = readme + '\n'.join(pages.values())

    shots = sorted(p.name for p in Path('Resources/App').glob('*.png'))
    check('there are screenshots of the window', shots, shots)
    for shot in shots:
        check(f'{shot} is shown somewhere', f'Resources/App/{shot}' in written)
    drawn = set(re.findall(r'Resources/App/([\w.-]+\.png)', written))
    check('and every image drawn exists', not (drawn - set(shots)),
          sorted(drawn - set(shots)))

    # of this program, or of one three months older: they went stale by hand,
    # so the window takes them and a record says what they are of
    import shots
    wrong, moved = shots.check()
    check('the pictures are the ones that were taken, of this OpenCore', not wrong, wrong)
    if moved:
        print(f'  --    {moved}: python3 tools/shots.py takes them again')
    for folder in (Path('Resources/App'),):
        bare = [n for n in shots.names() if not (folder / n).exists()]
        check('each pane has a picture for a light reader and a dark one', not bare, bare)
    check('and the guide shows each in both', all(
        t.count('.png#only-dark') == t.count('.png#only-light')
        for p, t in pages.items() if 'Resources/App/' in t))

    # the front page: one template, and the same words to put in it twice
    def shape(text):
        head = text.split('---\n')[1]
        return [re.sub(r':.*', '', line) for line in head.splitlines()]
    en, tr = (pages[guide / f] for f in ('index.md', 'index.tr.md'))
    check('both front pages fill the same template the same way',
          shape(en) == shape(tr) and 'template: home.html' in en)
    template = Path('overrides/home.html').read_text(encoding='utf-8')
    check('its counts are read, not typed', all(
        f'f.{n}' in template for n in ('devices', 'kexts', 'configs', 'community', 'opencore'))
          and not re.search(r'stat_\w+: "\d', en + tr))
    packaged = set(re.findall(r'file: (\S+)', en))
    check('it offers the packages the release makes', packaged == set(re.findall(r'file: (\S+)', tr))
          and all(p in Path('gui/Engine/Updater.cs').read_text(encoding='utf-8')
                  or p.split('.')[0] in written for p in packaged), packaged)
    turkish = Path('README.tr.md').read_text(encoding='utf-8')
    check('the README is in both languages, each pointing at the other',
          'README.tr.md' in readme and '(README.md)' in turkish)
    check('with the same pictures and the same downloads',
          sorted(re.findall(r'Resources/App/[\w-]+\.png', readme)) ==
          sorted(re.findall(r'Resources/App/[\w-]+\.png', turkish))
          and sorted(re.findall(r'latest/download/[\w.-]+', readme)) ==
          sorted(re.findall(r'latest/download/[\w.-]+', turkish)))

    # the numbers beside those pictures are the program's own
    devices = inventory.devices()
    kexts = inventory.kexts()['kexts']
    # each id once: two kexts that claim one device are one device
    import ocgen as _toml
    claimed = len({i for d in _toml.read_toml(Path('data/hardware.toml'))['driver'] for i in d['ids']})
    # the In this EFI tab: somebody else's drivers are a tab of their own
    shipped = [d for d in devices['devices'] if d['status'] != 'third-party']
    for count, what in ((len(shipped), 'devices'),
                        (len(devices['categories']), 'categories'),
                        (len(kexts), 'kexts'),
                        (claimed, 'device ids')):
        check(f'the pages count {count} {what}, and so does the program',
              re.search(rf'\b{count}\b[^.]*{what}', written, re.S), count)
    # and the config count, read from the catalogue the build works off
    listed = Path('profiles/catalogue.toml')
    if listed.exists():
        configs = len(ocgen.read_toml(listed)['config'])
        check(f'and {configs} configs, which is what the catalogue holds',
              str(configs) in written, configs)

    # a folder of two programs: the page has to name the one to open
    check('it names the window', 'HackintoshEFIBuilder' in readme)
    check('and the engine, by the name it ships under',
          'EFIBuilderEngine' in written)

    # the README is a landing page now: its job is to hand the reader to the
    # guide, and a landing page that has quietly grown the whole process back
    # is the failure this notices
    check('the README points at the guide',
          'yusufklncc.github.io/Hackintosh-for-All-Computers' in readme)
    check('and at the Turkish side of it',
          'Hackintosh-for-All-Computers/tr/' in readme)
    check('and stays a landing page rather than a second copy of the guide',
          len(readme.splitlines()) < 250, len(readme.splitlines()))

    # the refusal every first-time user hits, said on both sides
    for page, words in (('blocked.md', ('Smart App Control', 'Open Anyway')),
                        ('blocked.tr.md', ('Smart App Control', 'Yine de Aç'))):
        text = (guide / page).read_text(encoding='utf-8')
        for word in words:
            check(f'{page} says "{word}"', word in text)
    check('and the README warns that the first run is refused',
          'Smart App Control' in readme and 'Privacy & Security' in readme)


def what_the_guide_holds():
    """Both languages, the same pages, and a build that proves it.

    A page written in one language and forgotten in the other is invisible from
    the side that has it. So is a link to a heading that was renamed: mkdocs
    resolves the page and never the fragment. tools/guidecheck.py answers both,
    and is run here against the sources so a clone with no mkdocs installed
    still gets the half of it that does not need a build."""
    import guidecheck

    guide = Path('guide')
    check('the guide is where mkdocs.yml says it is', guide.is_dir())
    config = Path('mkdocs.yml').read_text(encoding='utf-8')
    check('and mkdocs is pointed at it', 'docs_dir: guide' in config)

    # docs/ is maintainer notes and must not be swept into the published site
    check('the maintainer notes stay out of the site',
          Path('docs/RELEASING.md').exists() and 'docs_dir: docs' not in config)

    uneven = guidecheck.parity(guide)
    check('every page exists in English and in Turkish', not uneven, uneven)

    english = sorted(p.stem for p in guide.glob('*.md')
                     if not p.stem.endswith('.tr'))
    check('and there is a page for each step of the process', english, english)
    for page in english:
        check(f'{page} is in the navigation', f'{page}.md' in config, page)

    # the site's icon is the program's icon, not a second copy that drifts
    for name in ('icon-64.png', 'icon-256.png'):
        here = guide / 'assets' / name
        there = Path('gui/Assets/Icon/png') / name
        check(f'the site\'s {name} is the one the program ships',
              here.exists() and there.exists()
              and here.read_bytes() == there.read_bytes(), name)

    # the site's colours are the window's colours, read across from the theme
    # dictionaries in App.axaml. Two palettes for one product drift the moment
    # either is touched, and nothing about a colour says so out loud.
    css = (guide / 'assets' / 'extra.css').read_text(encoding='utf-8').lower()
    check('the palette is custom rather than a stock Material one',
          'primary: custom' in config and 'extra_css' in config)

    # scoped to the Dark dictionary: App.axaml holds both, Light comes first,
    # and matching the file as a whole reads the wrong one - which is exactly
    # what the first version of this check did, and it compared the site's dark
    # ground against #EEF1F5
    axaml = Path('gui/App.axaml').read_text(encoding='utf-8')
    dark = axaml[axaml.index('x:Key="Dark"'):]
    dark = dark[:dark.index('</ResourceDictionary>')]
    for token, what in (('Ground', 'the dark ground'),
                        ('Surface', 'the raised surface'),
                        ('Accent', 'the dark accent')):
        colour = re.search(rf'x:Key="{token}" Color="(#[0-9A-Fa-f]{{6}})"', dark)
        check(f'{what} is the one the window uses',
              colour and colour.group(1).lower() in css,
              colour.group(1) if colour else f'no {token} in the Dark theme')

    # the toggle, and the third state people forget: follow the machine
    check('the site offers light and dark',
          'scheme: default' in config and 'scheme: slate' in config)
    check('and starts by following the machine',
          'media: "(prefers-color-scheme)"' in config)

    # the default slugify drops Turkish letters, and every link written to
    # such a heading misses without a word from the build
    check('headings keep their non-ASCII letters',
          'pymdownx.slugs.slugify' in config)

    # both languages are searchable, in their own language
    check('search is set up for both languages',
          re.search(r'search:\s*\n\s*lang:\s*\n\s*- en\s*\n\s*- tr', config))

    look = (guide / 'assets' / 'home.css').read_text(encoding='utf-8')
    check('and a search shows the pages of the language it is made in',
          'html[lang="en"] .md-search-result__item:has(> a[href*="/tr/"])' in look
          and 'html[lang="tr"] .md-search-result__item:not(:has(> a[href*="/tr/"]))' in look)

    # pinned, because a theme that moves under the site silently is the same
    # failure as a table that moves under a config
    reqs = Path('guide/requirements.txt').read_text(encoding='utf-8')
    check('the build is pinned', re.search(r'mkdocs-material==[\d.]+', reqs))
    check('and so is the plugin that makes it two languages',
          re.search(r'mkdocs-static-i18n==[\d.]+', reqs))

    flow = Path('.github/workflows/guide.yml').read_text(encoding='utf-8')
    check('a workflow builds it', 'mkdocs build --strict' in flow)
    check('and runs the link check on what it built',
          'tools/guidecheck.py' in flow)
    check('and publishes it to Pages', 'deploy-pages' in flow)

    # a built site is not always here; when it is, every link has to land
    built = Path('_site')
    if built.is_dir():
        broken = guidecheck.check(built)
        check('every internal link in the built site lands', not broken,
              broken[:5])
    else:
        print('  --    _site is not built here, so only the sources were '
              'checked; the workflow builds it and runs the rest')


def the_recovery_it_can_fetch():
    """The one thing here that opens a connection, and what it offers.

    A whole installer does not fit on FAT32, so the answer to that is Apple's
    recovery - about 700 MB that boots and downloads the rest. OpenCore ships
    the tool that asks for it, so nothing here reimplements the protocol; what
    this checks is that the tool is vendored, that the list of what can be
    fetched is read out of the tool's own data, and that the page which says
    the program never reaches the network now says where it does."""
    import json as _json
    import inventory as _inv
    import recovery

    tool = recovery.vendored()
    check('macrecovery is vendored', tool is not None)
    if tool is None:
        return
    check('beside the OpenCore it came from',
          tool.parents[2].parent.name == 'opencore', str(tool))
    check('with the board list it reads', (tool.parent / 'boards.json').exists())

    # and the bump is what puts it there. Vendoring it by hand once would work
    # and then be forgotten at 1.0.8.
    bump = Path('tools/opencore.py').read_text()
    check('the OpenCore bump is what vendors it',
          "'macrecovery'" in bump and 'boards.json' in bump)

    boards = _json.loads((tool.parent / 'boards.json').read_text(encoding='utf-8'))
    offered = recovery.choices()
    check('there is something to fetch', len(offered) >= 5, len(offered))
    numbered = [c for c in offered if c['version'][0].isdigit()]
    check('newest first',
          numbered == sorted(numbered, reverse=True,
                             key=lambda c: [int(n) for n in c['version'].split('.')]))
    check('one entry per macOS',
          len({c['version'] for c in offered}) == len(offered))
    for choice in offered:
        # derived, not chosen: the board has to be one the list actually maps
        # to that version, or the request asks Apple for something else
        check(f"{choice['version']} names a board that yields it",
              boards.get(choice['board']) == choice['version'], choice)
        check(f"{choice['version']} is offered under a name",
              choice['label'], choice)
    for choice in numbered:
        check(f"{choice['version']} is named as people know it",
              choice['name'] and choice['name'] in choice['label'], choice)


    # the boards Apple keeps current are how somebody asks for the macOS that
    # is newest today. Dropping them meant the newest release could not be
    # fetched at all, which is what it looked like from the window.
    current = [c for c in offered if not c['version'][0].isdigit()]
    if any(v == 'latest' for v in boards.values()):
        check('the macOS Apple is serving now can be asked for', len(current) == 1,
              [c['version'] for c in current])
    else:
        # OpenCore 1.0.8's list stopped saying `latest` for any board: macOS 27
        # left Intel behind, so every Intel Mac now has a last release, and
        # Tahoe is recorded by its number. Nothing is "whatever is newest".
        def _v(c):
            return tuple(int(x) for x in c['version'].split('.'))
        check('with no board on "latest", the newest is offered first by its number',
              not current and offered[0] is max(offered, key=_v),
              [c['version'] for c in offered[:2]])
        check('  and "latest" asks for nothing rather than for a guess',
              recovery.find('latest') is None)
    if current:
        check('and it comes first', offered[0] is current[0])
        # This used to assert the label carried no number, "since nothing
        # here knows" it. Something here does: data/mac.toml records every
        # macOS line Apple serves, refreshed from Apple's own metadata, so the
        # row opens named. What must stay true is the harder half - the number
        # in the label is a record, and the request is still for whatever is
        # newest, so nothing promises that number is what will arrive.
        recorded = recovery.recorded()
        if recorded:
            check('named from what the repository records Apple serving',
                  recorded['name'] in current[0]['label'], current[0]['label'])
        else:
            check('named for what it is, when nothing here knows the number',
                  not any(ch.isdigit() for ch in current[0]['label']),
                  current[0]['label'])
        check('but the request stays "whatever is newest"',
              current[0]['version'] == 'latest', current[0]['version'])
        check('and it says so rather than promising the number',
              'whatever' in current[0]['note'].lower(), current[0]['note'])
    # the number is the board's ceiling, not the image: asked for the 12.7.6
    # board Apple served a 12.6 BaseSystem. Printing the number as the name
    # would be a promise nothing here can keep, so the row is named and the
    # number is explained beside it.
    for choice in numbered:
        check(f"{choice['version']} is offered by name, not by number",
              choice['label'] == choice['name'], choice['label'])
        check(f"{choice['version']} says what the number is",
              choice['version'] in choice['note'], choice['note'])
    if current:
        check('and the newest can be asked for by that word',
              recovery.find('latest') == current[0])
    check('every row can be asked for by its own version',
          all(recovery.find(c['version']) == c for c in offered))
    check('and it lands where OpenCore looks',
          recovery.FOLDER == 'com.apple.recovery.boot')

    # sizes: a chunklist is kilobytes and an image is hundreds of megabytes,
    # and one unit for both printed the chunklist as 0.0 MB
    check('a small file reads in KB', recovery._size(2650).endswith('KB'))
    check('and a large one in MB', recovery._size(650_000_000).endswith('MB'))

    # a half-written image cannot be resumed, and leaving one there stops the
    # next attempt before it starts
    with tempfile.TemporaryDirectory() as where:
        folder = Path(where) / recovery.FOLDER
        folder.mkdir()
        (folder / 'theirs.txt').write_text('not ours')
        (folder / 'BaseSystem.dmg').write_bytes(b'half')
        left = recovery._sweep(folder, {'theirs.txt'})
        check('a failed run takes back what it wrote',
              [n for n, _ in left] == ['theirs.txt'], left)

    # the builder offers it, and hands the whole job to the tool
    source = Path('tools/setup.py').read_text()
    check('the builder has a --recovery', "'--recovery'" in source)
    check('and does not do the download itself',
          'recovery.main(' in source)

    # the window: a pane that lists, and a pass that does not press the button
    pane = Path('gui/Views/RecoveryView.axaml.cs')
    check('the window has a pane for it', pane.exists())
    if pane.exists():
        drawn = pane.read_text()
        check('which reads the list from the engine',
              'Inventory.Recoveries' in drawn)
        check('and streams the download rather than waiting on it',
              'Builder.Stream' in drawn)
    model = Path('gui/Engine/Inventory.cs').read_text()
    check('the window shows the name the engine chose, not one of its own',
          '"label"' in model and 'Label is { Length: > 0 }' in model)
    # every pane that reads on first sight waits on the same read. A bool
    # guard let the second caller through while the first was still awaiting -
    # the nav starts a Swap of its own, so two always arrive together - and the
    # second drew an empty pane. The screenshot pass caught it; nobody else
    # would have.
    for view in sorted(Path('gui/Views').glob('*View.axaml.cs')):
        drawn = view.read_text()
        # the ones the nav calls. MachineView loads itself once, from its own
        # constructor, and nothing else can ask it twice.
        if 'public Task Load()' not in drawn:
            continue
        check(f'{view.name} waits on one read, not a flag',
              'bool _loaded' not in drawn and 'bool _read' not in drawn
              and '??= Fill()' in drawn, view.name)

    pass_ = Path('gui/App.axaml.cs').read_text()
    check('the unattended pass lists and stops',
          'ListRecoveries' in pass_ and 'TakeRecovery' not in pass_)

    # and the page that used to say "never"
    facts = _inv.about()
    check('the About page names where the network is reached', facts.get('network'))
    check('and still says a build needs none', facts['offline'] is True)
    drawn = Path('gui/Views/AboutView.axaml.cs').read_text()
    check('the window reads that sentence rather than keeping its own',
          'about.Network' in drawn)


def the_stick_it_writes_to():
    """The only part of this that can destroy something.

    Everything else writes into a folder. This erases a whole disk, so what is
    checked here is the refusing: that the list is removable disks only, that
    the disk this computer booted from is not in it, and that a device the list
    did not offer cannot be erased by naming it."""
    import stick

    document = stick.document()
    check('the stick list says which system it read', document['platform'])
    check('and names what it booted from, or says it could not',
          'booted' in document)
    check('and whether it can erase here at all', 'erasable' in document)
    # an empty list used to mean two things: no stick, or a command that failed.
    # On Windows it meant the second - a PowerShell flag from a version Windows
    # does not ship - and the pane said nothing at all.
    check('it says whether it could ask, not only what it found',
          document['asked'] is True and document['trouble'] == '',
          (document['asked'], document['trouble']))
    pane = Path('gui/Views/StickView.axaml.cs').read_text()
    check('and the window tells the two apart',
          'That is not' in pane and 'list.Asked' in pane)

    # the Windows listing has to work on the PowerShell Windows ships
    source = Path('tools/stick.py').read_text()
    check('nothing asks PowerShell 7 for something 5.1 cannot do',
          'ConvertTo-Json -InputObject' in source
          and '-AsArray")' not in source)
    check('and one disk is read as a list of one',
          'isinstance(listed, dict)' in source)
    # and lsblk has to work on an older util-linux than this one
    check('the Linux listing falls back when a column is too new',
          'LSBLK_PLAIN' in source and 'LSBLK_FULL' in source)
    check('the recovery folder is the one OpenCore looks for',
          document['recovery'] == 'com.apple.recovery.boot')

    booted = document['booted']
    check('the disk this computer booted from is not offered',
          not booted or all(s['device'] != booted for s in document['sticks']),
          booted)
    for found in document['sticks']:
        check(f"{found['device']} is offered as removable", found['removable'],
              found)
        check(f"{found['device']} says whether it can be written to as it is",
              'ready' in found and found['why'], found)

    # the question a stick raises is whether it has to be formatted, and that
    # is answered from what is on it rather than from it being a USB stick
    for case, ready, says in (
        ({'scheme': 'GUID_partition_scheme',
          'volumes': [{'fs': 'msdos', 'called': 'MS-DOS FAT32',
                       'free': 4 << 30, 'mount': '/Volumes/USB'}]}, True, 'GPT'),
        ({'scheme': 'FDisk_partition_scheme',
          'volumes': [{'fs': 'msdos', 'called': 'MS-DOS FAT32',
                       'free': 4 << 30, 'mount': '/Volumes/USB'}]}, True, 'GPT'),
        ({'scheme': 'GUID_partition_scheme',
          'volumes': [{'fs': 'apfs', 'called': 'APFS', 'free': 4 << 30,
                       'mount': '/Volumes/Mac'}]}, False, 'APFS'),
        ({'scheme': 'GUID_partition_scheme',
          'volumes': [{'fs': 'exfat', 'called': 'ExFAT', 'free': 4 << 30,
                       'mount': '/Volumes/X'}]}, False, 'ExFAT'),
        ({'scheme': 'GUID_partition_scheme',
          'volumes': [{'fs': 'msdos', 'called': 'MS-DOS FAT32',
                       'free': 4 << 30, 'mount': ''}]}, False, 'not mounted'),
        ({'scheme': '', 'volumes': []}, False, 'FAT32'),
        # a stick Rufus has been near: a 1 MB FAT12 helper beside an exFAT
        # partition. Calling that ready sent an installer at 26 KB of room.
        ({'scheme': 'GUID_partition_scheme',
          'volumes': [{'fs': 'exfat', 'called': 'ExFAT', 'free': 58 << 30,
                       'mount': '/Volumes/ssad'},
                      {'fs': 'msdos', 'called': 'MS-DOS FAT12', 'free': 26624,
                       'mount': '/Volumes/RUFUS_BOOT'}]}, False, 'FAT12'),
        # and FAT32 with no room on it
        ({'scheme': 'GUID_partition_scheme',
          'volumes': [{'fs': 'msdos', 'called': 'MS-DOS FAT32', 'name': 'FULL',
                       'free': 40 << 20, 'mount': '/Volumes/FULL'}]},
         False, '700 MB'),
    ):
        verdict, where, why = stick.verdict(case)
        check(f'{case["scheme"] or "no scheme"} + '
              f'{", ".join(v["called"] for v in case["volumes"]) or "nothing"}'
              f' -> {"ready" if ready else "format it"}',
              verdict is ready, why)
        check('  and it says why in those words', says in why, why)
        check('  ready means it names where to write',
              bool(where) is ready, where)
    check('a pane that asks for a word says which word',
          'Type {stick.Device} below' in
          Path('gui/Views/StickView.axaml.cs').read_text())

    # naming a disk nobody was offered does not erase it. This is the check
    # that matters: the list is the gate, not the question in front of it.
    for made_up in ('disk999', '/dev/disk999', 'sda', '0'):
        if any(s['device'] == made_up.removeprefix('/dev/')
               for s in document['sticks']):
            continue
        mount, complaint = stick.prepare(made_up, 'a key')
        check(f'{made_up} is refused, not erased', mount is None and complaint,
              complaint)

    with tempfile.TemporaryDirectory() as where:
        root = Path(where)
        # an EFI folder is one with a loader in it, not one with the right name
        (root / 'notanefi').mkdir()
        written, complaint = stick.place(root / 'stick', efi=root / 'notanefi')
        check('a volume that is not there is refused', complaint)
        (root / 'stick').mkdir()
        written, complaint = stick.place(root / 'stick', efi=root / 'notanefi')
        check('a folder with no BOOTx64.efi is not an EFI folder', complaint)
        check('and nothing was copied when it complained', not written)

        loader = root / 'EFI' / 'BOOT'
        loader.mkdir(parents=True)
        (loader / 'BOOTx64.efi').write_bytes(b'not really')
        image = root / 'com.apple.recovery.boot'
        image.mkdir()
        (image / 'BaseSystem.dmg').write_bytes(b'not really either')
        written, complaint = stick.place(root / 'stick', efi=root / 'EFI',
                                       recovery=root)
        check('both folders land at the root', not complaint
              and [n for n, _ in written] == ['EFI', 'com.apple.recovery.boot'],
              complaint or written)
        check('the recovery is beside the EFI, not inside it',
              (root / 'stick' / 'com.apple.recovery.boot').is_dir()
              and not (root / 'stick' / 'EFI' / 'com.apple.recovery.boot').exists())
        check('and it says whether what is there would boot',
              stick.bootable(root / 'stick'))
        check('a folder with no loader would not',
              not stick.bootable(root / 'notanefi'))

        # a recovery folder with nothing in it is not a recovery
        (root / 'empty').mkdir()
        _, complaint = stick.place(root / 'stick', recovery=root / 'empty')
        check('an installer that is not there is refused', complaint)

    # the weekly check: it asks Apple the same way the tab does and keeps
    # nothing, because Apple's software is Apple's to distribute
    watcher = Path('tools/recoverycheck.py')
    check('there is a check that Apple still answers', watcher.exists())
    if watcher.exists():
        said = watcher.read_text()
        check('it goes through the same tool the tab does',
              'recovery.fetch(' in said)
        check('and into a directory that does not outlive it',
              'TemporaryDirectory' in said)
        check('and says plainly that it keeps nothing',
              'Nothing is published, kept, or copied anywhere' in said)
        check('and a listing-only mode that asks Apple for nothing',
              "'--catalogue'" in said)
    weekly = Path('.github/workflows/refresh.yml').read_text()
    check('it runs weekly beside the tables',
          'recoverycheck.py' in weekly and 'schedule:' in weekly)

    # the builder offers all three, and does none of it itself
    source = Path('tools/setup.py').read_text()
    for flag in ('--usb-list', '--usb-place', '--usb-prepare'):
        check(f'the builder offers {flag}', f"'{flag}'" in source)
    check('and hands the work to the one tool that does it',
          'stick.main(' in source and 'stick.document()' in source)

    # the window
    pane = Path('gui/Views/StickView.axaml.cs')
    check('the window has a pane for it', pane.exists())
    if pane.exists():
        drawn = pane.read_text()
        check('which reads the list from the engine', 'Inventory.Sticks' in drawn)
        check('and asks for the disk by name before erasing',
              'typed == want' in drawn and 'Device ?? ""' in drawn)
    pass_ = Path('gui/App.axaml.cs').read_text()
    check('the unattended pass lists and erases nothing',
          'ListSticks' in pass_ and 'usb-prepare' not in pass_)


def what_it_may_destroy():
    """Every place that deletes, overwrites or erases, run against what it must not.

    All of it with stand-ins: subprocess is replaced before anything is asked,
    and the folders are temporary. What these check was all true of v1.0.8, and
    the checks there looked for words in the source."""
    import types
    import plistlib as pl
    import build
    import installer
    import stick
    import swapin

    def efi(root, who, name='EFI'):
        for n in ('BOOT/BOOTx64.efi', 'OC/config.plist'):
            f = Path(root) / name / n
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(who)
        return Path(root) / name

    def tree(p):
        return {str(f.relative_to(p)): f.read_text() for f in sorted(Path(p).rglob('*')) if f.is_file()}

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        src = efi(tmp / 'src', 'new')
        # --- the stick
        vol = tmp / 'windows'
        (vol / 'EFI/Microsoft/Boot').mkdir(parents=True)
        (vol / 'EFI/Microsoft/Boot/bootmgfw.efi').write_text('windows')
        before = tree(vol)
        written, why = stick.place(vol, efi=src)
        check('a volume with another system\'s boot files is refused, and left whole',
              not written and 'Microsoft' in why and tree(vol) == before, why)
        vol = tmp / 'self'
        own = efi(vol, 'mine')
        before = tree(vol)
        for named in (own, vol):
            written, why = stick.place(vol, efi=named)
            check('the EFI already on the stick, chosen as the source, is still there after',
                  not written and why and tree(vol) == before, why)
        vol = tmp / 'full'
        efi(vol, 'old')
        before, real = tree(vol), swapin.shutil.copytree

        def half(a, b, *_a, **_k):
            (Path(b) / 'BOOT').mkdir(parents=True)
            (Path(b) / 'BOOT/BOOTx64.efi').write_text('new')
            raise OSError(28, 'No space left on device')
        swapin.shutil.copytree = half
        try:
            written, why = stick.place(vol, efi=src)
        finally:
            swapin.shutil.copytree = real
        check('a copy that stops half way leaves the EFI that was there, and says so',
              not written and 'as it was' in why and tree(vol) == before, why)
        written, why = stick.place(vol, efi=src)
        check('  and one that does not replaces it, and leaves nothing beside it',
              not why and set(tree(vol).values()) == {'new'}
              and [p.name for p in vol.iterdir()] == ['EFI'], (why, list(vol.iterdir())))
        renamed = os.rename

        def stuck(a, b):
            if Path(b).name == 'EFI' and '.new' in Path(a).name:
                raise OSError(5, 'Input/output error')
            return renamed(a, b)
        efi(vol, 'mine again')
        before = tree(vol)
        swapin.os.rename = stuck
        try:
            written, why = stick.place(vol, efi=src)
        finally:
            swapin.os.rename = renamed
        check('  and a stick that fails at the swap itself has the old one put back',
              why and tree(vol) == before, (why, tree(vol)))

        # --- the build
        esp = tmp / 'esp'
        for n in ('EFI/Microsoft/Boot/bootmgfw.efi', 'EFI/ubuntu/grubx64.efi'):
            (esp / n).parent.mkdir(parents=True, exist_ok=True)
            (esp / n).write_text('theirs')
        args = ['--platform', 'laptop', '--cpu', 'kaby-lake', '--no-validate']
        import contextlib
        import io

        def built(out):
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                rc = build.main(args + ['--out', str(out)])
            return rc, said.getvalue()
        before = tree(esp)
        rc, said = built(esp / 'EFI')
        check('a build into an EFI partition with other systems on it is refused',
              rc and tree(esp) == before and 'Microsoft' in said and 'ubuntu' in said, said[-200:])
        docs = tmp / 'Documents'
        docs.mkdir()
        (docs / 'thesis.docx').write_text('three years')
        rc, said = built(docs)
        check('  and into a folder of somebody\'s', rc and tree(docs) == {'thesis.docx': 'three years'}, said[-200:])
        out = tmp / 'mine' / 'EFI'
        rc, said = built(out)
        check('  and one into a new folder is made', not rc and (out / 'OC/config.plist').exists(), said[-300:])
        (out / 'OC/Kexts/Mine.kext').mkdir()
        (out / 'OC/Kexts/Mine.kext/x').write_text('by hand')
        rc, said = built(out)
        kept = out.with_name('EFI-previous')
        check('  and a second keeps the first, with what was added to it, and names where',
              not rc and (kept / 'OC/Kexts/Mine.kext/x').exists() and str(kept) in said
              and not (out / 'OC/Kexts/Mine.kext').exists(), said[-300:])
        rc, said = built(out)
        check('  and a third keeps one, not two', not rc and sorted(
            p.name for p in out.parent.iterdir()) == ['EFI', 'EFI-previous'], list(out.parent.iterdir()))
        (kept / 'notes.txt').write_text('a person put this here')
        rc, said = built(out)
        check('  and does not delete the kept one once it holds something else',
              not rc and (kept / 'notes.txt').exists() and out.with_name('EFI-previous-2').is_dir(),
              list(out.parent.iterdir()))
        copy_payload = build.copy_payload

        def broken(*_a, **_k):
            raise OSError(28, 'No space left on device')
        before = sorted(str(p.relative_to(out)) for p in out.rglob('*'))
        build.copy_payload = broken
        try:
            rc, said = built(out)
        finally:
            build.copy_payload = copy_payload
        check('  and a disk that fills up leaves the EFI that was there',
              rc and 'as it was' in said
              and sorted(str(p.relative_to(out)) for p in out.rglob('*')) == before, said[-200:])
        if hasattr(os, 'symlink') and os.name != 'nt':
            (tmp / 'link').symlink_to(docs)
            rc, said = built(tmp / 'link')
            check('  and a link is not followed', rc and (docs / 'thesis.docx').exists(), said[-200:])

        # --- the image builder: two volumes of one name
        saved = installer._run
        mine, image = tmp / 'Volumes/EFI', tmp / 'Volumes/EFI 1'
        efi(mine, 'the running system')
        image.mkdir(parents=True)
        mounts = {'/dev/disk9s1': (image, 'disk9'), '/dev/disk9s2': (tmp / 'Volumes/USB 1', 'disk9'),
                  '/dev/disk8s1': (mine, 'disk0')}

        def answer(*c, **_k):
            if c[:3] == ('diskutil', 'info', '-plist') and c[3] in mounts:
                where, disk = mounts[c[3]]
                return types.SimpleNamespace(returncode=0, stderr='', stdout=pl.dumps(
                    {'MountPoint': str(where), 'ParentWholeDisk': disk}).decode())
            return types.SimpleNamespace(returncode=1, stdout='', stderr='')
        installer._run = answer
        try:
            before = tree(mine)
            why = installer.place_efi(src, '/dev/disk9')
            check('the image gets the EFI, and the EFI partition the Mac runs from keeps its own',
                  why is None and set(tree(image).values()) == {'new'} and tree(mine) == before, why)
            check('  and a partition that is on another disk is not it',
                  installer.mount_of('/dev/disk8', 1) is None)
        finally:
            installer._run = saved
        was = installer.creator
        installer.creator = lambda app: Path(app) / 'createinstallmedia'
        app = tmp / 'An $(touch PWNED) App'
        app.mkdir()
        (app / 'createinstallmedia').write_text('#!/bin/sh\necho "$@" > "$0.ran"\n')
        (app / 'createinstallmedia').chmod(0o755)
        try:
            script = installer.privileged(app, '/dev/disk9', legacy=False, volume='/Volumes/USB 1')
        finally:
            installer.creator = was
        check('the script that runs as root has no volume in it by name alone',
              "VOLUME='/Volumes/USB 1'" in script and '/Volumes/USB ' not in script.replace("'/Volumes/USB 1'", ''))
        if os.name != 'nt':
            for on, runs in (('disk9', True), ('disk0', False), ('', False)):
                bins = tmp / f'bin{on}'
                bins.mkdir()
                (bins / 'diskutil').write_text(f'#!/bin/sh\necho "   Part of Whole:            {on}"\n')
                (bins / 'diskutil').chmod(0o755)
                ran = app / 'createinstallmedia.ran'
                ran.unlink(missing_ok=True)
                r = subprocess.run(['/bin/sh', '-c', script], capture_output=True, text=True, cwd=tmp,
                                   env=dict(os.environ, PATH=f'{bins}:/usr/bin:/bin'))
                check(f'  and it erases nothing when the volume is on {on or "no disk"!r}' if not runs else
                      '  and it goes on when the volume is on the disk made for it',
                      ran.exists() is runs and (r.returncode == 0) is runs, (r.returncode, r.stderr))
            check('  and nothing in a path is run', not (tmp / 'PWNED').exists())

    # --- which disk
    saved = (stick._run, stick.sys.platform, stick.time.sleep)
    calls = []

    def ok(text=''):
        return types.SimpleNamespace(returncode=0, stdout=text, stderr='')

    def mac(disks, root):
        def run(*c, **_k):
            calls.append(c)
            if c[:3] == ('diskutil', 'list', '-plist'):
                if c[3:4] == ('external',):
                    return ok(pl.dumps({'WholeDisks': list(disks)}).decode())
                return ok(pl.dumps({'AllDisksAndPartitions': []}).decode())
            if c[:3] == ('diskutil', 'info', '-plist'):
                if c[3] == '/':
                    return ok(pl.dumps(root).decode()) if root else types.SimpleNamespace(returncode=1, stdout='', stderr='')
                about = disks.get(c[3].removeprefix('/dev/'))
                return ok(pl.dumps(about).decode())
            return ok()
        return run

    def usb(name, size, **more):
        return dict({'Internal': False, 'MediaName': name, 'TotalSize': size, 'BusProtocol': 'USB',
                     'RemovableMediaOrExternalDevice': True}, **more)
    inside = {'ParentWholeDisk': 'disk3', 'APFSPhysicalStores': [{'APFSPhysicalStore': 'disk0s2'}]}
    try:
        stick.sys.platform = 'darwin'
        stick.time.sleep = lambda _s: None
        disks = {'disk4': usb('SanDisk Cruzer', 16 * 10 ** 9)}
        stick._run = mac(disks, inside)
        shown = stick.sticks()[0]
        check('the list says which disk it means by more than its name, and no serial number',
              shown['key'] and 'marks' not in shown, shown)
        disks['disk4'] = usb('WD Elements Backup', 2 * 10 ** 12)
        calls.clear()
        mount, why = stick.prepare('disk4', shown['key'])
        erased = [c for c in calls if 'eraseDisk' in c or 'partitionDisk' in c]
        check('a disk put in where the chosen one was, under its name, is not erased',
              mount is None and not erased and 'WD Elements' in why, (why, erased))
        import contextlib
        import io
        for argv in (['--prepare', 'disk4', '--yes', '--key', shown['key']],
                     ['--prepare', 'disk4', '--yes', '--key', ''], ['--prepare', 'disk4', '--yes']):
            with contextlib.redirect_stdout(io.StringIO()):
                rc = stick.main(argv)
            check(f'  nor with {" ".join(argv[2:])[:12]}...',
                  rc and not [c for c in calls if 'eraseDisk' in c], calls)
        mount, why = stick.prepare('disk4', stick.sticks()[0]['key'])
        check('  and the disk that was chosen is', why is None and [c for c in calls if 'eraseDisk' in c], why)
        check('  without a mount to name, which is not an error', mount == [], mount)
        twin = {'disk4': usb('SanDisk', 16 * 10 ** 9, DeviceTreePath='IODeviceTree:/port1', DiskUUID='A')}
        stick._run = mac(twin, inside)
        key = stick.sticks()[0]['key']
        twin['disk4'] = usb('SanDisk', 16 * 10 ** 9, DeviceTreePath='IODeviceTree:/port1', DiskUUID='B')
        check('  nor its twin, of one make and size and in one port', stick.prepare('disk4', key)[0] is None)
        stick._run = mac({'disk4': usb('Samsung T7', 10 ** 12)},
                         {'ParentWholeDisk': 'disk5', 'APFSPhysicalStores': [{'APFSPhysicalStore': 'disk4s2'}]})
        check('a Mac started from an external APFS disk is not offered that disk', stick.sticks() == [])
        stick._run = mac({'disk4': usb('SanDisk', 16 * 10 ** 9)}, None)
        check('when it cannot be told what it started from, nothing is offered', stick.sticks() == [])
        check('  and the window is told why', stick.document()['asked'] is False
              and 'running from' in stick.document()['trouble'])
        for name, more in (('a Thunderbolt RAID', {'BusProtocol': 'Thunderbolt'}),
                           ('a disk that is not removable', {'RemovableMediaOrExternalDevice': False}),
                           ('an internal one', {'Internal': True}),
                           ('a disk image', {'BusProtocol': 'Disk Image'})):
            stick._run = mac({'disk6': usb('X', 10 ** 12, **more)}, inside)
            check(f'{name} is not a stick', stick.sticks() == [], stick.sticks())

        stick.sys.platform = 'linux'

        def linux(tree_, source='/dev/nvme0n1p2', under='nvme0n1p2 part\nnvme0n1 disk\n'):
            def run(*c, **_k):
                if c[0] == 'lsblk' and '-J' in c:
                    return ok(json.dumps({'blockdevices': tree_}))
                if c[0] == 'findmnt':
                    return ok(source + '\n')
                # as lsblk is: a name with a subvolume on it is not a device
                if c[0] == 'lsblk' and '-s' in c and '[' not in c[-1]:
                    return ok(under)
                return types.SimpleNamespace(returncode=1, stdout='', stderr='')
            return run

        def disk(name, mounts=(), **more):
            return dict({'name': name, 'size': '500107862016', 'rm': False, 'tran': 'usb', 'model': 'M', 'type': 'disk',
                         'children': [{'name': name + '1', 'type': 'part', 'mountpoint': m, 'fstype': 'ext4',
                                       'children': []} for m in mounts]}, **more)
        stick._run = linux([disk('sda', rm='0', tran='sata')])
        check('lsblk\'s "0" is no, so an internal disk is not removable', stick.sticks() == [], stick.sticks())
        stick._run = linux([disk('sdb', rm='1', tran='usb')])
        check('  and its "1" is yes', [x['device'] for x in stick.sticks()] == ['sdb'])
        lvm = disk('sdb')
        lvm['children'] = [{'name': 'sdb3', 'type': 'part', 'mountpoint': None, 'children': [
            {'name': 'luks', 'type': 'crypt', 'mountpoint': None, 'children': [
                {'name': 'vg-root', 'type': 'lvm', 'mountpoint': '/', 'children': []}]}]}]
        for what, tree_, source, under in (
                ('btrfs, where the source has a subvolume in it', [disk('sdb')], '/dev/sdb2[/root]', 'sdb2 part\nsdb disk\n'),
                ('LVM on LUKS', [lvm], '/dev/mapper/vg-root', 'vg-root lvm\nluks crypt\nsdb3 part\nsdb disk\n'),
                ('LVM on LUKS, seen only in the tree', [lvm], 'overlay', ''),
                ('a live USB', [disk('sdb', ['/run/live/medium'])], 'overlay', ''),
                ('a live USB of another kind', [disk('sdb', ['/cdrom'])], '/cow', ''),
                ('a disk with the swap in use', [disk('sdb', ['[SWAP]'])], 'overlay', '')):
            stick._run = linux(tree_, source, under)
            check(f'Linux running from {what} is not offered that disk', stick.sticks() == [], stick.sticks())
        stick._run = linux([disk('sdb'), disk('nvme0n1', ['/'], tran='nvme')])
        got = [x['device'] for x in stick.sticks()]
        check('  and the stick beside it is', got == ['sdb'], got)
        stick._run = linux([disk('mmcblk0', rm=True, tran=None)])
        key = stick.sticks()[0]['key']
        check('a card reader\'s partitions are named as they are',
              '/dev/mmcblk0p1' in stick.prepare('mmcblk0', key)[1])
        rufus = {'volumes': [{'fs': 'msdos', 'called': 'MS-DOS FAT12', 'mount': '/V/RUFUS', 'free': 26000, 'bytes': 1048576},
                             {'name': 'UNPLUGGED', 'fs': 'exfat', 'mount': '/V/data', 'free': 10 ** 10, 'bytes': 10 ** 10}]}
        ventoy = {'volumes': [{'fs': 'msdos', 'called': 'MS-DOS FAT16', 'mount': '/V/VTOYEFI', 'free': 10 ** 7, 'bytes': 33554432},
                              {'name': 'UNPLUGGED', 'fs': 'exfat', 'mount': '/V/Ventoy', 'free': 10 ** 10, 'bytes': 10 ** 10}]}
        small = {'volumes': [dict(ventoy['volumes'][0], called='MS-DOS FAT32'), ventoy['volumes'][1]]}
        for what, case in (('Rufus', rufus), ('Ventoy', ventoy), ('something with a small FAT32 partition', small)):
            check(f'a stick {what} made is not laid out for an offline install',
                  stick.offline_volumes(case)[0] is None, stick.offline_volumes(case))
    finally:
        stick._run, stick.sys.platform, stick.time.sleep = saved
    was = stick.subprocess.run
    try:
        def slow(*_a, **_k):
            raise subprocess.TimeoutExpired('diskutil', 60)
        stick.subprocess.run = slow
        said = stick._said(stick._run('diskutil', 'x'))
        check('a command that did not finish is not one that is not there',
              'may have started' in said and 'not on this machine' not in said, said)
        seen = []
        stick.subprocess.run = lambda c, **k: seen.append((c, k)) or types.SimpleNamespace(returncode=0, stdout='', stderr='')
        stick._run('powershell', '-NoProfile', '-Command', 'Get-Disk')
        check('PowerShell is asked to answer in UTF-8, and read as that',
              'UTF8' in seen[0][0][-1] and seen[0][1]['encoding'] == 'utf-8', seen)
    finally:
        stick.subprocess.run = was



def what_a_person_changed():
    """Taking a community driver in or out leaves what the person did.

    v1.0.8 made the config again from the built one and lost the ROM it had
    told them to put in."""
    import hashlib
    import io
    import plistlib as pl
    import zipfile
    import acpi
    import community
    import recovery
    import swapin
    import threeway

    by = {p['name']: p for p in community.projects()}

    def zipped(name, body='x'):
        b = io.BytesIO()
        with zipfile.ZipFile(b, 'w') as z:
            z.writestr(f'{name}.kext/Contents/Info.plist', pl.dumps(
                {'CFBundleExecutable': name, 'CFBundleIdentifier': f'x.{name}'}))
            z.writestr(f'{name}.kext/Contents/MacOS/{name}', body)
        return b.getvalue()
    files = {n: zipped(n) for n in ('AppleIGC', 'IntelSpeedShiftEPP')}
    picks = {n: dict(by[n], sha256=hashlib.sha256(files[n]).hexdigest(), min_darwin=None, max_darwin=None)
             for n in files}

    def get(url, accept=None):
        return next(b for n, b in files.items() if n in url)

    def start(tmp):
        efi = Path(tmp) / 'EFI'
        run([sys.executable, 'tools/build.py', '--platform', 'laptop', '--cpu', 'kaby-lake',
             '--no-validate', '--out', str(efi)])
        return efi

    def read(efi):
        return pl.loads((efi / 'OC/config.plist').read_bytes())

    def apply(efi, *names, darwin=25):
        return community.apply(efi, [picks[n] for n in names], darwin=darwin, say=lambda *_: None,
                               get=get, cache=Path(efi).parent / 'cache')
    GUID = community.BOOT_GUID

    def edit(efi):
        c = read(efi)
        c['PlatformInfo']['Generic']['ROM'] = bytes.fromhex('a4b1c2d3e4f5')
        c['NVRAM']['Add'][GUID]['boot-args'] = c['NVRAM']['Add'][GUID]['boot-args'].replace('-v', '').strip() + ' alcid=28'
        c['Kernel']['Add'].append(dict(c['Kernel']['Add'][0], BundlePath='USBMap.kext', ExecutablePath=''))
        next(e for e in c['Kernel']['Add'] if e['BundlePath'] == 'WhateverGreen.kext')['Enabled'] = False
        c['Misc']['Boot']['Timeout'] = 2
        (efi / 'OC/config.plist').write_bytes(pl.dumps(c, sort_keys=False))

    def edits(efi):
        c = read(efi)
        return (c['PlatformInfo']['Generic']['ROM'].hex(), 'alcid=28' in c['NVRAM']['Add'][GUID]['boot-args'].split(),
                '-v' in c['NVRAM']['Add'][GUID]['boot-args'].split(),
                'USBMap.kext' in [e['BundlePath'] for e in c['Kernel']['Add']],
                next(e for e in c['Kernel']['Add'] if e['BundlePath'] == 'WhateverGreen.kext')['Enabled'],
                c['Misc']['Boot']['Timeout'])
    theirs = ('a4b1c2d3e4f5', True, False, True, False, 2)
    with tempfile.TemporaryDirectory() as tmp:
        efi = start(tmp)
        plain = (efi / 'OC/config.plist').read_bytes()
        check('a driver goes in', apply(efi, 'AppleIGC') is None
              and 'AppleIGC.kext' in [e['BundlePath'] for e in read(efi)['Kernel']['Add']])
        check('  and out again, and an EFI nobody edited is the built one to the byte',
              community.remove(efi, ['AppleIGC'], say=lambda *_: None) is None
              and (efi / 'OC/config.plist').read_bytes() == plain)
        apply(efi, 'AppleIGC')
        edit(efi)
        as_edited = (efi / 'OC/config.plist').read_bytes()
        said = []
        why = community.remove(efi, ['AppleIGC'], say=said.append)
        check('taking one out keeps everything that was changed by hand', why is None and edits(efi) == theirs,
              (why, edits(efi)))
        check('  takes out what it had put in', 'AppleIGC.kext' not in
              [e['BundlePath'] for e in read(efi)['Kernel']['Add']] and not (efi / 'OC/Kexts/AppleIGC.kext').exists())
        check('  keeps the file as it was, and does not say the EFI is as it was built',
              (efi / 'OC' / community.EDITED).read_bytes() == as_edited
              and not any('as it was built' in x for x in said) and any('was kept' in x for x in said), said)
    with tempfile.TemporaryDirectory() as tmp:
        efi = start(tmp)
        apply(efi, 'AppleIGC')
        edit(efi)
        check('putting a second one in keeps it too', apply(efi, 'IntelSpeedShiftEPP') is None
              and edits(efi) == theirs, edits(efi))
        check('  and both are there', {'AppleIGC.kext', 'IntelSpeedShiftEPP.kext'}
              <= {e['BundlePath'] for e in read(efi)['Kernel']['Add']})
        check('  and taking the first out again', community.remove(efi, ['AppleIGC'], say=lambda *_: None) is None
              and edits(efi) == theirs and 'IntelSpeedShiftEPP.kext' in
              [e['BundlePath'] for e in read(efi)['Kernel']['Add']], edits(efi))
        (efi / 'OC/Kexts/IntelSpeedShiftEPP.kext/Contents/MacOS/IntelSpeedShiftEPP').write_text('a newer one, by hand')
        community.remove(efi, ['IntelSpeedShiftEPP'], say=lambda *_: None)
        check('a kext that was replaced by hand is moved out and not deleted',
              (efi / 'OC/Kexts-yours/IntelSpeedShiftEPP.kext/Contents/MacOS/IntelSpeedShiftEPP').read_text()
              == 'a newer one, by hand' and not (efi / 'OC/Kexts/IntelSpeedShiftEPP.kext').exists())
    with tempfile.TemporaryDirectory() as tmp:
        efi = start(tmp)
        apply(efi, 'AppleIGC')
        (efi / 'OC/config.plist').write_text('<plist><dict><key>half')
        for what, why in (('out', community.remove(efi, ['AppleIGC'], say=lambda *_: None)),
                          ('in', apply(efi, 'IntelSpeedShiftEPP'))):
            check(f'a config that cannot be read is not written over, taking one {what}',
                  why and 'cannot be read' in why
                  and (efi / 'OC/config.plist').read_text() == '<plist><dict><key>half', why)
    for what in ('in', 'out'):
        with tempfile.TemporaryDirectory() as tmp:
            efi = start(tmp)
            apply(efi, 'AppleIGC')
            edit(efi)
            before = {str(f.relative_to(efi)): f.read_bytes() for f in efi.rglob('*') if f.is_file()}
            dump = community.plistlib.dump

            def full(config, fh, **_k):
                fh.write(b'<?xml version="1.0"?>')
                raise OSError(28, 'No space left on device')
            community.plistlib.dump = full
            try:
                why = (community.remove(efi, ['AppleIGC'], say=lambda *_: None) if what == 'out'
                       else apply(efi, 'IntelSpeedShiftEPP'))
            finally:
                community.plistlib.dump = dump
            after = {str(f.relative_to(efi)): f.read_bytes() for f in efi.rglob('*') if f.is_file()}
            check(f'a disk that fills up while one is taken {what} changes nothing at all',
                  why and 'as it was' in why and before == after, (why, set(before) ^ set(after)))
    only = dict(picks['AppleIGC'], min_darwin=24)
    with tempfile.TemporaryDirectory() as tmp:
        efi = start(tmp)
        plain = (efi / 'OC/config.plist').read_bytes()
        why = community.apply(efi, [only], darwin=22, say=lambda *_: None, get=get, cache=Path(tmp) / 'c')
        check('a driver that says which macOS it is for does not go into an older one',
              why and 'not for this macOS' in why and (efi / 'OC/config.plist').read_bytes() == plain, why)
        check('  and AirPort_RTW89 says so for Ventura', community.outside(by['AirPort_RTW89'], 22)
              and not community.outside(by['AirPort_RTW89'], 24) and not community.outside(by['AirPort_RTW89'], None))

    m = threeway.merge
    check('where only one changed it, that one', m(1, 1, 2) == 2 and m(1, 3, 1) == 3 and m(1, 3, 2) == 3)
    check('  a key the person deleted stays deleted, and one this program drops goes',
          m({'a': 1, 'b': 2}, {'a': 1}, {'a': 1, 'b': 2}) == {'a': 1}
          and m({'a': 1, 'b': 2}, {'a': 1, 'b': 2}, {'a': 1}) == {'a': 1})

    def kext(*names):
        return [{'BundlePath': n} for n in names]
    check('  an order the person gave the kexts stays', m(kext('A', 'B'), kext('B', 'A'), kext('A', 'B', 'C'))
          == kext('B', 'A', 'C') or m(kext('A', 'B'), kext('B', 'A'), kext('A', 'B', 'C')) == kext('B', 'C', 'A'),
          m(kext('A', 'B'), kext('B', 'A'), kext('A', 'B', 'C')))
    check('  and one of theirs stays after the one it followed',
          m(kext('A', 'B'), kext('A', 'X', 'B'), kext('A', 'B', 'C')) == kext('A', 'X', 'B', 'C'))
    args = lambda b, o, t: m({'boot-args': b}, {'boot-args': o}, {'boot-args': t})['boot-args'].split()
    check('  boot-args are merged one by one: theirs stay, a driver\'s come and go',
          args('-v keepsyms=1', 'keepsyms=1 alcid=28', '-v keepsyms=1 -amfipassbeta') == ['keepsyms=1', 'alcid=28', '-amfipassbeta']
          and args('-v -amfipassbeta', '-v -amfipassbeta alcid=28', '-v') == ['-v', 'alcid=28'],
          args('-v -amfipassbeta', '-v -amfipassbeta alcid=28', '-v'))
    check('  a list nothing in it names is the person\'s when they changed it',
          m([1, 2], [1, 3], [1, 2, 4]) == [1, 3] and m([1, 2], [1, 2], [1, 2, 4]) == [1, 2, 4])

    # what a report carries that is not about the machine
    with tempfile.TemporaryDirectory() as tmp:
        for name, head in (('DSDT.aml', b'DSDT'), ('MSDM.aml', b'MSDM'), ('SLIC.aml', b'SLIC'),
                           ('SSDT1.aml', b'MSDM'), ('msdm.dat', b'\0\0\0\0'), ('SSDT2.aml', b'SSDT')):
            (Path(tmp) / name).write_bytes(head + b'\0' * 32)
        acpi.withhold(tmp)
        left = sorted(p.name for p in Path(tmp).iterdir())
        check('the Windows key does not leave with the tables, under any name',
              left == ['DSDT.aml', 'SSDT2.aml'], left)
        ready, saved = acpi.platform_key, (acpi.available, acpi.prepare, acpi.load)

        class Tool:
            class SSDT:
                def __init__(self):
                    self.u = type('U', (), {})()
                    self.d = type('D', (), {'dump_tables': staticmethod(self.fill)})()

                @staticmethod
                def fill(into):
                    Path(into).mkdir(exist_ok=True)
                    (Path(into) / 'DSDT.aml').write_bytes(b'DSDT1234')
                    (Path(into) / 'MSDM.aml').write_bytes(b'MSDM1234')
                    return into
        try:
            acpi.platform_key = lambda: 'linux'
            acpi.available, acpi.prepare, acpi.load = (lambda: True), (lambda w: w), (lambda w: Tool)
            out, why = acpi.dump(Path(tmp) / 'work', Path(tmp) / 'ACPI')
            check('  and the dump itself is what withholds it',
                  out and [p.name for p in Path(out).iterdir()] == ['DSDT.aml'], (out, why))
        finally:
            acpi.platform_key = ready
            acpi.available, acpi.prepare, acpi.load = saved

    # what a recovery that did not come is said to be
    load, sys_argv = recovery._load, sys.argv

    def saying(line):
        def main():
            print(line)
            return 1
        return lambda _t: type('M', (), {'main': staticmethod(main)})
    try:
        for line, want, unwanted in (
                ('ERROR: "HTTP Error 403: Forbidden" when connecting to https://osrecovery.apple.com', 'did not answer', 'chunklist'),
                ('ERROR: <urlopen error timed out>', 'did not answer', 'chunklist'),
                ('ERROR: Image verification failed. (Invalid chunk 3)', 'chunklist', 'did not answer')):
            recovery._load = saying(line)
            with tempfile.TemporaryDirectory() as tmp:
                _, why = recovery.fetch({'board': 'Mac-1', 'name': 'X'}, tmp, tool=Path('x'))
            check(f'a recovery that did not come says why: {line[7:32]}', want in why and unwanted not in why, why)
    finally:
        recovery._load, sys.argv = load, sys_argv
    r = run([sys.executable, 'tools/recovery.py', '--list', '--machine', 'tools/fixtures/thinkpad-e570.json'])
    check('and the list of them takes a report', r.returncode == 0 and 'Traceback' not in r.stderr, r.stderr[-200:])



def what_comes_from_the_network():
    """Who is believed, what a cut connection does, and where a download is kept.

    v1.0.8's Mac package could download nothing and read Apple's catalog from
    whoever answered, and every check passed: none ran without the certificates
    of the Python on the machine that built it."""
    import http.server
    import threading
    import time
    import types
    import urllib.error
    import urllib.request
    import acpi
    import community
    import fullinstaller
    import itlwm
    import netget
    import unplugged

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        roots = tmp / 'cert.pem'
        roots.write_text('x')
        (tmp / 'empty').mkdir()
        nothing = types.SimpleNamespace(cafile=None, capath=None)
        folder = types.SimpleNamespace(cafile=None, capath=str(tmp / 'empty'))
        there = types.SimpleNamespace(cafile='/x', capath=None)
        was = netget.sys
        try:
            netget.sys = types.SimpleNamespace(platform='darwin')
            for what, have, env, want in (
                    ('none are where this Python looks', nothing, {}, str(roots)),
                    ('the folder it looks in is empty', folder, {}, str(roots)),
                    ('they are', there, {}, None),
                    ('somebody has said where', nothing, {'SSL_CERT_FILE': '/mine'}, '/mine')):
                netget.ensure_roots(env, have, (str(tmp / 'no'), str(roots)))
                check(f'the system\'s certificates are used when {what}' if want == str(roots) else
                      f'  and are left alone when {what}', env.get('SSL_CERT_FILE') == want, env)
        finally:
            netget.sys = was
    # for real: a Python that has none where it looks, which is the packaged one
    if sys.platform != 'win32' and any(os.path.isfile(c) for c in netget.ROOTS):
        code = ('import ssl, types, sys; sys.path.insert(0, "tools")\n'
                'P = ssl.get_default_verify_paths()\n'
                'ssl.get_default_verify_paths = lambda: types.SimpleNamespace(cafile=None, capath=None, '
                'openssl_cafile="/nowhere/cert.pem", openssl_capath="/nowhere")\n'
                'import netget, fullinstaller, tempfile, pathlib\n'
                'c = netget.context(); print(c.verify_mode == ssl.CERT_REQUIRED, c.check_hostname, '
                'c.cert_store_stats()["x509_ca"] > 20)\n'
                'm = fullinstaller.load(fullinstaller.prepare(pathlib.Path(tempfile.mkdtemp()) / "g"))\n'
                'd = sys.modules["Scripts.downloader"].Downloader()\n'
                'print(d.ssl_context.verify_mode == ssl.CERT_REQUIRED, d.ssl_context.check_hostname)\n'
                'import acpi\n'
                'm = acpi.load(acpi.prepare(pathlib.Path(tempfile.mkdtemp()) / "s"))\n'
                'd = sys.modules["Scripts.downloader"].Downloader()\n'
                'print(d.ssl_context.verify_mode == ssl.CERT_REQUIRED)\n')
        env = {k: v for k, v in os.environ.items() if not k.startswith('SSL_CERT')}
        r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, env=env)
        got = r.stdout.split()
        check('a Python with no certificates of its own finds the system\'s, and checks with them',
              got[:3] == ['True'] * 3, r.stdout + r.stderr[-300:])
        check('  and gibMacOS does not turn checking off there', got[3:5] == ['True'] * 2, r.stdout + r.stderr[-300:])
        check('  nor SSDTTime', got[5:6] == ['True'], r.stdout + r.stderr[-300:])
    for name in ('itlwm', 'community', 'unplugged', 'fullinstaller', 'recovery', 'acpi'):
        src = Path(f'tools/{name}.py').read_text(encoding='utf-8')
        check(f'{name} opens no connection of its own', 'urlopen(' not in src
              or name == 'community' and src.count('urlopen(') == 2, src.count('urlopen('))

    # a server that hangs up in the middle
    class Cut(http.server.BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def do_GET(self):
            self.send_response(200)
            if 'chunked' in self.path:
                self.send_header('Transfer-Encoding', 'chunked')
                self.end_headers()
                self.wfile.write(b'64\r\nhalf')
            else:
                self.send_header('Content-Length', '1000')
                self.end_headers()
                self.wfile.write(b'x' * 100)
            self.close_connection = True

        def log_message(self, *_a):
            pass
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Cut)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{server.server_port}'
    plain = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
    try:
        for path in ('/length', '/chunked'):
            try:
                body = netget.read(urllib.request.Request(base + path), opener=lambda r: plain(r, timeout=20))
                said = f'{len(body)} bytes, taken as whole'
            except urllib.error.URLError as exc:
                said = exc
            except Exception as exc:                # noqa: BLE001
                said = f'{type(exc).__name__}, which nothing catches'
            check(f'a connection cut in the middle ({path[1:]}) is a download that failed',
                  isinstance(said, urllib.error.URLError) and 'cut' in str(said), said)
        real = netget.read
        netget.read = lambda r, **_k: real(urllib.request.Request(base + '/length'), opener=lambda q: plain(q, timeout=20))
        try:
            with tempfile.TemporaryDirectory() as tmp:
                _, why = unplugged.fetch(tmp)
                check('  in UnPlugged', why and 'could not be downloaded' in why, why)
                p = next(q for q in community.projects() if q['name'] == 'AppleIGC')
                _, why = community.fetch(p, cache=tmp)
                check('  in a community driver', why and 'could not be downloaded' in why, why)
                was, itlwm.CACHE = itlwm.CACHE, Path(tmp)
                try:
                    _, why = itlwm.resolve(22)
                finally:
                    itlwm.CACHE = was
                check('  in Intel Wi-Fi, which the build goes on without', 'could not be downloaded' in why, why)
        finally:
            netget.read = real
    finally:
        server.shutdown()
        server.server_close()

    # and one that never answers: gibMacOS waits for ever, and the list with it.
    # The real tool, the real catalog function, a socket that says nothing
    import socket as _socket
    with _socket.socket() as deaf, tempfile.TemporaryDirectory() as tmp:
        deaf.bind(('127.0.0.1', 0))
        deaf.listen(64)
        asked, plist = [], __import__('plistlib')
        day = __import__('datetime').datetime(2026, 1, 1)
        feed = plist.dumps({'Products': {f'p{n}': {
            'PostDate': day, 'Packages': [{'URL': 'x/InstallAssistant.pkg', 'Size': 1}],
            'ServerMetadataURL': f'smd{n}', 'Distributions': {'English': f'dist{n}'},
            'ExtendedMetaInfo': {'InstallAssistantPackageIdentifiers': {'SharedSupport': 'com.apple.pkg.InstallAssistant.x'}}}
            for n in range(5)}})
        silent = set()

        def answer(url):
            if url.startswith('smd'):
                return plist.dumps({'CFBundleShortVersionString': '15.1', 'localization': {'English': {'title': 'macOS Sequoia'}}})
            return b'<key>BUILD</key><string>24B83</string><key>VERSION</key><string>15.1</string>' \
                if url.startswith('dist') else feed

        def spoken(request, timeout=None, **_k):
            url = request.full_url
            asked.append(url)
            key = (url, asked.count(url))
            if url in silent or key in silent:
                # a connection that is made and then says nothing, as it was
                with _socket.create_connection(deaf.getsockname(), timeout=min(timeout or 60, 0.2)) as c:
                    return c.recv(1)
            return answer(url)
        real, real_request = netget.read, urllib.request.Request
        # pages of the made-up catalog have no scheme, so a request is only its name
        fullinstaller.urllib.request.Request = lambda url, headers=None: types.SimpleNamespace(full_url=url)
        netget.read = spoken

        def run():
            asked.clear()
            began = time.monotonic()
            got = fullinstaller.catalog(Path(tmp) / 'g')
            return *got, time.monotonic() - began
        try:
            silent.clear()
            g, why, _ = run()
            check('a catalog that answers is read', g and not why and len(g.mac_prods) == 5, why)
            silent.add(('smd2', 1)), silent.add(('dist3', 1)), silent.add(('dist3', 2))
            g, why, _ = run()
            check('  a page that is silent once or twice is asked for again',
                  g and not why and {p['title'] for p in g.mac_prods} == {'macOS Sequoia'}
                  and {p['build'] for p in g.mac_prods} == {'24B83'} and asked.count('dist3') == 3, (why, asked))
            silent.clear()
            silent.add('smd2')
            g, why, took = run()
            check('  one that stays silent is said, and not a list with a macOS missing',
                  g is None and why and 'could not be read' in why and 'Try again' in why, why)
            check('  and the rest are not waited for', asked[-6:] == ['smd2'] * 6
                  and asked.count('smd2') == 6 and took < 20, (asked[-5:], took))
            silent.clear()
            first = asked[0]
            silent.add(first)
            g, why, _ = run()
            check('  nor is the catalog itself', g is None and 'could not be read' in (why or ''), why)
        finally:
            netget.read, urllib.request.Request = real, real_request
        check('  each is waited for a few seconds', 5 <= fullinstaller.Pages.PATIENCE <= 30, fullinstaller.Pages.PATIENCE)
        seen = []
        real = netget.read
        netget.read = lambda r, timeout=None, **_k: seen.append(timeout) or b''
        try:
            fullinstaller.Pages(types.SimpleNamespace(ua={})).get_bytes('http://x/')
        finally:
            netget.read = real
        check('  and that is what the reading is given', seen == [fullinstaller.Pages.PATIENCE], seen)

    # an answer of "no" is one, and is not asked for again
    def refused(_r):
        seen.append(1)
        raise urllib.error.HTTPError('http://x/', 404, 'no', {}, None)
    seen = []
    pages = fullinstaller.Pages(types.SimpleNamespace(ua={}), refused)
    check('  a page that is not there is not a silence',
          pages.get_bytes('http://x/') is None and len(seen) == 1 and not pages.missed, (seen, pages.missed))
    squeezed = __import__('gzip').compress(b'a list')
    pages = fullinstaller.Pages(types.SimpleNamespace(ua={}), lambda r: squeezed)
    check('  and one that came compressed is opened', pages.get_bytes('http://x/') == b'a list')

    # where it is kept
    with tempfile.TemporaryDirectory() as tmp:
        here = Path(tmp)
        for platform, env, want in (
                ('darwin', {'HOME': tmp}, 'Library/Caches/Hackintosh EFI Builder/x'),
                ('linux', {'HOME': tmp}, '.cache/hackintosh-efi-builder/x'),
                ('linux', {'HOME': tmp, 'XDG_CACHE_HOME': tmp + '/xdg'}, 'xdg/hackintosh-efi-builder/x'),
                ('win32', {'USERPROFILE': tmp, 'LOCALAPPDATA': tmp + '/local'}, 'local/Hackintosh EFI Builder/cache/x')):
            got = netget.cache('x', env, platform)
            check(f'a download is kept in the person\'s own folder on {platform}', got == here / want and got.is_dir(), got)
        (here / 'file').write_text('')
        got = netget.cache('x', {'HOME': str(here / 'file')}, 'linux')
        check('  and in a temporary one when that cannot be written', str(here) not in str(got), got)
    # the program's own folder, read-only, as an AppImage's is
    if os.name != 'nt' and hasattr(os, 'geteuid') and os.geteuid() != 0:
        with tempfile.TemporaryDirectory() as tmp:
            bundle, home = Path(tmp) / 'bundle', Path(tmp) / 'home'
            bundle.mkdir()
            home.mkdir()
            for d in ('data', 'tools', 'EFI'):
                (bundle / d).symlink_to(Path(d).resolve())
            bundle.chmod(0o555)
            code = ('import sys, hashlib, io, zipfile, plistlib; sys.path.insert(0, "tools")\n'
                    'import community, itlwm\n'
                    'b = io.BytesIO(); z = zipfile.ZipFile(b, "w")\n'
                    'z.writestr("AppleIGC.kext/Contents/Info.plist", plistlib.dumps({})); '
                    'z.writestr("AirportItlwm.kext/Contents/MacOS/AirportItlwm", "x"); z.close()\n'
                    'p = next(q for q in community.projects() if q["name"] == "AppleIGC")\n'
                    'h = hashlib.sha256(b.getvalue()).hexdigest()\n'
                    'print(community.fetch(dict(p, sha256=h), get=lambda u, a=None: b.getvalue())[1])\n'
                    's = itlwm.variant_set()\n'
                    'for v in s["variant"]: v["sha256"] = h\n'
                    'itlwm.variant_set = lambda: s\n'
                    'print(itlwm.resolve(22, get=lambda u: b.getvalue())[1])\n')
            env = {k: v for k, v in os.environ.items() if k not in ('COMMUNITY_CACHE', 'ITLWM_CACHE', 'XDG_CACHE_HOME')}
            r = subprocess.run([sys.executable, '-c', code], cwd=bundle, capture_output=True, text=True,
                               env=dict(env, HOME=str(home), PYTHONDONTWRITEBYTECODE='1'))
            bundle.chmod(0o755)
            said = r.stdout.splitlines()
            check('a community driver is downloaded where the program\'s own folder cannot be written',
                  said[:1] == ['None'], r.stdout + r.stderr[-300:])
            check('  and Intel Wi-Fi', len(said) > 1 and 'downloaded' in said[1], r.stdout + r.stderr[-300:])
            check('  and nothing is left in it', sorted(p.name for p in bundle.iterdir()) == ['EFI', 'data', 'tools'])

    with tempfile.TemporaryDirectory() as tmp:
        row = {'prod': {'packages': [{'URL': 'https://x/InstallAssistant.pkg', 'Size': 10}]}}
        why = fullinstaller.check(row, tmp, say=lambda *_: None)
        check('an installer that is not there has not been checked', why and 'not there' in why, why)

    # switches and paths in the packaged program
    with tempfile.TemporaryDirectory() as tmp:
        for argv in (['--recovery-newest'], ['--make-installer', '/nope.app', '--installer-script'],
                     ['--offline-list'], ['--usb-list']):
            code = ('import sys; sys.path.insert(0, "tools"); sys._MEIPASS = %r\n'
                    'import recovery, offline, stick, installer\n'
                    'recovery.newest = lambda *a, **k: ({}, ""); recovery.main = offline.listing = stick.document = lambda *a, **k: {}\n'
                    'installer.main = lambda argv: print("ran", argv) or 0\n'
                    'import setup; sys.argv = ["engine"] + %r; print("ended", setup.main())' % (str(Path('.').resolve()), argv))
            r = subprocess.run([sys.executable, '-c', code], cwd=tmp, capture_output=True, text=True,
                               stdin=subprocess.DEVNULL, env=dict(os.environ, PYTHONPATH=str(Path('tools').resolve())))
            check(f'the packaged program takes {" ".join(a for a in argv if a.startswith("--"))}',
                  'Traceback' not in r.stderr and 'ended' in r.stdout, (r.stdout + r.stderr)[-300:])



# the builder, asked nothing: each question is given the answer named for it, or
# what was detected, or the first
DRIVE = """
import sys, json; sys.path.insert(0, 'tools')
import setup
want, asked = json.loads(sys.argv[1]), []
def ask(step, total, question, options, detected=None, allow_skip=False, skip_label='', expert=False):
    asked.append([question, expert, detected if isinstance(detected, (str, int)) else None])
    for part, value in want.items():
        if part in question:
            if value is None: return None
            return next(v for v, l in options if v == value or str(value) in str(l))
    if detected is not None and any(v == detected for v, _ in options): return detected
    if 'Fake' in question or 'Claim' in question or 'brand' in question: return None
    if 'Map the' in question or 'SMBus' in question: return 'no'
    return options[0][0]
setup.ask = ask
import os, community
if os.environ.get('DRIVE_COMMUNITY'):
    sys.stdin = type('S', (), {'isatty': staticmethod(lambda: True), 'readline': staticmethod(lambda: '')})()
    community.apply = lambda efi, picks, **k: print('APPLIED', sorted(p['name'] for p in picks))
    community.validate = lambda efi: 'clean'
if os.environ.get('DRIVE_BREAK') == 'build':
    import build
    build.main = lambda cmd: 1
sys.argv = ['setup.py'] + sys.argv[2:]
try: rc = setup.main()
except SystemExit as e: rc = e.code
print('\\nASKED ' + json.dumps(asked)); print('RC', rc)
"""


def drive(report, out, answers=None, extra=(), **env):
    """(rc, what it printed, the questions) of one whole guided build."""
    r = subprocess.run([sys.executable, '-c', DRIVE, json.dumps(answers or {}), '--machine', str(report),
                        '--out', str(out), *extra], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                       env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1', **env), timeout=240)
    tail = [x for x in r.stdout.splitlines() if x.startswith(('ASKED ', 'RC '))]
    asked = json.loads(tail[0][6:]) if tail else []
    return (tail[1][3:] if len(tail) > 1 else 'crashed'), r.stdout + r.stderr, asked


def what_goes_into_an_efi():
    """Whole EFIs, built and read back, for machines that came out wrong.

    Every one of these came out of v1.0.8 with ocvalidate clean: the config was
    well formed, and it was another machine's."""
    import plistlib as pl
    import build
    import igpu
    import kextorder
    import ocgen
    import recovery
    import smbios
    import summary

    for brand, laptop, want in (
            ('i7-3820', False, 'sandy-bridge-e-ivy-bridge-e'), ('i7-3960X', False, 'sandy-bridge-e-ivy-bridge-e'),
            ('i7-4930K', False, 'sandy-bridge-e-ivy-bridge-e'), ('i7-5820K', False, 'haswell-e'),
            ('i7-5960X', False, 'haswell-e'), ('i7-6950X', False, 'broadwell-e'),
            ('i9-7900X', False, 'skylake-x-w-cascade-lake-x-w'), ('i7-7740X', False, None),
            ('i9-9980XE', False, 'skylake-x-w-cascade-lake-x-w'), ('i9-10980XE', False, 'skylake-x-w-cascade-lake-x-w'),
            # and the ones beside them that are not
            ('i7-3770K', False, 'ivy-bridge'), ('i7-4770K', False, 'haswell'), ('i7-6700K', False, 'sky-lake'),
            ('i9-9900K', False, 'coffe-lake'), ('i9-10900K', False, 'comet-lake'), ('i7-7700K', False, 'kaby-lake'),
            ('i7-3820QM', True, 'ivy-bridge'), ('i9-9980HK', True, 'coffe-lake-plus'),
            # Tiger Lake is neither of its neighbours
            ('i7-1165G7', True, 'tiger-lake'), ('i7-11800H', True, 'tiger-lake'), ('i5-1135G7', False, 'tiger-lake'),
            ('i7-11700K', False, 'rocket-lake'), ('i7-1065G7', True, 'ice-lake'), ('i7-1065G7', False, 'ice-lake'),
            ('i7-10510U', True, 'comet-lake'), ('i5-7200U', True, 'kaby-lake')):
        got = detect.cpu_generation(f'Intel(R) Core(TM) {brand} CPU @ 3.00GHz', laptop)
        check(f'{brand} in a {"laptop" if laptop else "desktop"} is {want}', got == want, got)
    for p in sorted(set(detect.HEDT.values())):
        check(f'  and {p} is a profile there is', (Path('profiles/cpu/desktop-intel') / f'{p}.toml').exists())
    tiger = {'cpu': 'Intel(R) Core(TM) i7-1165G7 @ 2.80GHz', 'generation': 'tiger-lake', 'laptop': True,
             'gpu_devices': [{'name': 'Intel(R) Iris(R) Xe Graphics', 'id': '8086:9a49'}], 'pci_ids': ['8086:9a49']}
    rows = summary.rows(tiger)
    check('a Tiger Lake laptop is not a supported processor, nor its graphics supported',
          rows[0]['verdict'] == summary.UNSUPPORTED and rows[1]['verdict'] not in (summary.SUPPORTED,), rows[:2])

    base = json.loads(Path('tools/fixtures/thinkpad-e570.json').read_text(encoding='utf-8'))

    def machine(tmp, name, **more):
        p = Path(tmp) / f'{name}.json'
        p.write_text(json.dumps(dict(base, **more)), encoding='utf-8')
        return p

    def made(efi):
        return pl.loads((Path(efi) / 'OC/config.plist').read_bytes())

    def bundles(config):
        return [e['BundlePath'] for e in config['Kernel']['Add'] if e.get('Enabled')]
    desk = dict(laptop=False, gpu_devices=[], pci_ids=['8086:15b8'], usb_ids=[], acpi_ids=[], hda_ids=[],
                peripherals=[], device_names={}, nvme=[], oem=None, oem_raw=None, ps2=False)
    with tempfile.TemporaryDirectory() as tmp:
        cases = {
            'the laptop': ({}, {}),
            'an I2C laptop': (dict(pci_ids=['8086:9de8', '8086:15b8'], cpu='Intel(R) Core(TM) i5-8265U CPU @ 1.60GHz',
                                   generation='coffee-lake-whiskey-lake'), {}),
            'an MSI laptop': (dict(oem='msi', oem_raw='Micro-Star International Co., Ltd.'), {}),
            'an MSI Ryzen board': (dict(desk, cpu='AMD Ryzen 7 5800X 8-Core Processor', generation='ryzen-threadripper',
                                        cores=8, oem='msi', oem_raw='Micro-Star International Co., Ltd.'), {}),
            'an MSI Comet Lake board': (dict(desk, cpu='Intel(R) Core(TM) i7-10700K CPU @ 3.80GHz', generation='comet-lake',
                                             cores=8, oem='msi', oem_raw='Micro-Star International Co., Ltd.'), {}),
            'a Haswell-E board': (dict(desk, cpu='Intel(R) Core(TM) i7-5820K CPU @ 3.30GHz', generation='haswell-e', cores=6), {}),
        }
        out = {}
        for name, (more, answers) in cases.items():
            rep_ = machine(tmp, name.replace(' ', '-'), **more)
            efi = Path(tmp) / name.replace(' ', '-') / 'EFI'
            rc, said, asked = drive(rep_, efi, dict({'Which macOS': 'Ventura'}, **answers))
            check(f'{name}: an EFI is built', rc == '0' and 'Traceback' not in said, said[-400:])
            if not (efi / 'OC/config.plist').exists():
                continue
            c = out[name] = made(efi)
            unmet = list(kextorder.check(c['Kernel']['Add']))
            check('  and everything in it has what it needs, before it', not unmet, unmet)
            absent = [b for b in bundles(c) if not (efi / 'OC/Kexts' / b / 'Contents/Info.plist').exists()]
            check('  and is on the disk', not absent, absent)
            wrong = [e['BundlePath'] for e in c['Kernel']['Add'] if e.get('Enabled') and e['ExecutablePath']
                     and not (efi / 'OC/Kexts' / e['BundlePath'] / e['ExecutablePath']).exists()]
            check('  with the binary the config names', not wrong, wrong)
        if len(out) == len(cases):
            i2c = bundles(out['an I2C laptop'])
            check('the I2C laptop has VoodooI2C and what it stands on', [k for k in i2c if k in I2C_KEXTS] == I2C_KEXTS, i2c)
            keys = {'VoodooPS2Controller.kext', 'ECEnabler.kext', 'SMCBatteryManager.kext'}
            check('the MSI laptop has its keyboard, its battery and its EC', keys <= set(bundles(out['an MSI laptop'])),
                  keys - set(bundles(out['an MSI laptop'])))
            ryzen = bundles(out['an MSI Ryzen board'])
            check('the MSI Ryzen board has the kext that stops its panic', 'AppleMCEReporterDisabler.kext' in ryzen, ryzen)
            check('  and not Intel\'s sensors', 'SMCProcessor.kext' not in ryzen, ryzen)
            msi = bundles(out['an MSI Comet Lake board'])
            check('  and where the list is from, it is still the list', 'XHCI-unsupported.kext' in msi, msi)

        # which Mac it claims, asked of every platform
        for name, more, want in (
                ('a Ryzen board', dict(desk, cpu='AMD Ryzen 7 5800X 8-Core Processor', generation='ryzen-threadripper', cores=8), 'iMacPro1,1'),
                ('a Coffee Lake board', dict(desk, cpu='Intel(R) Core(TM) i7-8700K CPU @ 3.70GHz', generation='coffe-lake', cores=6), 'iMac19,1')):
            rc, said, asked = drive(machine(tmp, 'mac', **more), Path(tmp) / 'mac' / 'EFI', {'Which macOS': 'Tahoe'})
            check(f'{name} is told that {want} is not served Tahoe, and asked', 'is past that' in said and want in said
                  and any('Claim a Mac' in q for q, _, _ in asked), said[-300:])
        for row, want in (
                (dict(path='', platform='desktop', vendor='amd', cpu='ryzen-threadripper', chipset=None, oem=None, variant=None, cores=8), 'iMacPro1,1'),
                (dict(path='', platform='desktop', vendor='intel', cpu='coffe-lake', chipset=None, oem=None, variant=None, cores=None), 'iMac19,1')):
            got = smbios.chain_identity(ocgen.layer_chain(row, Path('profiles')))
            check(f'  the identity of {row["cpu"]} is the one its build has', got == want, got)
        for e in ocgen.read_toml(Path('profiles/catalogue.toml'))['config']:
            row = {k: e.get(k) for k in ('platform', 'vendor', 'cpu', 'chipset', 'oem', 'variant', 'cores')}
            if not smbios.chain_identity(ocgen.layer_chain(dict(row, path=''), Path('profiles'))):
                check(f'every published config\'s identity can be read: {e["name"]}', False)
        rc, said, _ = drive(machine(tmp, 'old', **dict(desk, cpu='AMD Ryzen 7 5800X 8-Core Processor', generation='ryzen-threadripper', cores=8)),
                            Path(tmp) / 'old' / 'EFI', {'Which macOS': 'Yosemite'})
        check('a macOS older than the machine runs is said to be, before it is built', 'is older than this machine runs' in said, said[-200:])
        rc, said, _ = drive(machine(tmp, 'fits'), Path(tmp) / 'fits' / 'EFI', {'Which macOS': 'Ventura'})
        check('  and one it runs is not', 'is older than this machine runs' not in said)

        # graphics
        first = igpu.candidates('ice-lake', True)[0]['value']
        check('an Ice Lake laptop starts with the framebuffer WhateverGreen gives, not the simulator\'s',
              first == '0x8A520000', first)
        for gen, laptop, want in (('kaby-lake', True, '0x591B0000'), ('ivy-bridge', True, '0x01660004'),
                                  ('coffe-lake', False, '0x3E9B0007')):
            got = igpu.candidates(gen, laptop)[0]['value']
            check(f'  and {gen} with what Dortania gives, as it did', got.lower() == want.lower(), got)
        rc, said, asked = drive('tools/fixtures/whiskey-lake.json', Path(tmp) / 'wl' / 'EFI',
                                {'Which macOS': 'Ventura', 'Fake the device-id': 'a53e0000'})
        q = next((x for x in asked if 'Fake the device-id' in x[0]), None)
        check('whether to fake the device-id is asked, and not answered for the person',
              q and q[1] is False, asked)
        props = made(Path(tmp) / 'wl' / 'EFI')['DeviceProperties']['Add'].get(igpu.IGPU_PATH, {})
        check('  and a yes is in the EFI', bytes(props.get('device-id', b'')).hex() == 'a53e0000', props)

        # a port map
        umap = Path(tmp) / 'UTBMap.kext' / 'Contents'
        umap.mkdir(parents=True)
        (umap / 'Info.plist').write_bytes(pl.dumps({'CFBundleIdentifier': 'com.dhinakg.USBToolBox.map'}))
        native = Path(tmp) / 'USBMap.kext' / 'Contents'
        native.mkdir(parents=True)
        (native / 'Info.plist').write_bytes(pl.dumps({'CFBundleIdentifier': 'com.corpnewt.USBMap'}))
        amd = machine(tmp, 'amd', **dict(desk, cpu='AMD Ryzen 7 5800X 8-Core Processor', generation='ryzen-threadripper', cores=8))
        for what, rep_, kext, has, lacks in (
                ('a UTBMap on an AMD board', amd, umap, ['USBToolBox.kext', 'UTBMap.kext'], ['UTBDefault.kext']),
                ('a UTBMap on a laptop', machine(tmp, 'lap'), umap, ['USBToolBox.kext', 'UTBMap.kext'], ['UTBDefault.kext']),
                ('a native map on a laptop', machine(tmp, 'lap2'), native, ['USBMap.kext'], ['UTBDefault.kext', 'USBToolBox.kext'])):
            efi = Path(tmp) / what.replace(' ', '-') / 'EFI'
            rc, said, _ = drive(rep_, efi, {'Which macOS': 'Ventura'}, ['--usb-map', str(kext.parent)])
            got = bundles(made(efi)) if (efi / 'OC/config.plist').exists() else []
            check(f'{what} comes with what it needs, and not with what it replaces',
                  all(k in got for k in has) and not any(k in got for k in lacks) and len(got) == len(set(got)), (rc, got, said[-200:]))
            check('  after it, and on the disk', got.index(has[-1]) >= got.index(has[0])
                  and all((efi / 'OC/Kexts' / k).exists() for k in has), got)

        # tools that are there and cannot start, and ones that say nothing
        was = ocgen.vendored_tool
        import contextlib
        import io
        dead = Path(tmp) / 'dead'
        dead.write_text('')
        dead.chmod(0o644)
        silent = Path(tmp) / 'silent'
        silent.write_text('#!/bin/sh\n')
        silent.chmod(0o755)
        for what, tool in (('cannot be started', dead), ('says nothing', silent), ('is not here', None)):
            if os.name == 'nt' and tool is not None:
                continue
            efi = Path(tmp) / f'tool-{what[:4].strip()}' / 'EFI'
            said = io.StringIO()
            ocgen.vendored_tool = lambda *_a, **_k: tool
            try:
                with contextlib.redirect_stdout(said):
                    rc = build.main(['--platform', 'laptop', '--cpu', 'kaby-lake', '--out', str(efi)])
            finally:
                ocgen.vendored_tool = was
            generic = made(efi)['PlatformInfo']['Generic'] if (efi / 'OC/config.plist').exists() else {}
            check(f'a tool that {what} ends in an EFI with every key OpenCore needs',
                  rc == 0 and generic.get('MLB') and generic.get('SystemSerialNumber'), (rc, said.getvalue()[-200:]))
            check('  and it is not called clean', 'ocvalidate   clean' not in said.getvalue(), said.getvalue()[-200:])

        # a report that is not whole
        bad = 0
        for key in list(base):
            for value in (None, 3, 'text', [None], [{}], {'a': None}):
                try:
                    hw, why = detect.read_report(machine(tmp, 'bad', **{key: value}))
                    if hw:
                        summary.document(hw)
                except Exception as exc:                # noqa: BLE001
                    bad += 1
                    check(f'a report with {key} = {value!r} is read or refused', False, f'{type(exc).__name__}: {exc}')
        check('a report with any part of it missing or wrong is read or refused, and nothing crashes', not bad, bad)

    # two network cards, and one is only a community driver's
    two = dict(base, pci_ids=['10ec:8168', '8086:125c'], usb_ids=[], device_names={})
    got = [(r['verdict'], r['ids']) for r in summary.network_rows(two) if r['part'] == 'Ethernet']
    check('a second network card a community driver takes has a row beside the first',
          got == [(summary.SUPPORTED, ['10ec:8168']), (summary.THIRD_PARTY, ['8086:125c'])], got)
    only = {'cpu': '12th Gen Intel(R) Core(TM) i7-12700', 'generation': 'alder-lake', 'laptop': False, 'cores': 12,
            'gpu_devices': [{'name': 'Intel(R) UHD Graphics 770', 'id': '8086:4680'}], 'pci_ids': ['8086:4680']}
    advice = summary.graphics_advice(only)
    check('graphics that only a community driver runs are said to have none of Apple\'s',
          advice and 'no driver of its own' in advice['text'] and 'WhateverXe' in advice['text'], advice)
    text = summary.render(only)
    text = text if isinstance(text, str) else '\n'.join(text)
    check('  and nothing says that nothing here is unsupported', 'Nothing here is known to be unsupported' not in text)
    rx = gpu.third_party_line({'name': 'RX 9070', 'id': '1002:7550'})
    check('the one graphics driver the builder offers is not said to go in no EFI', rx and 'offered when the EFI is built' in rx, rx)
    arc = gpu.third_party_line({'name': 'Arc B580', 'id': '8086:e20b'})
    check('  and one it does not offer is', arc and 'Nothing for it goes in this EFI' in arc, arc)

    # no card that anything drives
    for what, ids, names in (('a MediaTek', ['14c3:7925'], {}), ('a Qualcomm', ['168c:003e'], {}), ('a Realtek', ['10ec:b822'], {})):
        hw = dict(base, pci_ids=[i for i in base['pci_ids'] if i not in ('14e4:43a3', '10ec:8168')] + ids, usb_ids=[])
        verdict, said = recovery.carries(hw)
        check(f'a machine whose only network card is {what} nothing drives is sent the way that needs none',
              verdict == 'no', (verdict, said))
    hw = dict(base, pci_ids=[], usb_ids=[])
    check('  and one whose devices were not read is not', recovery.carries(hw)[0] == 'unknown', recovery.carries(hw))
    check('  and a driven one still downloads', recovery.carries(base)[0] in ('ready', 'cable'), recovery.carries(base))

    # the embedded controller of a laptop is its battery and its keys
    import acpi
    iasl = acpi.available() and next(iter(Path('vendor/tools/iasl').glob(
        f'{"macos" if sys.platform == "darwin" else "linux" if sys.platform.startswith("linux") else "windows"}/iasl*')), None)
    if not iasl:
        print('  --    no ACPI compiler for this system, so the embedded controller is tried on the others')
        return
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / 't' / 'DSDT.dsl'
        src.parent.mkdir()
        src.write_text("""DefinitionBlock ("", "DSDT", 2, "TEST", "LAPTOP", 1)
{
  Scope (\\_SB) { Device (PCI0) { Name (_HID, EisaId ("PNP0A08")) Name (_ADR, Zero)
    Device (LPCB) { Name (_ADR, 0x001F0000)
      Device (EC) { Name (_HID, EisaId ("PNP0C09")) Name (_GPE, 0x17)
        Name (_CRS, ResourceTemplate () { IO (Decode16, 0x62, 0x62, 0, 1) IO (Decode16, 0x66, 0x66, 0, 1) })
        Device (BAT0) { Name (_HID, EisaId ("PNP0C0A")) } } } }
    Processor (PR00, 1, 0x1810, 6) {} }
}
""", encoding='ascii')
        local = Path(tmp) / iasl.name
        shutil.copy2(iasl, local)
        local.chmod(0o755)
        r = subprocess.run([str(local), str(src)], capture_output=True, text=True, cwd=src.parent)
        aml = src.with_suffix('.aml')
        check('the laptop\'s tables compile', aml.exists(), r.stdout[-300:] + r.stderr[-200:])
        if not aml.exists():
            return
        src.unlink()
        import contextlib
        import io

        def ec(laptop):
            with contextlib.redirect_stdout(io.StringIO()):
                kw = {} if laptop is None else {'laptop': laptop}
                got, why = acpi.run(Path(tmp) / f'w{laptop}', tables=str(aml.parent), unattended=True, **kw)
            dsl = Path(got) / 'SSDT-EC.dsl' if got else None
            text = dsl.read_text() if dsl and dsl.exists() else ''
            patches = acpi.collect(got)[2] if got else []
            return 'Return (0)' in text, any(bytes(p['Find']) == b'EC__' and p.get('Enabled') for p in patches)
        check('a laptop\'s real embedded controller is neither turned off nor renamed', ec(True) == (False, False), ec(True))
        check('  nor when nobody said which it is', ec(None) == (False, False), ec(None))
        check('  and a desktop\'s is, as macOS needs', ec(False) == (True, True), ec(False))
        for plat, extra, want in (('a laptop', {}, False), ('a desktop', dict(desk, cpu='Intel(R) Core(TM) i7-8700K CPU @ 3.70GHz',
                                                                       generation='coffe-lake', cores=6), True)):
            rep_ = machine(tmp, 'ec', **extra)
            efi = Path(tmp) / plat.replace(' ', '-') / 'EFI'
            rc, said, _ = drive(rep_, efi, {'Which macOS': 'Ventura', 'Work out the SSDTs': 'yes', 'Open': 'no', 'menus': 'no'},
                                ['--acpi-tables', str(aml.parent)])
            c = made(efi) if (efi / 'OC/config.plist').exists() else {'ACPI': {'Patch': [], 'Add': []}}
            renamed = any(bytes(p['Find']) == b'EC__' and p.get('Enabled') for p in c['ACPI']['Patch'])
            check(f'  and the whole build knows {plat} from the other', rc == '0' and renamed is want, (rc, renamed, said[-300:]))



def what_the_builder_does_with_an_answer():
    """Answers, flags and failures, followed to where they end up.

    Breaking each of these passed every check there was: they looked for the
    flag, the option or the sentence in the source."""
    import contextlib
    import io
    import plistlib as pl
    import build
    import ocgen
    import recovery
    import setup as program
    import stick
    import offline

    base = json.loads(Path('tools/fixtures/thinkpad-e570.json').read_text(encoding='utf-8'))
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)

        def machine(name, **more):
            p = tmp / f'{name}.json'
            p.write_text(json.dumps(dict(base, **more)), encoding='utf-8')
            return p

        def made(name):
            return pl.loads((tmp / name / 'EFI/OC/config.plist').read_bytes())
        rtl = machine('rtl', pci_ids=['10ec:b852', '10ec:8168'], usb_ids=[])
        for answer, want in (('no', False), ('yes', True)):
            rc, said, asked = drive(rtl, tmp / answer / 'EFI', {'Which macOS': 'Tahoe', 'Add AirPort_RTW89': answer},
                                    DRIVE_COMMUNITY='1')
            check(f'a community driver that was answered {answer} is {"" if want else "not "}added',
                  ('APPLIED' in said and 'AirPort_RTW89' in said.split('APPLIED')[-1]) is want and rc == '0', said[-300:])
        check('  and the answer is asked for, with none ready', any('Add AirPort_RTW89' in q and d is None for q, _, d in asked), asked)
        rc, said, asked = drive(rtl, tmp / 'old' / 'EFI', {'Which macOS': 'Ventura'}, DRIVE_COMMUNITY='1')
        check('  and not where it says it is not for', not any('Add AirPort' in q for q, _, _ in asked) and 'not for this macOS' in said, said[-300:])

        path = 'PciRoot(0x0)/Pci(0x1F,0x6)'
        rc, said, _ = drive(machine('en0', en0={'builtin': False, 'path': path}), tmp / 'en0' / 'EFI', {'Which macOS': 'Ventura'})
        props = made('en0')['DeviceProperties']['Add'].get(path, {})
        check('en0 that is not built-in is made so in the EFI, and not only said to be', bytes(props.get('built-in', b'')) == b'\x01', props)
        rc, said, _ = drive(machine('en0ok', en0={'builtin': True}), tmp / 'en0ok' / 'EFI', {'Which macOS': 'Ventura'})
        check('  and one that is, is left', path not in made('en0ok')['DeviceProperties']['Add'])

        desk = dict(laptop=False, gpu_devices=[], pci_ids=[], usb_ids=[], acpi_ids=[], hda_ids=[], peripherals=[],
                    device_names={}, nvme=[], oem=None, oem_raw=None, ps2=False, generation='ryzen-threadripper')
        got = {}
        for cores in (6, 16):
            rc, said, _ = drive(machine(f'amd{cores}', **dict(desk, cpu='AMD Ryzen 5 5600X 6-Core Processor', cores=cores)),
                                tmp / f'amd{cores}' / 'EFI', {'Which macOS': 'Ventura'})
            got[cores] = {bytes(p['Replace'])[1] for p in made(f'amd{cores}')['Kernel']['Patch'] if 'cpuid_cores_per_package' in p['Comment'] and p['Enabled']}
        check('the core count a machine has is in the patches of its EFI', got == {6: {6}, 16: {16}}, got)

        rc, said, _ = drive(machine('fails'), tmp / 'fails' / 'EFI', {'Which macOS': 'Ventura'}, DRIVE_BREAK='build')
        check('a build that failed is not one that ended well', rc not in ('0', 'crashed') and 'Copy the' not in said, (rc, said[-200:]))

        # a config ocvalidate does not take
        was = ocgen.vendored_tool
        no = tmp / 'refuses.sh'
        no.write_text('#!/bin/sh\necho "OCS: Missing key X"\nexit 1\n')
        no.chmod(0o755)
        if os.name != 'nt':
            for name, tool, want in (('refused', no, 1), ('taken', None, 0)):
                said = io.StringIO()
                ocgen.vendored_tool = lambda what, *_a: (tool if tool else was(what)) if what == 'ocvalidate' else was(what)
                try:
                    with contextlib.redirect_stdout(said):
                        rc = build.main(['--platform', 'laptop', '--cpu', 'kaby-lake', '--out', str(tmp / name / 'EFI')])
                finally:
                    ocgen.vendored_tool = was
                check(f'a config that is {name} by ocvalidate ends {"badly" if want else "well"}', rc == want, (rc, said.getvalue()[-200:]))

        # what each flag hands on, and to what
        seen = []
        saved = (recovery.main, stick.main, offline.main, offline.listing, stick.holding, sys.argv)
        try:
            recovery.main = lambda argv=None: seen.append(('recovery', argv)) or 0
            stick.main = lambda argv=None: seen.append(('stick', argv)) or 0
            offline.main = lambda argv=None: seen.append(('offline', argv)) or 0
            offline.listing = lambda *a: {'macos': [{'name': 'Tahoe'}], 'complaint': ''}
            stick.holding = lambda volume, key: key == 'right'

            def call(*argv):
                seen.clear()
                sys.argv = ['setup.py', *argv]
                said = io.StringIO()
                with contextlib.redirect_stdout(said):
                    rc = program.main()
                return rc, said.getvalue(), list(seen)
            rc, _, ran = call('--recovery', 'sonoma', '--recovery-to', '/stick')
            check('a recovery goes to the drive that was chosen', ran == [('recovery', ['--macos', 'sonoma', '--out', '/stick'])], ran)
            rc, _, ran = call('--recovery', 'sonoma', '--recovery-to', '/stick', '--usb-key', 'right')
            check('  and onto a stick, written over', ran and ran[0][1][-1] == '--again', ran)
            rc, said, ran = call('--recovery', 'sonoma', '--recovery-to', '/stick', '--usb-key', 'wrong')
            check('  and not onto another stick than that', rc and not ran, (rc, ran))
            rc, _, ran = call('--usb-place', '/stick', '--usb-key', 'right', '--out', '/efi', '--recovery-from', '/rec')
            check('an EFI and a recovery are both handed to what copies them', ran == [('stick', ['--place', '/stick', '--efi', '/efi', '--key', 'right', '--recovery', '/rec'])], ran)
            rc, _, ran = call('--usb-prepare', 'disk4', '--usb-key', 'k', '--offline-layout')
            check('a disk is erased by name and key, in the layout that was asked for', ran == [('stick', ['--prepare', 'disk4', '--yes', '--key', 'k', '--offline'])], ran)
            rc, said, ran = call('--offline-list')
            check('the list of whole installers is printed', json.loads(said)['macos'][0]['name'] == 'Tahoe', said)
            args = ('--usb-offline', 'tahoe', '--usb-fat', '/f', '--usb-exfat', '/e', '--out', '/efi', '--usb-key')
            rc, _, ran = call(*args, 'right')
            check('a whole installer goes on the two volumes that were chosen',
                  ran == [('offline', ['--macos', 'tahoe', '--fat', '/f', '--exfat', '/e', '--efi', '/efi'])], ran)
            rc, _, ran = call(*args, 'wrong')
            check('  and not on those of another stick', rc and not ran, (rc, ran))
        finally:
            recovery.main, stick.main, offline.main, offline.listing, stick.holding, sys.argv = saved

        # a reason is where a front end looks for one, and another machine's answer is not this one's
        (tmp / 'bad.json').write_text('{"not": "a report"}')
        r = subprocess.run([sys.executable, 'tools/setup.py', '--describe', '--machine', str(tmp / 'bad.json')], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        check('why a report was refused is on stderr', r.returncode and 'is not a hardware report' in r.stderr and not r.stdout.strip(), (r.stdout, r.stderr))
        r = subprocess.run([sys.executable, 'tools/setup.py', '--inventory', 'recovery', '--machine', str(tmp / 'bad.json')], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        doc = json.loads(r.stdout) if r.stdout.strip().startswith('{') else {}
        check('  and what it can download is not answered from the computer this runs on',
              doc.get('network') == 'unknown' and 'is not a hardware report' in doc.get('network_note', ''), r.stdout[:200])
        probe, saved = detect.probe, sys.argv
        try:
            detect.probe = lambda: dict(base)        # the computer it runs on, a machine that bounds macOS
            sys.argv = ['setup.py', '--inventory', 'recovery', '--machine', str(tmp / 'bad.json')]
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                program.main()
        finally:
            detect.probe, sys.argv = probe, saved
        doc = json.loads(said.getvalue())
        check('  nor which macOS it runs', doc['choices'] and all(c.get('fits') is None for c in doc['choices']),
              [c.get('fits') for c in doc['choices']][:4])



def haswell_cursor_patch():
    """Dortania's Haswell laptop page adds a 9 MB cursor "because of some glitches".

    The profiles carried only the placeholder framebuffer id; issue #106 is a
    Haswell laptop with horizontal lines in the installer."""
    igpu = ocgen.read_toml('profiles/cpu/laptop/haswell.toml')['DeviceProperties']['Add'][
        'PciRoot(0x0)/Pci(0x2,0x0)']
    check('Haswell laptops get the cursor patch Dortania gives',
          igpu.get('framebuffer-patch-enable') == 'hex:01000000'
          and igpu.get('framebuffer-cursormem') == 'hex:00009000', igpu)
    check('  and keep the framebuffer id the builder fills in',
          'AAPL,ig-platform-id' in igpu)


def en0_and_iservices():
    """built-in on en0 only when macOS says it is not, and only on the right device.

    Dortania's order is check, then fix. OpCore-Simplify marks every network
    and storage controller built-in without checking; that is what this is not.
    The path comes from the registry, and anything that does not read cleanly
    declines with a reason rather than marking the wrong device."""
    import en0

    r = ocgen.read_toml('data/iservices.toml')
    check('the rule is pinned to a Dortania commit',
          re.fullmatch(r'[0-9a-f]{40}', r['commit']) and r['commit'] in r['source'])
    check('  and quotes the check before the fix',
          'check whether the device has a check mark under built-in' in r['check']
          and '`built-in` with type `Data` and value `01`' in r['fix'])

    def tree(*rows, builtin='No'):
        lines = []
        for depth, (name, cls) in enumerate(rows):
            lines.append('  ' * depth + f'+-o {name}  <class {cls}, id 0x1, registered>')
        pad = '  ' * len(rows)
        lines += [pad + '{', pad + '  "BSD Name" = "en0"',
                  pad + f'  "IOBuiltin" = {builtin}', pad + '}']
        return '\n'.join(lines)

    top = [('Root', 'IORegistryEntry'), ('iMac19,1', 'IOPlatformExpertDevice'),
           ('AppleACPIPlatformExpert', 'AppleACPIPlatformExpert'),
           ('PCI0@0', 'IOACPIPlatformDevice'), ('AppleACPIPCI', 'AppleACPIPCI')]
    onboard = tree(*top, ('GIGE@1F,6', 'IOPCIDevice'),
                   ('AppleIntelI210Ethernet', 'AppleIntelI210Ethernet'),
                   ('en0', 'IOEthernetInterface'))
    nodes = en0.chain(onboard)
    check('the chain is read from Root down to en0',
          [n for n, _, _ in nodes][-1] == 'en0' and nodes[-1][2]['IOBuiltin'] == 'No')
    path, why = en0.path_of(nodes, lambda name: 0 if name == 'PCI0' else None)
    check("onboard Intel ethernet lands where Dortania's example does",
          path == 'PciRoot(0x0)/Pci(0x1f,0x6)', (path, why))

    bridged = tree(*top, ('RP05@1C,4', 'IOPCIDevice'), ('IOPP', 'IOPCI2PCIBridge'),
                   ('ARPT@0', 'IOPCIDevice'), ('AirPort', 'AirPortBrcmNIC'),
                   ('en0', 'IOEthernetInterface'))
    path, _ = en0.path_of(en0.chain(bridged), lambda name: 0)
    check('a card behind a root port takes the port and then the card',
          path == 'PciRoot(0x0)/Pci(0x1c,0x4)/Pci(0x0,0x0)', path)

    usb = tree(*top, ('XHC@14', 'IOPCIDevice'), ('XHC@14000000', 'AppleUSBXHCISPT'),
               ('USB Ethernet@14100000', 'IOUSBHostDevice'),
               ('AppleUSBECM', 'AppleUSBECM'), ('en0', 'IOEthernetInterface'))
    path, why = en0.path_of(en0.chain(usb), lambda name: 0)
    check('a USB adapter declines instead of marking the USB controller',
          path is None and 'USB' in why, why)
    path, why = en0.path_of(nodes, lambda name: None)
    check('a root bridge with no _UID declines', path is None and '_UID' in why, why)
    arm = tree(('Root', 'IORegistryEntry'), ('J314sAP', 'IOPlatformExpertDevice'),
               ('apcie@90000000', 'AppleARMIODevice'), ('wlan@0', 'IOPCIDevice'),
               ('en0', 'IOSkywalkLegacyEthernetInterface'))
    path, why = en0.path_of(en0.chain(arm), lambda name: 0)
    check('no ACPI root means no PciRoot, not a made-up one', path is None, why)
    check('the _UID is read as ioreg prints it',
          en0._uid_from('  "_UID" = "0"') == 0 and en0._uid_from('"_UID" = "1"') == 1
          and en0._uid_from('"name" = <"PNP0A08">') is None)

    def ioreg(text, uid='"_UID" = "0"'):
        return lambda cmd: text if '-t' in cmd else uid
    state = en0.read(run=ioreg(onboard))
    check('read: not built-in, with the path',
          state == {'builtin': False, 'path': 'PciRoot(0x0)/Pci(0x1f,0x6)', 'why': None}, state)
    check('read: built-in says so and looks no further',
          en0.read(run=ioreg(tree(*top, ('GIGE@1F,6', 'IOPCIDevice'),
                                  ('en0', 'IOEthernetInterface'), builtin='Yes')))
          == {'builtin': True, 'path': None, 'why': None})
    check('read: no en0 at all is None, which is not "not built-in"',
          en0.read(run=lambda cmd: '') is None)

    lines, props = en0.advice(state)
    check('advice puts built-in = 01 on that path and nowhere else',
          props == {'PciRoot(0x0)/Pci(0x1f,0x6)': {'built-in': 'hex:01'}}, props)
    check('  and quotes the guide', any(r['fix'] in x for x in lines), lines)
    lines, props = en0.advice(en0.read(run=ioreg(usb)))
    check('a declined path writes nothing and says where the steps are',
          props == {} and any(r['page'] in x for x in lines), lines)
    check('built-in, or no reading, is silent',
          en0.advice({'builtin': True, 'path': None, 'why': None}) == ([], {})
          and en0.advice(None) == ([], {}))
    src = Path('tools/setup.py').read_text(encoding='utf-8')
    check('setup only acts on a report that carries en0',
          "en0.advice(hw.get('en0'))" in src)
    check('detect records it only on macOS',
          "out['en0'] = en0.read(" in Path('tools/detect.py').read_text(encoding='utf-8')
          .split('def _macos():', 1)[1].split('\ndef ', 1)[0])


def unplugged_with_its_questions_answered():
    """install.sh, driving the real UnPlugged.command to its last question.

    The script at the pinned commit, its four paths pointed at a folder that
    stands in for /Volumes, and "n" at its own confirmation: what it would do
    is printed and nothing is done. Without the network it is not fetched, and
    the run says so rather than passing."""
    import unplugged
    import offline
    with tempfile.TemporaryDirectory() as tmp:
        got, complaint = unplugged.fetch(Path(tmp) / 'fetched')
        if complaint:
            check('UnPlugged.command could not be fetched, so install.sh was not run against it',
                  True, complaint)
            return
        real = got.read_text()
        swaps = {'cd /Volumes/;': 'cd "{V}/";',
                 'selected_disk="/Volumes/$drive"': 'selected_disk="{V}/$drive"',
                 'find / -name "Install*.app"': 'find "{R}" -name "Install*.app"',
                 'cat /usr/sbin/pkgutil': 'cat "{P}"'}
        check('the four places UnPlugged reads the machine are where install.sh reads it too',
              all(k in real for k in swaps))
        for want, extra, vols, pick, step in (
                ('extract', ['BaseSystem.dmg'], ['OPENCORE', 'macOS Base System', 'Macintosh HD'],
                 '', '- Mount BaseSystem.dmg'),
                ('expand', [], ['OPENCORE', 'Macintosh HD', 'Other Disk'],
                 '1\n', '- Expand InstallAssistant.pkg')):
            t = Path(tmp) / want
            V, R = t / 'Volumes', t / 'root'
            stick = V / 'UNPLUGGED'
            for v in vols + ['UNPLUGGED']:
                (V / v).mkdir(parents=True)
            (R / 'Install macOS Monterey.app').mkdir(parents=True)
            P = t / 'pkgutil'
            P.write_text('--expand-full\n')
            for name in ['InstallAssistant.pkg'] + extra:
                (stick / name).write_bytes(b'')
            patched = real
            for k, v in swaps.items():
                patched = patched.replace(k, v.format(V=V, R=R, P=P))
            (stick / 'UnPlugged.command').write_text(patched)
            unplugged.write_installer(stick, offline.plan(
                {'name': 'Sonoma' if want == 'extract' else 'Ventura',
                 'version': '14.8.9' if want == 'extract' else '13.7.8',
                 'major': '14' if want == 'extract' else '13'}))
            env = dict(os.environ, UNPLUGGED_VOLUMES=str(V), UNPLUGGED_ROOT=str(R),
                       UNPLUGGED_PKGUTIL=str(P), UNPLUGGED_FINAL='n', TERM='dumb')
            r = subprocess.run(['bash', str(stick / 'install.sh')], input=pick + 'y\n',
                               env=env, capture_output=True, text=True, timeout=60)
            said = r.stdout
            check(f'{want}: UnPlugged is answered to its own summary, and stops there on "n"',
                  r.returncode == 0 and 'Task Summary:' in said, said[-600:])
            check(f'  the way that stick is for: "{step}"', step in said, said[-600:])
            check(f'  onto the volume that was picked, by name, wherever it lists',
                  f'{V}/Macintosh HD' in said, said[-600:])
            check('  copying, not symlinking, and the unreadable-package question answered',
                  'Copy files to' in said and 'Could not extract required info' in said)
        conf = (Path(tmp) / 'extract' / 'Volumes' / 'UNPLUGGED' / 'install.conf').read_text()
        check('install.conf says the macOS and the way', 'WANT="extract"' in conf
              and 'NAME="Sonoma"' in conf, conf)
    steps = ' '.join(offline.steps(offline.plan({'name': 'Sonoma', 'version': '14.8.9',
                                                  'major': '14'})))
    check('the steps the window shows are the one line', 'bash /Volumes/UNPLUGGED/install.sh' in steps,
          steps)


def a_stick_that_needs_no_network():
    """The whole installer on the stick, for corpnewt's UnPlugged.

    Recovery fetches macOS during the install, which a machine with no network
    driver cannot do. gibMacOS (MIT, vendored) fetches Apple's full installer;
    UnPlugged.command has no licence, so it is fetched from its author at a
    pinned commit and hash and never shipped from here."""
    import types
    import fullinstaller
    import offline
    import stick
    import unplugged

    pin = ocgen.read_toml('data/unplugged.toml')
    check('UnPlugged is pinned to a commit and a hash',
          re.fullmatch(r'[0-9a-f]{40}', pin['script']['commit'])
          and re.fullmatch(r'[0-9a-f]{64}', pin['script']['sha256']))
    check('  and its licence is written down as what it is: none stated',
          pin['script']['licence'] == 'none stated'
          and 'issues/17' in pin['script']['licence_asked'])
    shipped = run(['git', 'ls-files']).stdout.splitlines()
    check('  so the script itself is nowhere in this repository',
          not any(f.endswith('UnPlugged.command') for f in shipped))
    lock = ocgen.read_toml('vendor/tools.lock')['tool']
    check('gibMacOS is vendored, MIT, at a commit',
          lock.get('gibMacOS', {}).get('license') == 'MIT'
          and (Path('vendor/tools/gibMacOS') / 'LICENSE').exists())
    check('  without the disk tools and BOOTICE it carries upstream',
          not any(Path('vendor/tools/gibMacOS').rglob('BOOTICE*'))
          and not (Path('vendor/tools/gibMacOS') / 'Scripts' / 'disk.py').exists())

    good = b'#!/bin/bash\n'
    import hashlib
    with tempfile.TemporaryDirectory() as tmp:
        real = pin['script']['sha256']
        try:
            unplugged.pin = lambda: dict(pin['script'], sha256=hashlib.sha256(good).hexdigest())
            path, why = unplugged.fetch(tmp, get=lambda url: good)
            check('the script is written when it is the file that was checked',
                  path and path.read_bytes() == good and why is None, why)
            path, why = unplugged.fetch(Path(tmp) / 'b', get=lambda url: good + b'x')
            check('  and refused, with nothing written, when it is not',
                  path is None and 'not the file' in why
                  and not (Path(tmp) / 'b' / 'UnPlugged.command').exists(), why)
        finally:
            unplugged.pin = lambda: ocgen.read_toml(unplugged.TABLE)['script']
        check('  the address names the commit, not a branch',
              real and pin['script']['commit'] in unplugged.url())

    # what the catalog offers: Intel only, the newest build of each
    def prod(v, build, ids=('VMM-x86_64',)):
        return {'version': v, 'build': build, 'title': 'macOS', 'product': build,
                'device_ids': list(ids), 'packages': [{'URL': 'x/InstallAssistant.pkg',
                                                       'Size': 13_000_000_000}]}
    g = types.SimpleNamespace(version_names={'sequoia': '15', 'sonoma': '14',
                                             'tahoe': '26', 'catalina': '10.15'},
                              mac_prods=[prod('15.7.4', '24G4'), prod('15.8.3', '24H241'),
                                         prod('26.7.3', '25G342', ('J314sAP',)),
                                         prod('14.8.9', '23J631'),
                                         prod('10.15.7', '19H4', ()),
                                         prod('10.15.7', '19H15', ())])
    rows = fullinstaller.offered(g)
    check('every build an Intel Mac runs is offered, newest first',
          [r['build'] for r in rows] == ['24H241', '24G4', '23J631', '19H15', '19H4'],
          [r['build'] for r in rows])
    check('  an Apple silicon only build is not', '25G342' not in [r['build'] for r in rows])
    check('  and a pre-Big Sur one, which lists no models, is Intel',
          any(r['name'] == 'Catalina' for r in rows))
    check('  19H15 sorts after 19H4, as a number', rows[3]['build'] == '19H15')
    check('  the newest of each release is marked',
          [r['newest'] for r in rows] == [True, False, True, True, False])
    check('  with the size the packages add up to', rows[0]['size'] == 13_000_000_000)
    check('a build picks exactly one row, a name the newest of it',
          fullinstaller.find(rows, '24G4')['version'] == '15.7.4'
          and fullinstaller.find(rows, 'sequoia')['build'] == '24H241')
    # the download: no second process, and a partial file is said to resume
    seen = {}
    with tempfile.TemporaryDirectory() as tmp:
        part = Path(tmp) / 'InstallAssistant.pkg'
        part.write_bytes(b'x' * 1000)
        said = []
        def stream(url, file_path, *a, **k):
            seen.update(k)
            return file_path
        fake = types.SimpleNamespace(d=types.SimpleNamespace(stream_to_file=stream))
        fake.download_prod = lambda prod: fake.d.stream_to_file(
            'u/InstallAssistant.pkg', str(part), allow_resume=True)
        saved_progress = fullinstaller.recovery.Progress
        class Quiet(saved_progress):
            def say(self, text):
                said.append(text)
        fullinstaller.recovery.Progress = Quiet
        try:
            files, why = fullinstaller.fetch(fake, {'prod': {'packages': [
                {'URL': 'u/InstallAssistant.pkg', 'Size': 5000}]}}, tmp, every=60)
        finally:
            fullinstaller.recovery.Progress = saved_progress
        check('the installer downloads with no second process for its progress bar',
              seen.get('progress') is False and seen.get('allow_resume') is True, seen)
        check('  and the tool gets its own downloader back afterwards',
              fake.d.stream_to_file is stream)
        check('  a partial file is said to resume, with how far it had got',
              any('resuming at 1.0 KB' in s or 'resuming at 0.0 MB' in s for s in said), said)
    src = Path('tools/fullinstaller.py').read_text(encoding='utf-8')
    check('  nothing here starts a process of its own for it',
          'multiprocessing' not in src.split('class Watch', 1)[1].split('def fetch', 1)[0]
          .replace('second *process*', ''))
    # Apple's integrity data: a CNKL chunklist per package, checked chunk by
    # chunk, and a bad chunk fetched again on its own
    import hashlib as _h
    import struct as _s
    blob = bytes(range(256)) * 160                     # 40 KB, four 10 KB chunks
    sizes = [10240] * 4
    body = _s.pack('<4sIBBBxQQQ', b'CNKL', 0x24, 1, 1, 2, 4, 0x24, 0x24 + 36 * 4)
    for i, n in enumerate(sizes):
        body += _s.pack('<I32s', n, _h.sha256(blob[i * n:(i + 1) * n]).digest())
    cnkl = body + _h.sha256(body).digest()
    check('Apple\'s integrity data reads as a chunklist',
          [n for n, _ in fullinstaller.chunks(cnkl)] == sizes)
    try:
        fullinstaller.chunks(cnkl[:-1] + bytes([cnkl[-1] ^ 1]))
        tampered = False
    except ValueError:
        tampered = True
    check('  and one that does not match its own digest is refused', tampered)
    with tempfile.TemporaryDirectory() as tmp:
        pkg = Path(tmp) / 'InstallAssistant.pkg'
        damaged = bytearray(blob)
        damaged[15000] ^= 0xFF                         # inside the second chunk
        pkg.write_bytes(bytes(damaged))
        fetched = []
        def get(url, headers=None):
            if url.endswith('.integrityDataV1'):
                return cnkl
            lo, hi = (int(x) for x in headers['Range'][6:].split('-'))
            fetched.append((lo, hi))
            return blob[lo:hi + 1]
        row = {'prod': {'packages': [{'URL': 'u/InstallAssistant.pkg', 'Size': len(blob),
                                      'IntegrityDataURL': 'u/InstallAssistant.pkg.integrityDataV1',
                                      'IntegrityDataSize': len(cnkl)}]}}
        check('a damaged chunk is found',
              [i for i, _, _ in fullinstaller.bad_chunks(pkg, fullinstaller.chunks(cnkl))] == [1])
        why = fullinstaller.check(row, tmp, say=lambda *_: None, get=get)
        check('  and only that chunk is fetched again, after which it all matches',
              why is None and fetched == [(10240, 20479)] and pkg.read_bytes() == blob,
              (why, fetched))
        pkg.write_bytes(blob[:25000])                  # cut short
        fetched.clear()
        why = fullinstaller.check(row, tmp, say=lambda *_: None, get=get)
        check('  a file cut short is finished the same way',
              why is None and pkg.read_bytes() == blob, (why, fetched))
        row2 = {'prod': {'packages': [{'URL': 'u/InstallAssistant.pkg', 'Size': len(blob),
                                       'Digest': _h.sha1(b'other').hexdigest()}]}}
        check('without integrity data the catalog\'s SHA-1 is checked instead',
              'digest' in (fullinstaller.check(row2, tmp, say=lambda *_: None) or ''))
    check('the offline stick checks the installer once it has it',
          'fullinstaller.check(row, exfat' in Path('tools/offline.py').read_text(encoding='utf-8'))

    with tempfile.TemporaryDirectory() as tmp:
        check('a recovery that is not there is not intact', not offline.intact(tmp))
        (Path(tmp) / 'BaseSystem.dmg').write_bytes(b'x')
        (Path(tmp) / 'BaseSystem.chunklist').write_bytes(b'not a chunklist')
        check('  nor is one that fails its chunklist', not offline.intact(tmp))

    old = offline.plan({'name': 'Catalina', 'major': '10.15', 'version': '10.15.7', 'size': 1})
    check('High Sierra to Catalina take the recovery from their own package',
          old['recovery_from_package'] and not old['basesystem_on_exfat'], old)

    later = offline.plan({'name': 'Sequoia', 'major': '15', 'version': '15.8.3', 'size': 1})
    check('Sonoma and later boot Monterey\'s recovery, as UnPlugged says',
          later['boot_recovery'] == 'Monterey' and later['basesystem_on_exfat'], later)
    same = offline.plan({'name': 'Ventura', 'major': '13', 'version': '13.7.8', 'size': 1})
    check('  and earlier ones boot their own', same['boot_recovery'] == 'Ventura'
          and not same['basesystem_on_exfat'], same)
    said = ' '.join(offline.steps(later))
    check('the recovery steps name the script and the approach for that macOS',
          'install.sh' in said and 'BaseSystem.dmg' in said
          and 'GUID' in said and 'leave terminal open' in said.lower(), said)

    # putting it together, with every download stood in for
    calls = []
    saved = (offline.unplugged.fetch, offline.recovery.find, offline.recovery.fetch,
             offline.fullinstaller.fetch, offline.check_room)
    try:
        offline.unplugged.fetch = lambda into: (calls.append(('unplugged', Path(into).name))
                                                or (Path(into) / 'UnPlugged.command', None))
        offline.recovery.find = lambda name: {'name': name}
        def rec(choice, into):
            calls.append(('recovery', choice['name']))
            folder = Path(into) / offline.recovery.FOLDER
            folder.mkdir(parents=True, exist_ok=True)
            (folder / 'BaseSystem.dmg').write_text(choice['name'])
            return [folder / 'BaseSystem.dmg'], None
        offline.recovery.fetch = rec
        offline.fullinstaller.fetch = lambda g, row, into: (calls.append(('full', Path(into).name)) or ([], None))
        offline.check_room = lambda exfat, row: None
        with tempfile.TemporaryDirectory() as tmp:
            fat, big = Path(tmp) / 'OPENCORE', Path(tmp) / 'UNPLUGGED'
            fat.mkdir(); big.mkdir()
            row = {'name': 'Sequoia', 'major': '15', 'version': '15.8.3', 'size': 1,
                   'build': '24H241', 'prod': {}}
            _, why = offline.build(row, fat, big, g=object(), say=lambda *_: None)
            check('an offline stick is put together without complaint', why is None, why)
            check('  UnPlugged goes on the ExFAT side', ('unplugged', 'UNPLUGGED') in calls, calls)
            check('  Monterey\'s recovery on the FAT32 side',
                  (fat / offline.recovery.FOLDER / 'BaseSystem.dmg').read_text() == 'Monterey')
            check('  Sequoia\'s BaseSystem beside the installer, at the root',
                  (big / 'BaseSystem.dmg').read_text() == 'Sequoia')
            check('  and the installer on the ExFAT side', ('full', 'UNPLUGGED') in calls, calls)

            # the same stick again, for another macOS: Apple's chunklist says an
            # image is Apple's, and not whose it is
            seen = offline.recovery._load
            offline.recovery._load = lambda _t: type('T', (), {'verify_image': staticmethod(lambda *_a: True)})
            try:
                for f in (fat / offline.recovery.FOLDER, big):
                    (f / 'BaseSystem.chunklist').write_text('list')
                calls.clear()
                offline.intact = offline.recovery.intact
                _, why = offline.build(row, fat, big, g=object(), say=lambda *_: None)
                check('  a second go fetches neither recovery again', not why
                      and not [c for c in calls if c[0] == 'recovery'], (why, calls))
                (fat / offline.recovery.FOLDER / offline.recovery.WHICH).write_text('Ventura')
                (big / offline.recovery.WHICH).write_text('Sonoma')
                (big / 'BaseSystem.dmg').write_text('Sonoma')
                calls.clear()
                _, why = offline.build(row, fat, big, g=object(), say=lambda *_: None)
                check('  and a stick that was another macOS gets this one\'s recovery and BaseSystem',
                      not why and calls.count(('recovery', 'Monterey')) == 1
                      and (big / 'BaseSystem.dmg').read_text() == 'Sequoia', (why, calls))
                for f in (fat / offline.recovery.FOLDER, big):
                    (f / offline.recovery.WHICH).unlink()
                calls.clear()
                offline.build(row, fat, big, g=object(), say=lambda *_: None)
                check('  and one that does not say what it is, is not taken to be it',
                      len([c for c in calls if c[0] == 'recovery']) == 2, calls)
            finally:
                offline.recovery._load = seen

            # Catalina: the package brings its own BaseSystem, and that is the recovery
            calls.clear()
            def full(g, row, into):
                calls.append(('full', Path(into).name))
                (Path(into) / 'BaseSystem.dmg').write_text('catalina')
                (Path(into) / 'BaseSystem.chunklist').write_text('list')
                return [], None
            offline.fullinstaller.fetch = full
            fat2, big2 = Path(tmp) / 'F2', Path(tmp) / 'B2'
            fat2.mkdir(); big2.mkdir()
            old_row = {'name': 'Catalina', 'major': '10.15', 'version': '10.15.7',
                       'size': 1, 'build': '19H15', 'prod': {}}
            _, why = offline.build(old_row, fat2, big2, g=object(), say=lambda *_: None)
            check('Catalina goes on without asking macrecovery for anything',
                  why is None and not any(c[0] == 'recovery' for c in calls), (why, calls))
            check('  its own BaseSystem and chunklist become the recovery',
                  (fat2 / offline.recovery.FOLDER / 'BaseSystem.dmg').read_text() == 'catalina'
                  and (fat2 / offline.recovery.FOLDER / 'BaseSystem.chunklist').exists())
    finally:
        (offline.unplugged.fetch, offline.recovery.find, offline.recovery.fetch,
         offline.fullinstaller.fetch, offline.check_room) = saved

    # "press it again, it carries on": with most of it there, it has to
    with tempfile.TemporaryDirectory() as tmp:
        GB = 10 ** 9
        part = {'size': 18 * GB, 'prod': {'packages': [{'URL': 'https://x/InstallAssistant.pkg', 'Size': 18 * GB}]}}
        usage = offline.shutil.disk_usage
        try:
            offline.shutil.disk_usage = lambda _p: type('U', (), {'free': 14 * GB})
            check('an installer that does not fit is refused', offline.check_room(tmp, part))
            with open(Path(tmp) / 'InstallAssistant.pkg', 'wb') as fh:
                fh.truncate(12 * GB)
            check('  and one that has 12 of its 18 GB there goes on',
                  offline.check_room(tmp, part) is None, offline.check_room(tmp, part))
            with open(Path(tmp) / 'InstallAssistant.pkg', 'wb') as fh:
                fh.truncate(30 * GB)
            offline.shutil.disk_usage = lambda _p: type('U', (), {'free': 5 * GB})
            part['size'] += 6 * GB
            part['prod']['packages'].append({'URL': 'https://x/Second.pkg', 'Size': 6 * GB})
            check('  and a file longer than it should be is no part of the next one',
                  offline.check_room(tmp, part))
        finally:
            offline.shutil.disk_usage = usage

    # the stick
    both = stick.offline_volumes({'volumes': [
        {'fs': 'msdos', 'mount': '/Volumes/OPENCORE', 'free': 9e8, 'bytes': 10 ** 9},
        {'name': 'UNPLUGGED', 'fs': 'exfat', 'mount': '/Volumes/UNPLUGGED', 'free': 3e10}]})
    check('a stick with both partitions mounted is found ready',
          both[:2] == ('/Volumes/OPENCORE', '/Volumes/UNPLUGGED'), both)
    one = stick.offline_volumes({'volumes': [{'fs': 'msdos', 'mount': '/x', 'free': 1}]})
    check('  and one without ExFAT says what is missing',
          one[1] is None and 'ExFAT' in one[2], one)
    src = Path('tools/stick.py').read_text(encoding='utf-8')
    check('the ExFAT cluster stays under the 1024 KB macOS mounts',
          'unit=128K' in src and '-c 128K' in src)
    check('  and macOS partitions it in one diskutil call',
          "'partitionDisk'" in src and "'ExFAT'" in src)
    engine = Path('tools/setup.py').read_text(encoding='utf-8')
    check('the engine lists, erases and fills an offline stick',
          all(f in engine for f in ('--offline-list', '--usb-offline', '--offline-layout')))
    pane = (Path('gui/Views/StickView.axaml.cs').read_text(encoding='utf-8')
            + Path('gui/Views/MediaView.axaml.cs').read_text(encoding='utf-8'))
    check('and the USB stick pane drives all three',
          all(f in pane for f in ('"--usb-offline"', '"--offline-layout"', 'Inventory.Offline')))


def the_community_registry():
    """Drivers and add-ons nobody here wrote: one registry, read from source.

    A device's ids come from its kext's own Info.plist where the kext names
    them, or from the project's own table where it does not; every sentence is
    the project's, at a recorded commit; nothing in it is in an EFI unasked."""
    import community
    import summary

    rows = community.projects()
    by = {p['name']: p for p in rows}
    check('the seven projects from the forum are recorded',
          {'AirPort_RTW89', 'RTLAirLink', 'BroadTek', 'IntelSpeedShiftEPP',
           'IntelHybridCores', 'MeowXE3', 'AMDRadeonRDNA4'} <= set(by), sorted(by))
    check('  and the old GPU drivers and Ethernet candidates moved in with them',
          {'intel-gpu-macos-driver', 'NullMoth NVIDIA driver', 'AppleIGC'} <= set(by)
          and not Path('data/gpudriver.toml').exists()
          and not Path('data/candidates.toml').exists())
    for p in rows:
        check(f"{p['name']} has a stage it can be in",
              p.get('stage') in ('watching', 'experimental', 'recommended', 'vendored'))
        if p.get('sha256'):
            check(f"  its release is pinned by hash", re.fullmatch(r'[0-9a-f]{64}', p['sha256']))
        if p.get('ids'):
            check(f"  and every id it names is vendor:device",
                  all(re.fullmatch(r'[0-9a-f]{4}:[0-9a-f]{4}', i) for i in p['ids']))
    check('no experimental project ships in the EFI',
          not any(p['stage'] == 'experimental' and Path('EFI/OC/Kexts', p['name'] + '.kext').exists()
                  for p in rows))
    check('a project with no release is only watched',
          by['IntelHybridCores']['stage'] == 'watching')

    # matching: a Realtek card finds both its drivers, an add-on its requirement
    found = community.devices_for(['10ec:b852'])
    check('an RTL8852BE finds AirPort_RTW89 and RTLAirLink, both',
          {p['name'] for p, _, _ in found} == {'AirPort_RTW89', 'RTLAirLink'}, found)
    check('a card nothing names finds nothing', community.devices_for(['10ec:8168']) == [])
    named = community.features_for({'cpu': '12th Gen Intel(R) Core(TM) i5-12450HX',
                                    'generation': 'alder-lake'})
    check('the processor a CPU add-on names is told about it',
          [p['name'] for p in named] == ['IntelSpeedShiftEPP'], [p['name'] for p in named])
    other = community.features_for({'cpu': '13th Gen Intel(R) Core(TM) i7-13700K',
                                    'generation': 'raptor-lake'})
    check('  and another of the same generation is not: the project named one CPU',
          other == [], [p['name'] for p in other])
    check('  and a Kaby Lake one is not', community.features_for({'generation': 'kaby-lake'}) == [])
    check('Realtek Bluetooth finds BroadTek',
          'BroadTek' in [p['name'] for p in community.features_for({'usb_ids': ['0bda:4853']})])

    # the Machine pane: beside the absence of a kext here, never instead of it
    import detect
    e570, _ = detect.read_report('tools/fixtures/thinkpad-e570.json')
    realtek = dict(e570, pci_ids=[i for i in e570['pci_ids'] if i != '14e4:43a3'] + ['10ec:b852'])
    wifi = [r for r in summary.network_rows(realtek) if r['part'] == 'Wi-Fi']
    check('a Realtek Wi-Fi card reads as a third-party driver, twice over',
          [r['verdict'] for r in wifi] == [summary.THIRD_PARTY] * 2, wifi)
    check('  and says it is offered and never added unasked, or that nothing here adds it',
          ['never added unasked' in r['detail'] for r in wifi] == [True, False]
          and 'nothing here adds it' in wifi[1]['detail'], [r['detail'] for r in wifi])
    check("  and the macOS range does not lean on it",
          summary.macos_range(realtek) == summary.macos_range(dict(realtek, pci_ids=[
              i for i in realtek['pci_ids'] if i != '10ec:b852'])))

    # keeping it current: only derived fields are written, a sentence never
    import json as _json
    p = dict(by['AMDRadeonRDNA4'])
    def get(url, accept=None):
        if url.endswith('/commits/HEAD'):
            return _json.dumps({'sha': 'a' * 40}).encode()
        if 'releases' in url:
            return _json.dumps([{'tag_name': 'v0.4.0', 'assets': []}]).encode()
        if 'api.github.com' in url:
            return _json.dumps({'license': {'spdx_id': 'BSD-3-Clause'}}).encode()
        return p['quote'].encode() + b' ' + p['macos'].encode()
    rows2, changed, left = community.refresh([p], get=get, say=lambda *_: None)
    check('a new release is recorded', rows2[0]['release'] == 'v0.4.0' and not left, left)
    def moved(url, accept=None):
        return b'something else' if 'raw.githubusercontent' in url else get(url)
    rows3, changed, left = community.refresh([dict(by['AMDRadeonRDNA4'])], get=moved,
                                             say=lambda *_: None)
    check('  and a changed sentence holds everything back for a person',
          left and rows3[0]['release'] == by['AMDRadeonRDNA4']['release'], left)
    # and what a person wrote beside a project stays: the weekly refresh once
    # serialised the table again and dropped every comment below its header
    text = community.TABLE.read_text(encoding='utf-8')
    said = community._comments(text)
    fresh = [dict(q) for q in rows]
    check('a refresh that moves nothing leaves the registry as it is, to the byte',
          community.rewritten(text, [dict(q) for q in rows]) == text)
    for q in fresh:
        if q.get('release'):
            q.update(release='v99', sha256='f' * 64, ids=['8086:0001'], archived=True)
    made = community.rewritten(text, fresh)
    check('a refresh keeps every comment, in the header and beside the projects',
          community._comments(made) == said
          and any('#' == line[0] for line in text.split('[[project]]', 1)[1].splitlines() if line))
    check('  and each stays above the line it is about',
          all(made.splitlines()[i + 1].split(' = ')[0] == line_after for i, line_after in (
              (made.splitlines().index(c), text.splitlines()[text.splitlines().index(c) + 1].split(' = ')[0])
              for c in said if said.count(c) == 1)))
    check('  and writes what moved, a field it did not have included',
          tomllib.loads(made)['project'] == fresh)
    changed_lines = sum(a != b for a, b in zip(
        text.splitlines(), community.rewritten(text, [dict(q, release='v99') if q['name'] == 'AppleIGC'
                                                      else dict(q) for q in rows]).splitlines()))
    check('  and touches only the line of the field that moved', changed_lines == 1, changed_lines)
    def refuses(body, to):
        try:
            community.rewritten(body, to)
        except (ValueError, KeyError):
            return True
        return False
    check('  and refuses a field it cannot place rather than write half of it',
          refuses(text, [dict(rows[0], recipe={'add': ['x']})] + [dict(q) for q in rows[1:]])
          and refuses(text, [dict(q) for q in rows[1:]]))
    src = Path('tools/community.py').read_text(encoding='utf-8')
    check('  and is the way the refresh writes', 'write_toml(TABLE' not in src
          and 'rewritten(TABLE.read_text' in src)
    # a project's own warning, where there is one, is on the screen with the rest
    warned = {q['name']: q['warning'] for q in community.document()['projects'] if q['warning']}
    check('RTLAirLink says only the RTL8852BE was verified, on its card',
          'RTL8852BE' in warned.get('RTLAirLink', '') and 'untested' in warned['RTLAirLink'], warned)
    check('  and every project with a warning has it there, without the page\'s marks',
          set(warned) == {q['name'] for q in rows if q.get('caveat') and q.get('quote')}
          and not any('**' in w or '`' in w for w in warned.values()), warned)
    rtl = [community.line(q, card) for q, card, _ in community.devices_for(['10ec:c852'])]
    check('  and an RTL8852CE, which it was not run on, is told so in the Machine pane',
          [('Its own warning' in text) for text in rtl] == [False, True], rtl)
    shown = [r['note'] for r in summary.rows(dict(
        realtek, pci_ids=[i for i in realtek['pci_ids'] if i != '10ec:b852'] + ['10ec:c852']))
        if r['part'] == 'Wi-Fi' and r['verdict'] == summary.THIRD_PARTY]
    check('  in the note, which is the part of a row the window draws',
          [('RTL8852BE' in n and 'Its own warning' in n) for n in shown] == [False, True], shown)
    check('  a project that gives no warning is given none',
          'warning' not in community.line(by['AirPort_RTW89']) and community.warning({'caveat': 'x'}) == '')
    pane = Path('gui/Views/DevicesView.axaml').read_text(encoding='utf-8')
    check('  and the card draws it', 'Text="{Binding Warning}"' in pane and 'IsVisible="{Binding HasWarning}"' in pane
          and '"warning"' in Path('gui/Engine/Inventory.cs').read_text(encoding='utf-8'))
    nvidia = dict(by['NullMoth NVIDIA driver'])
    def without(url, accept=None):
        if 'raw.githubusercontent' in url:
            return nvidia['quote'].encode()
        return get(url)
    _, _, left = community.refresh([nvidia], get=without, say=lambda *_: None)
    check('  and it is looked for on the page every week, listed as quoted or not',
          any('caveat' in what for _, what in left), left)

    # which release it may take by itself: what the weekly run of 2026-11-23 and
    # a run on the 30th picked, with the files those releases really carry
    def rel(tag, *names, pre=False):
        return {'tag_name': tag, 'prerelease': pre, 'draft': False,
                'assets': [{'name': n, 'browser_download_url': 'https://x/' + n} for n in names]}
    def took(p, *rels):
        what, r, a = community.newer(p, list(rels))
        return (r and r['tag_name'], a and a['name'], what or '')
    rdna = {'release': 'v0.4.0', 'asset': 'AMDRadeonRDNA4-0.4.0-RELEASE.zip'}
    base = rel('v0.4.0', 'AMDRadeonRDNA4-0.4.0-DEBUG.zip', 'AMDRadeonRDNA4-0.4.0-RELEASE.zip')
    got = took(rdna, rel('v0.5.0-test3', 'AMDRadeonRDNA4-0.5.0-test3.zip', pre=True), base)
    check('a trial build is never taken by itself, and is said', got[0] is None and 'trial' in got[2], got)
    got = took(rdna, rel('v0.5.0-rc1', 'AMDRadeonRDNA4-0.5.0-RELEASE.zip'), base)
    check('  nor one GitHub does not mark but its tag does', got[0] is None and 'trial' in got[2], got)
    got = took(rdna, rel('v0.6.0-test1', 'x.zip', pre=True),
               rel('v0.5.0', 'AMDRadeonRDNA4-0.5.0-DEBUG.zip', 'AMDRadeonRDNA4-0.5.0-RELEASE.zip'), base)
    check('  and a release under it is, with the build of the same kind',
          got[:2] == ('v0.5.0', 'AMDRadeonRDNA4-0.5.0-RELEASE.zip'), got)
    rtw = {'release': 'v0.7.0-BETA', 'asset': 'AirPort_RTW89-0.7.0.zip'}
    got = took(rtw, rel('v0.7.1-BETA', 'AirPort_RTW89-0.7.1-tools.zip', 'AirPort_RTW89-0.7.1.zip'),
               rel('v0.7.0-BETA'))
    check('  while a project whose every tag says BETA is followed as before',
          got[:2] == ('v0.7.1-BETA', 'AirPort_RTW89-0.7.1.zip'), got)
    s0ix = {'release': 'v0.5.8', 'asset': 'S0ixStandby-0.5.8-v0.5.7-1-g6c39519-Release.zip'}
    files = ('pmtel.zip', 'S0ixStandby-0.5.19-v0.5.18-1-ge9c15aa-Debug.zip',
             'S0ixStandby-0.5.19-v0.5.18-1-ge9c15aa-Release.zip', 'SSDT-LIDWAKE.aml')
    got = took(s0ix, rel('v0.5.19', *files), rel('v0.5.8'))
    check('the file taken is the recorded one at another version, not the first zip',
          got[1] == files[2], got)
    got = took(s0ix, rel('v0.5.19', 'pmtel.zip'), rel('v0.5.8'))
    check('  and a release without it is left for a person', got[0] is None and 'no file like' in got[2], got)
    airlink = {'release': 'v0.3.0', 'asset': 'RTLAirLink-v0.3.0-x86_64.zip'}
    got = took(airlink, rel('v0.4.0'), rel('v0.3.0'))
    check('  a release with no files at all too, never a new tag on an old file', got[0] is None, got)
    got = took({'release': '1.0', 'asset': 'A-1.0.1.zip'}, rel('1.1', 'A-1.1.0.zip', 'A-1.1.1.zip'), rel('1.0'))
    check('  and one with two that fit', got[0] is None and 'more than one' in got[2], got)
    fork = {'release': 'v2.7.88', 'macos': 'This fork supports macOS Tahoe 26.x (x86_64)',
            'asset': 'AirportItlwm-Sequoia-v2.7.88-RELEASE-a708554.zip'}
    files = ('AirportItlwm-Sequoia-v2.7.99-RELEASE-d614834.zip', 'AirportItlwm-Tahoe-v2.7.99-RELEASE-d614834.zip')
    got = took(fork, rel('v2.7.99', *files), rel('v2.7.88'))
    check("a file for a macOS the project's sentence does not name is left for a person",
          got[0] is None and 'does not name' in got[2], got)
    got = took(dict(fork, asset='AirportItlwm-Tahoe-v2.7.88-RELEASE-a708554.zip'),
               rel('v2.7.99', *files), rel('v2.7.88'))
    check('  and the one it names is taken', got[1] == files[1], got)
    got = took(fork, rel('v2.7.104', *files))
    check('a recorded release its project took down is said', got[0] is None and 'not in the list' in got[2], got)
    got = took({'release': 'v3.1'}, rel('v3.1'), rel('v2.8.1'))
    check('a fix to an older line is not taken for a newer release', got == (None, None, ''), got)
    import io as _io
    import plistlib as _pl
    import zipfile as _zip
    def kexts(**named):
        buf = _io.BytesIO()
        with _zip.ZipFile(buf, 'w') as z:
            for name, match in named.items():
                z.writestr(f'{name}.kext/Contents/Info.plist', _pl.dumps({'IOKitPersonalities': {'a': match}}))
        return buf.getvalue()
    wifi_kext = {'IOPCIPrimaryMatch': '0xb85210ec'}
    both = dict(by['RTLAirLink'], release='v1', asset='RTLAirLink-v1.0.0-x86_64.zip', ids=['10ec:b852'])
    def carrying(blob):
        def read(url, accept=None):
            if url.startswith('https://x/'):
                return blob
            if 'releases' in url:
                return _json.dumps([rel('v2', 'RTLAirLink-v2.0.0-x86_64.zip'), rel('v1')]).encode()
            return get(url) if 'raw.githubusercontent' not in url else ' '.join(
                both[k] for k in both['quoted']).encode()
        return read
    kept, _, left = community.refresh([dict(both)], say=lambda *_: None,
                                      get=carrying(kexts(A=wifi_kext, B={'idVendor': 0x13d3, 'idProduct': 0x3394})))
    check("a kext carried along does not make its devices the driver's: left for a person",
          kept[0]['ids'] == ['10ec:b852'] and kept[0]['release'] == 'v1' and left, kept[0]['ids'])
    kept, _, left = community.refresh([dict(both)], say=lambda *_: None, get=carrying(kexts(A=wifi_kext)))
    check('  and one with its own kext only is taken', kept[0]['release'] == 'v2' and not left, left)
    check('no Wi-Fi driver here is matched by a Bluetooth chip',
          all(i.startswith('10ec:') for i in by['RTLAirLink']['ids']), by['RTLAirLink']['ids'])
    for q in rows:
        if q.get('asset'):
            named = community.MACOS.search(q['asset'].lower())
            check(f'{q["name"]}: the file recorded is for a macOS its sentence names',
                  not named or named[1] in (q.get('macos') or '').lower(), q['asset'])
    def trying(url, accept=None):
        if 'releases' in url:
            return _json.dumps([rel('v0.5.0-test3', 'AMDRadeonRDNA4-0.5.0-test3.zip', pre=True), base]).encode()
        return get(url)
    before = dict(by['AMDRadeonRDNA4'])
    rows4, changed, left = community.refresh([dict(before)], get=trying, say=lambda *_: None)
    check('and a refresh leaves its release, file and hash alone, and names it for a person',
          all(rows4[0][k] == before[k] for k in ('release', 'asset', 'sha256')) and left, (changed, left))
    check('  without holding back what else moved', rows4[0]['ai_commits'] != before['ai_commits']
          or rows4[0]['commit'] == 'a' * 40 or changed > 0, changed)
    check('a vendor-wide mask is not read as an id list',
          community.kext_ids.__doc__ and 'ffff' in Path('tools/community.py').read_text())

    # the Compatible Hardware pane: somebody else's drivers in a tab of their own
    doc = community.document()['projects']
    check('the pane gets one card per project, the shown ones first',
          len(doc) == len(rows) and doc[0]['stage'] != 'watching')
    check('  "built with AI" only where a project says so itself',
          [d['name'] for d in doc if d['ai']] == [p['name'] for p in rows if p.get('ai')]
          and all(p.get('ai_source') for p in rows if p.get('ai')))
    matched = community.document({'pci_ids': ['10ec:b852']})['projects']
    check('a card says whether the machine shown fits it',
          sorted(d['name'] for d in matched if d['matches']) == ['AirPort_RTW89', 'RTLAirLink'])
    check('  and with no machine, none claims to', not any(d['matches'] for d in doc))
    check('every project has words of its own on its card, the carried-over ones too',
          all(d['covers'] and (d['said'] or d['stage'] == 'watching') for d in doc),
          [d['name'] for d in doc if not d['covers'] or not (d['said'] or d['stage'] == 'watching')])
    pane = Path('gui/Views/DevicesView.axaml.cs').read_text(encoding='utf-8')
    check('the Community tab filters by category, way in, authorship and this machine',
          all(f in pane for f in ('"All categories"', '"Any way in"', '"Any authorship"', 'c.Matches')))
    check('  and the In this EFI tab no longer mixes them in',
          'Where(d => d.Status != "third-party")' in pane and 'Inventory.Community' in pane)

    # how it was written: shown where it can be, and labelled for what it is
    level = {p['name']: community.ai_level(p)[0] for p in rows}
    check('a project that says its code was written with AI is AI-written',
          level['ForbiddenItlwm'] == 'written' and level['intel-gpu-macos-driver'] == 'written')
    check('  and so is one where most recent commits credit an AI',
          level['Radeonized'] == 'written', community.ai_level(by['Radeonized']))
    check('a few credited commits, or only an AI tool\'s files, is AI-assisted',
          level['RealtekCardReader'] == 'assisted' and level['NullMoth NVIDIA driver'] == 'assisted')
    check('  and nothing shown is no label at all, not "by hand"',
          level['AMDRadeonRDNA4'] == '' and community.ai_level({})[0] == '')
    made = community.ai_level({'ai_commits': [3, 10], 'ai_tools': ['Claude']})
    check('  the line says what it rests on',
          made == ('assisted', '3 of its last 10 commits credit Claude as co-author'), made)
    check('  and the half-way line is a majority, not a guess',
          community.ai_level({'ai_commits': [5, 10]})[0] == 'written')
    check('the issue #107 projects are in, experimental and linked, with no recipe',
          all(by[n]['stage'] == 'experimental' and not by[n].get('recipe') for n in
              ('Radeonized', 'WTLWireless', 'ForbiddenItlwm', 'S0ixStandby', 'MT7902-WiFi-Kext')))
    check('  a MediaTek MT7925 machine is told about WTLWireless',
          [p['name'] for p, _, _ in community.devices_for(['14c3:7925'])] == ['WTLWireless'])

    # discovery lists, and decides nothing
    def search(url, accept=None):
        return _json.dumps({'items': [
            {'full_name': 'someone/NewWiFi', 'name': 'NewWiFi', 'fork': False,
             'description': 'MediaTek Wi-Fi kext for macOS'},
            {'full_name': 'someone/Laptop-EFI', 'name': 'Laptop-EFI', 'fork': False,
             'description': 'OpenCore EFI for a ThinkPad'},
            {'full_name': 'FranciumOS-org/AirPort_RTW89', 'name': 'AirPort_RTW89',
             'fork': False, 'description': 'RTW89 Realtek WiFi Card support kext'}]}).encode()
    found = community.discover(get=search)
    check('discovery finds a new driver', [r for r, _, _ in found] == ['someone/NewWiFi'], found)
    check('  and skips EFI folders and what is already recorded', len(found) == 1)
    body = community.digest(found)
    check('  into a checklist a person ticks', '- [ ] [someone/NewWiFi]' in body)

    # who put a release file there, read off GitHub, and what that is called
    def rel(url, accept=None):
        if url.endswith('/releases/tags/v1'):
            return json.dumps({'assets': [
                {'name': 'Driver-src.tar.gz', 'uploader': {'login': 'x'}},
                {'name': 'Driver.zip', 'digest': 'sha256:' + 'a' * 64,
                 'uploader': {'login': 'github-actions[bot]'}}]}).encode()
        if url.endswith('/attestations/sha256:' + 'a' * 64):
            return json.dumps({'attestations': [{'bundle': {}}]}).encode()
        raise AssertionError(url)
    seen = community.provenance('o/r', 'v1', 'Driver.zip', get=rel)
    check('a release file uploaded by a workflow, and attested, is read as both',
          seen == {'uploader': 'github-actions[bot]', 'attested': True}, seen)
    check('  and said as it is',
          community.uploaded(seen) == 'uploaded by a GitHub Actions workflow, build attested by GitHub')
    check('  one sent from an account says whose, and claims nothing more',
          community.uploaded({'uploader': 'someone', 'attested': False})
          == 'uploaded from the someone account')
    shown = [p for p in community.projects() if p.get('release')]
    check('every project with a release says who uploaded its file',
          all(p.get('uploader') for p in shown), [p['name'] for p in shown if not p.get('uploader')])

    # a report of how one ran: a form filled in with what matching used, and
    # the weekly issue counting them
    import urllib.parse as _up
    rtw = next(p for p in community.projects() if p['name'] == 'AirPort_RTW89')
    url = community.report_url(rtw, {'cpu': 'Intel Core i5-7200U', 'serial': 'C02XXXX',
                                     'pci_ids': ['10ec:b852', '8086:5916']})
    q = dict(_up.parse_qsl(_up.urlsplit(url).query))
    check('a report form is filled in with the processor and the ids that matched',
          q['project'] == 'AirPort_RTW89' and 'i5-7200U' in q['machine']
          and '10ec:b852' in q['machine'] and '8086:5916' not in q['machine'], q)
    check('  and nothing that identifies the machine', 'C02XXXX' not in url)
    form = Path('.github/ISSUE_TEMPLATE/community-report.yml').read_text(encoding='utf-8')
    check('  into a form that has every field it fills, and the label the digest reads',
          all(f'id: {k}' in form for k in ('project', 'release', 'machine'))
          and 'community-report' in form and q['template'] == 'community-report.yml')
    issue = ('### Driver\n\nAirPort_RTW89\n\n### Release\n\n_No response_\n\n'
             '### Did it work?\n\nIt worked\n\n### macOS version\n\n15.7')
    said = community.reports(get=lambda u, a=None: json.dumps(
        [{'number': 7, 'body': issue}, {'number': 8, 'body': 'not a form'}]).encode())
    check('the report issues are read back by the answers in them',
          said == {'AirPort_RTW89': {'It worked': [7]}}, said)
    check('  and every answer the form offers is one the digest counts',
          all(f'- {r}' in form for r in community.RESULTS))
    body = community.digest([], said)
    check('  the weekly issue tables them',
          '| AirPort_RTW89 | #7 | - | - | - |' in body and 'Nothing new this week' in body, body)
    flow = Path('.github/workflows/refresh.yml').read_text(encoding='utf-8')
    check('the weekly job writes one review issue and adds nothing',
          'community.py --discover --digest' in flow and 'Community drivers to review' in flow
          and 'git commit' not in flow.split('discover:')[1])


def community_drivers_into_an_efi():
    """A picked community driver goes in as its own README says, and only then.

    Applied to a real built config with stand-in downloads: the order of
    Kernel -> Add, the Block entry, SecureBootModel, the boot-arg only on the
    macOS it is for, the kext it says to turn off - and ocvalidate on the end
    of it. A wrong hash or two drivers for one card change nothing."""
    import io as _io
    import plistlib as _pl
    import zipfile as _zip
    import community

    by = {p['name']: p for p in community.projects()}
    with_recipe = [p for p in community.projects() if p.get('recipe')]
    check('five projects carry a recipe', sorted(p['name'] for p in with_recipe) ==
          ['AMDRadeonRDNA4', 'AirPort_RTW89', 'AppleIGC', 'BroadTek', 'IntelSpeedShiftEPP'],
          [p['name'] for p in with_recipe])
    # recommended means run: a named person, a named machine, what happened
    field = ocgen.read_toml(Path('data/field.toml')).get('driver', [])
    ran = {d['name'] for d in field if d.get('observed_by') and d.get('observed')}
    recommended = [p['name'] for p in community.projects() if p.get('stage') == 'recommended']
    made = {p['name']: p for p in community.document()['projects']}
    check('a card that names one tested id still counts every id the driver claims',
          made['AppleIGC']['devices'] == 7, made['AppleIGC']['devices'])
    said = Path('tools/setup.py').read_text(encoding='utf-8') + Path('tools/community.py').read_text(encoding='utf-8')
    check('a recommended driver is not called experimental where it is offered and added',
          'Yes, add it ({p["stage"]}' in said and 'community, experimental"' not in said)
    check('every recommended driver has somebody named who ran it, in data/field.toml',
          recommended and all(n in ran for n in recommended), (recommended, ran))
    igc = by['AppleIGC']
    check('  AppleIGC is one: an I226-V run under Sequoia and Tahoe',
          igc['stage'] == 'recommended' and any(c['id'] == '8086:125c' and c['tested']
                                                for c in igc.get('card', [])))
    check('  and its recipe is the EFI it ran in: one kext, no kernel bounds',
          igc['recipe']['add'] == ['AppleIGC.kext'] and 'min_kernel' not in igc['recipe']
          and 'sample-z790' in igc['recipe']['from'])
    for p in with_recipe:
        r = p['recipe']
        check(f"{p['name']}'s recipe quotes its own steps and pins every download",
              r.get('steps') and r.get('from') and p.get('sha256')
              and all(re.fullmatch(r'[0-9a-f]{64}', e['sha256']) for e in r.get('extra', [])))
    check('RTLAirLink has none: its README only says to run its own script',
          not by['RTLAirLink'].get('recipe'))

    def kext(z, name, exe):
        z.writestr(f'{name}/Contents/Info.plist',
                   _pl.dumps({'CFBundleExecutable': exe, 'CFBundleIdentifier': f'x.{exe}'}))
        z.writestr(f'{name}/Contents/MacOS/{exe}', b'binary')
    def zipped(*kexts):
        buf = _io.BytesIO()
        with _zip.ZipFile(buf, 'w') as z:
            for name in kexts:
                stem = name.split('/')[-1].removesuffix('.kext')
                kext(z, name, stem)
        return buf.getvalue()
    rtw = zipped('AirPort_RTW89.kext', 'AirPort_RTW89.kext/Contents/PlugIns/AirPortRTW89Front.kext')
    extras = {e['name']: zipped(e['name']) for e in by['AirPort_RTW89']['recipe']['extra']}
    extras['IO80211FamilyLegacy.kext'] = zipped(
        'IO80211FamilyLegacy.kext', 'IO80211FamilyLegacy.kext/Contents/PlugIns/AirPortBrcmNIC.kext')
    import hashlib as _h
    fake = dict(by['AirPort_RTW89'], sha256=_h.sha256(rtw).hexdigest())
    fake['recipe'] = dict(fake['recipe'], extra=[dict(e, sha256=_h.sha256(extras[e['name']]).hexdigest())
                                                 for e in fake['recipe']['extra']])
    def get(url, accept=None):
        if url.endswith(fake['asset']):
            return rtw
        return next(extras[n] for n in extras if n.split('.')[0] in url)

    with tempfile.TemporaryDirectory() as tmp:
        efi = Path(tmp) / 'EFI'
        r = run([sys.executable, 'tools/build.py', '--platform', 'laptop', '--cpu', 'kaby-lake',
                 '--out', str(efi), '--no-validate'])
        check('a config to add to builds', r.returncode == 0, r.stderr[-300:])
        before = (efi / 'OC' / 'config.plist').read_bytes()
        bad = dict(fake, sha256='0' * 64)
        why = community.apply(efi, [bad], darwin=25, say=lambda *_: None, get=get,
                              cache=Path(tmp) / 'cache')
        check('a download that is not the recorded file adds nothing',
              why and 'not the file that was recorded' in why
              and (efi / 'OC' / 'config.plist').read_bytes() == before, why)
        why = community.apply(efi, [fake, dict(by['RTLAirLink'], recipe={'add': []})], darwin=25,
                              say=lambda *_: None, get=get, cache=Path(tmp) / 'cache')
        check('two drivers for one card are refused, and nothing changes',
              why and 'pick one' in why and (efi / 'OC' / 'config.plist').read_bytes() == before, why)
        why = community.apply(efi, [fake], darwin=25, say=lambda *_: None, get=get,
                              cache=Path(tmp) / 'cache')
        check('the recipe applies', why is None, why)
        cfg = _pl.loads((efi / 'OC' / 'config.plist').read_bytes())
        tail = [e['BundlePath'] for e in cfg['Kernel']['Add'][-5:]]
        check('  in the order its README gives',
              tail == fake['recipe']['add'], tail)
        check('  each with MinKernel 23.0.0 and its own executable',
              all(e['MinKernel'] == '23.0.0' and e['ExecutablePath'].startswith('Contents/MacOS/')
                  for e in cfg['Kernel']['Add'][-5:]))
        check('  IOSkywalkFamily blocked from Sonoma on',
              any(b['Identifier'] == 'com.apple.iokit.IOSkywalkFamily' and b['MinKernel'] == '23.0.0'
                  for b in cfg['Kernel']['Block']))
        check('  SecureBootModel Disabled, and -amfipassbeta on Tahoe',
              cfg['Misc']['Security']['SecureBootModel'] == 'Disabled'
              and '-amfipassbeta' in cfg['NVRAM']['Add'][community.BOOT_GUID]['boot-args'])
        check('  the Broadcom plug-in it says to delete is gone',
              not (efi / 'OC/Kexts/IO80211FamilyLegacy.kext/Contents/PlugIns/AirPortBrcmNIC.kext').exists())
        check('  and every entry has the keys OpenCore wants',
              all(set(e) == {'Arch', 'BundlePath', 'Comment', 'Enabled', 'ExecutablePath',
                             'MaxKernel', 'MinKernel', 'PlistPath'} for e in cfg['Kernel']['Add']))
        status = community.validate(efi)
        check('  and ocvalidate passes it', status in ('clean', 'skipped'), status)
        oc = efi / 'OC'
        check('  the config as built is kept beside it, byte for byte',
              (oc / community.BEFORE).read_bytes() == before)
        rec = community.added(efi)
        check('  and the EFI records what went in, at which hash',
              [(e['name'], e['sha256'], 'AirPort_RTW89.kext' in e['kexts']) for e in rec]
              == [('AirPort_RTW89', fake['sha256'], True)], [e.get('kexts') for e in rec])
        check('  with a note saying how to go back without this program',
              'config-without-community.plist' in (oc / 'Community/README.txt').read_text())

    with tempfile.TemporaryDirectory() as tmp:
        efi = Path(tmp) / 'EFI'
        run([sys.executable, 'tools/build.py', '--platform', 'laptop', '--cpu', 'kaby-lake',
             '--out', str(efi), '--no-validate'])
        rdna = zipped('AMDRadeonRDNA4.kext')
        p = dict(by['AMDRadeonRDNA4'], sha256=_h.sha256(rdna).hexdigest())
        community.apply(efi, [p], darwin=24, say=lambda *_: None, get=lambda u, a=None: rdna,
                        cache=Path(tmp) / 'cache')
        cfg = _pl.loads((efi / 'OC' / 'config.plist').read_bytes())
        weg = [e for e in cfg['Kernel']['Add'] if e['BundlePath'] == 'WhateverGreen.kext']
        check('RDNA 4 turns WhateverGreen off, as its step 3 says',
              weg and not weg[0]['Enabled'])
        igc_zip = zipped('AppleIGC.kext')
        igc = dict(by['AppleIGC'], sha256=_h.sha256(igc_zip).hexdigest())
        why = community.apply(efi, [igc], darwin=25, say=lambda *_: None,
                              get=lambda u, a=None: igc_zip, cache=Path(tmp) / 'cache-igc')
        cfg = _pl.loads((efi / 'OC' / 'config.plist').read_bytes())
        entry = [e for e in cfg['Kernel']['Add'] if e['BundlePath'] == 'AppleIGC.kext']
        check('AppleIGC goes in as one enabled entry with no kernel bounds', why is None
              and len(entry) == 1 and entry[0]['Enabled'] and entry[0]['MinKernel'] == ''
              and entry[0]['MaxKernel'] == '', (why, entry))
        community.remove(efi, ['AppleIGC'], say=lambda *_: None)

        # taken out again, one at a time: the rest stays as it was put in, and
        # with none left the EFI is the one that was built
        built = (efi / 'OC' / community.BEFORE).read_bytes()
        weg_bin = (efi / 'OC/Kexts/WhateverGreen.kext/Contents/MacOS/WhateverGreen').read_bytes()
        swap = zipped('WhateverGreen.kext')
        other = dict(p, name='Replacer', conflicts=[], sha256=_h.sha256(swap).hexdigest(),
                     recipe={'add': ['WhateverGreen.kext'], 'steps': []})
        why = community.apply(efi, [other], darwin=24, say=lambda *_: None,
                              get=lambda u, a=None: swap, cache=Path(tmp) / 'cache2')
        check('a second driver goes in beside the first', why is None
              and [e['name'] for e in community.added(efi)] == ['AMDRadeonRDNA4', 'Replacer'], why)
        check('  the kext it replaces is set aside, not deleted',
              (efi / 'OC/Community/replaced/WhateverGreen.kext').is_dir())
        why = community.remove(efi, ['amdradeonrdna4'], say=lambda *_: None)
        cfg = _pl.loads((efi / 'OC' / 'config.plist').read_bytes())
        paths = [e['BundlePath'] for e in cfg['Kernel']['Add']]
        check('taking one out leaves the other', why is None
              and 'AMDRadeonRDNA4.kext' not in paths and 'WhateverGreen.kext' in paths
              and not (efi / 'OC/Kexts/AMDRadeonRDNA4.kext').exists()
              and [e['name'] for e in community.added(efi)] == ['Replacer'], why)
        check('  and what it had turned off is on again',
              all(e['Enabled'] for e in cfg['Kernel']['Add'] if e['BundlePath'] == 'WhateverGreen.kext'))
        check('a name that is not in the EFI is refused, and says what is',
              'Replacer' in (community.remove(efi, ['nothing'], say=lambda *_: None) or ''))
        why = community.remove(efi, ['Replacer'], say=lambda *_: None)
        check('taking the last one out gives back the EFI as built', why is None
              and (efi / 'OC' / 'config.plist').read_bytes() == built
              and not (efi / 'OC' / community.BEFORE).exists()
              and not (efi / 'OC' / 'Community').exists(), why)
        check('  with the kext that was set aside back where it was',
              (efi / 'OC/Kexts/WhateverGreen.kext/Contents/MacOS/WhateverGreen').read_bytes() == weg_bin)
        r = run([sys.executable, 'tools/setup.py', '--community-remove', 'x', '--out', str(efi)])
        check('the engine says so when there is nothing to take out',
              r.returncode == 1 and 'no community driver' in r.stderr, r.stderr[-200:])
    pane = Path('gui/Views/BuilderView.axaml.cs').read_text(encoding='utf-8')
    inv = Path('gui/Engine/Inventory.cs').read_text(encoding='utf-8')
    check('the EFI pane lists what the build added, each with a way out',
          'Inventory.Added(efi)' in pane and '"Take out"' in pane
          and '"--community-remove", name, "--out", efi' in inv
          and '"OC", "Community", "record.json"' in inv)

    # offered to the right machine, and a scripted run adds only what it names
    import detect
    e570, _ = detect.read_report('tools/fixtures/thinkpad-e570.json')
    realtek = dict(e570, pci_ids=[i for i in e570['pci_ids'] if i != '14e4:43a3'] + ['10ec:b852'])
    check('a Realtek Wi-Fi machine is offered AirPort_RTW89, and not RTLAirLink',
          [p['name'] for p in community.offered(realtek)] == ['AirPort_RTW89'])
    check('the E570 itself is offered nothing', community.offered(e570) == [])
    src = Path('tools/setup.py').read_text(encoding='utf-8')
    check('a scripted run adds only what --community names',
          "'--community'" in src and "if p['name'].lower() in named" in src)
    check('the question offers no as the ready answer',
          "[('no', 'No, leave it out'), ('yes'" in src)

    # how each one was written is said where the decision is made, not only
    # on the Community tab
    import contextlib, io, types
    import setup as engine
    fake = dict(community.projects()[0], name='Written', recipe={'steps': []},
                ai='', ai_files=[], ai_commits=[8, 10], ai_tools=['Claude'])
    plain = dict(fake, name='Plain', ai_commits=[0, 0])
    real = community.offered
    community.offered = lambda hw: [fake, plain]
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            engine.community_step({}, 24, types.SimpleNamespace(community='', out='.'))
    finally:
        community.offered = real
    said = out.getvalue()
    check('the build says an AI-written driver is one, and why',
          'AI-written: 8 of its last 10 commits credit Claude as co-author' in said, said[-400:])
    check('and says nothing is known when nothing is',
          'AI: not stated' in said.split('Plain', 1)[-1], said[-400:])


def the_window_updates_itself():
    """A newer build of the release, found, checked and swapped in.

    The release keeps its number while its packages are rebuilt, so the window
    compares commits, and installs nothing whose SHA-256 update.json does not
    list. The whole loop was run against a local server on a real .app; here
    is what keeps it honest without one."""
    import hashlib
    import updateinfo
    with tempfile.TemporaryDirectory() as tmp:
        dist = Path(tmp)
        (dist / 'HackintoshEFIBuilder-win-x64.zip').write_bytes(b'zip')
        (dist / 'update.json').write_text('{}')
        notes = dist / 'notes.md'
        notes.write_text('### A\n- **First** thing. More about it.\n- A [link](http://x) here.\n')
        doc = updateinfo.build('v1.0.8', 'a' * 40, dist, notes)
        check('update.json names the commit and every file, by hash',
              doc['commit'] == 'a' * 40
              and [a['name'] for a in doc['assets']] == ['HackintoshEFIBuilder-win-x64.zip', 'notes.md']
              and doc['assets'][0]['sha256'] == hashlib.sha256(b'zip').hexdigest())
        check('  and says what changed in plain words',
              doc['summary'] == ['First thing.', 'A link here.'], doc['summary'])
    flow = Path('.github/workflows/release.yml').read_text(encoding='utf-8')
    check('every release carries it', 'tools/updateinfo.py' in flow and 'dist/update.json' in flow)
    gui = Path('.github/workflows/gui.yml').read_text(encoding='utf-8')
    check('and CI proves each package knows the commit it was built from',
          '--build-info' in gui and 'commit ${{ github.sha }}' in gui)

    # what it does is done, in gui.tests: these five were words looked for in
    # its source, and taking the hash comparison out left all of them passing
    tests = Path('gui.tests/Tests.cs').read_text(encoding='utf-8')
    project = Path('gui.tests/Updater.csproj').read_text(encoding='utf-8')
    check('the updater itself is compiled and run on every system it swaps itself on',
          'dotnet run --project gui.tests/Updater.csproj' in gui
          and '../gui/Engine/Updater.cs' in project and 'return _failed == 0 ? 0 : 1' in tests)
    win = Path('gui/Views/MainWindow.axaml.cs').read_text(encoding='utf-8')
    check('the check at start can be switched off, and a screenshot pass never makes it',
          'Updater.Settings.CheckAtStart' in win and 'Program.RenderTo is null' in win)
    places = Path('gui/Engine/Places.cs').read_text(encoding='utf-8')
    views = ''.join(Path(f'gui/Views/{v}.axaml.cs').read_text(encoding='utf-8')
                    for v in ('BuilderView', 'RecoveryView', 'StickView', 'ReportView'))
    check('an EFI is never written inside the .app an update replaces',
          '"Hackintosh EFI Builder"' in places and 'AppContext.BaseDirectory' not in views)


def cards_somebody_else_drives():
    """An Arc or a Turing-and-newer GeForce: no Apple driver, but a real one.

    Dortania says no for both, and that stays the answer about the EFI - nothing
    here adds either driver. What "not supported" left out is that the card
    runs Metal on intel-gpu-macos-driver or on NullMoth's driver, and the first
    of those is this repository's own author's project: the two were telling
    the same person opposite things about the same card.

    Quoted, per driver, at a recorded commit, in data/community.toml now;
    tools/community.py notices when either side moves."""
    import gpu
    import summary

    import community
    drivers = {d['name']: d for d in community.graphics()}
    check('both drivers are recorded', {
        'intel-gpu-macos-driver', 'NullMoth NVIDIA driver'} <= set(drivers), sorted(drivers))
    for d in (drivers['intel-gpu-macos-driver'], drivers['NullMoth NVIDIA driver']):
        check(f"{d['name']} is pinned to a commit",
              re.fullmatch(r'[0-9a-f]{40}', d['commit']), d['commit'])
        check(f"  and called experimental, as it calls itself",
              d['stage'] == 'experimental')
        check(f"  and says how it is installed, since this EFI does not",
              d.get('how'))

    # the Arc ids are the driver's own, and only the B580 has run
    arc = {c['id']: c for c in drivers['intel-gpu-macos-driver']['card']}
    check('the Arc ids are the ones its rule file names',
          sorted(arc) == ['8086:e20b', '8086:e20c', '8086:e211', '8086:e212'],
          sorted(arc))
    check('and only the B580 is marked as run on hardware',
          [i for i, c in arc.items() if c['tested']] == ['8086:e20b'])
    # NullMoth by family, from its sentence: Turing and newer, not Hopper
    nm = drivers['NullMoth NVIDIA driver']
    check('NullMoth is matched by the families its sentence names',
          nm['chips'] == ['TU', 'GA', 'AD', 'GB'], nm['chips'])
    check('and the sentence is kept, word for word',
          nm['quote'].startswith('Supported cards are Turing and newer'))

    b580 = {'name': 'Intel(R) Arc(TM) B580 Graphics', 'id': '8086:e20b'}
    b570 = {'name': 'Intel(R) Arc(TM) B570 Graphics', 'id': '8086:e20c'}
    rtx40 = {'name': 'NVIDIA GeForce RTX 4090', 'id': '10de:2684'}
    rtx50 = {'name': 'NVIDIA GeForce RTX 5060', 'id': '10de:2d05'}
    gtx10 = {'name': 'NVIDIA GeForce GTX 1080', 'id': '10de:1b80'}
    for card in (b580, rtx40, rtx50):
        check(f"{card['name']} finds its driver", gpu.third_party(card))
    check('a Pascal card does not: Apple drove those', not gpu.third_party(gtx10))
    check('an AMD card does not', not gpu.third_party({'id': '1002:73ff'}))

    # Apple's answer is not overwritten, only added to
    said = ' '.join(gpu.report([b580], 'raptor-lake')[0])
    check("the console keeps Dortania's answer", 'not supported' in said, said)
    check('and adds the driver beside it', 'intel-gpu-macos-driver' in said)
    check('and says nothing goes in this EFI', 'nothing for it goes in this EFI' in said)
    check("a card the driver matches but has not run says so",
          'not yet run on this card' in gpu.third_party_line(b570))
    check('an RTX 50 is not also called a card no table claims',
          'no table here claims' not in ' '.join(gpu.report([rtx50], 'raptor-lake')[0]))

    rows = summary.graphics_rows({'gpu_devices': [b580, rtx40, gtx10],
                                  'generation': 'raptor-lake'})
    states = [r['verdict'] for r in rows]
    check('the Machine pane gives them a state of their own',
          states == [summary.THIRD_PARTY, summary.THIRD_PARTY, summary.SUPPORTED],
          states)

    # the window colours it, rather than drawing a bare label
    row = Path('gui/Views/RowView.cs').read_text(encoding='utf-8')
    devices = Path('gui/Views/DevicesView.axaml.cs').read_text(encoding='utf-8')
    check('the Machine pane draws it amber', '"third-party driver" =>' in row)
    check('and so does Compatible Hardware', '"third-party"' in devices)

    import inventory
    listed = [r for r in inventory.devices()['devices'] if r['status'] == 'third-party']
    check('the four Arc cards are listed now', sum(1 for r in listed
          if r['id'] in ('8086:e20b', '8086:e20c', '8086:e211', '8086:e212')) == 4)
    check('and Turing-and-newer GeForce rows are not just "unsupported"',
          any(r['name'] == 'RTX 4090' for r in listed))

    # and the macOS range does not lean on an experimental driver
    import detect
    e570, _ = detect.read_report('tools/fixtures/thinkpad-e570.json')
    with_arc = dict(e570, gpu_devices=list(e570.get('gpu_devices') or []) + [b580])
    check("an Arc does not move a machine's macOS range",
          summary.macos_range(with_arc) == summary.macos_range(e570))

    # drift is caught, and a card is never written by machine
    import json as _json
    arc_row = drivers['intel-gpu-macos-driver']
    def get(url, accept=None):
        if url.endswith('/commits/HEAD'):
            return _json.dumps({'sha': 'f' * 40}).encode()
        if 'efi-rules' in url:
            return _json.dumps({'cards': {'vendor_id': '8086', 'device_ids':
                                          ['e20b', 'e20c', 'e211', 'e212', 'e223']}}).encode()
        if 'api.github.com' in url:
            return _json.dumps({'license': {'spdx_id': 'MIT'}}).encode()
        return b'Supported cards are some of them.'
    said = [w for w, _ in community.check(arc_row, get=get)]
    check('a newly matched Arc id is noticed', 'now matches 8086:e223' in said, said)
    nm_said = [w for w, u in community.check(drivers['NullMoth NVIDIA driver'], get=get)]
    check('a summary of ours is not mistaken for a sentence that moved',
          not any('macos sentence' in w for w in nm_said), nm_said)
    check('and so is a sentence that changed upstream',
          any('quote sentence' in w for w in nm_said), nm_said)
    rows, changed, left = community.refresh([dict(arc_row)], get=get, say=lambda *_: None)
    check('neither is written by machine', left and rows[0]['card'] == arc_row['card'], left)
    flow = Path('.github/workflows/refresh.yml').read_text(encoding='utf-8')
    check('and the weekly refresh runs it', 'tools/community.py --refresh' in flow)


def what_it_says_about_amd_integrated():
    """An AMD APU used to read as `unknown`, which means "no idea" to a reader.

    The real answer is narrower: this repository does not cover AMD integrated
    graphics. The kexts that drive them are maintained elsewhere, under terms
    that forbid deriving anything here from them, so nothing in this table came
    from that project and nothing may. Saying that is more useful than a blank,
    and the table is shaped so somebody who has run one can fill it in.

    What must not break: a discrete Radeon is a different question, answered by
    the card table, and must not be swept into this."""
    import gpu

    table = Path('data/amdigpu.toml')
    check('there is a table for them', table.exists())
    said = re.sub(r'\s+', ' ', table.read_text(encoding='utf-8').replace('#', ' '))
    check('it says nothing here was derived from that project',
          'derived from that project' in said or 'Nothing here has been derived' in said)
    check('and names where the drivers come from, without describing them',
          'ChefKiss' in said)
    check('and says what a row has to carry to earn its place',
          'observed_by' in said and 'observed' in said)

    apus = [{'name': 'AMD Radeon Graphics (Renoir)', 'id': '1002:1636'},
            {'name': 'AMD Radeon(TM) Vega 8 Graphics', 'id': '1002:15dd'},
            {'name': 'AMD Radeon Vega 3 Graphics', 'id': '1002:15d8'},
            {'name': 'AMD Radeon(TM) Graphics', 'id': '1002:1638'}]
    for apu in apus:
        check(f"{apu['name']} reads as integrated", gpu.looks_amd_integrated(apu), apu)

    cards = [{'name': 'AMD Radeon RX 6600', 'id': '1002:73ff'},
             {'name': 'AMD Radeon RX 580', 'id': '1002:67df'},
             {'name': 'AMD Radeon RX 7900 XTX', 'id': '1002:744c'},
             {'name': 'AMD Radeon Pro W5700', 'id': '1002:7319'}]
    for card in cards:
        check(f"{card['name']} does not", not gpu.looks_amd_integrated(card), card)

    # and an Intel part is not touched by any of this
    intel = {'name': 'Intel(R) UHD Graphics 620', 'id': '8086:5917'}
    check('an Intel iGPU is not caught by the AMD rule',
          not gpu.looks_amd_integrated(intel))

    # a discrete card nothing claims is a different answer from an APU, and
    # used to be a bare `unknown` with nowhere to go next
    stranger = {'name': 'AMD Radeon RX 7900 XTX', 'id': '1002:744c'}
    check('the RX 7900 XTX really is absent from the card table',
          gpu.classify(stranger, 'zen')[0] == 'unknown',
          gpu.classify(stranger, 'zen'))
    told = ' '.join(gpu.report([stranger], 'zen')[0])
    check('an unclaimed card says no table here claims it',
          'no table here claims this card' in told, told)
    check('and names the guide this repository read its own table from',
          'GPU-Buyers-Guide' in told, told)
    check('and is not mistaken for an APU',
          'ChefKiss' not in told, told)
    check('and says the rest of the build is unaffected',
          'rest of the build applies' in told, told)
    # the pointer comes from the data, not from a URL typed in the code
    check('the guide is read out of data/gpu.toml',
          gpu.guide_for('1002:744c') and 'amd-gpu' in gpu.guide_for('1002:744c'),
          gpu.guide_for('1002:744c'))
    check('and per vendor, not one link for everything',
          gpu.guide_for('10de:2684') != gpu.guide_for('1002:744c'),
          (gpu.guide_for('10de:2684'), gpu.guide_for('1002:744c')))
    # a card the tables DO judge keeps its own answer
    known = ' '.join(gpu.report([{'name': 'AMD Radeon RX 6600',
                                  'id': '1002:73ff'}], 'zen')[0])
    check('a card the table knows is untouched by any of this',
          'no table here claims' not in known and 'agdpmod=pikera' in known, known)
    nvidia = ' '.join(gpu.report([{'name': 'NVIDIA GeForce RTX 4090',
                                   'id': '10de:2684'}], 'zen')[0])
    check('and a family rule still answers for its whole vendor',
          'no driver was ever written' in nvidia
          and 'no table here claims' not in nvidia, nvidia)

    lines, _ = gpu.report([apus[0]], 'zen')
    said = ' '.join(lines)
    check('the report says it is not covered here',
          'not covered by this repository' in said, said)
    check('and names whose work the drivers are', 'ChefKiss' in said, said)
    check('and says the rest of the build is unaffected',
          'rest of the build applies' in said, said)
    check('rather than leaving a bare unknown',
          said.count('unknown') <= 1, said)

    # the About page carries the gap, and calls it a gap
    import provenance
    rows = [r for r in provenance.catalogue()
            if 'integrated' in r['area'].lower() and 'AMD' in r['area']]
    check('the About page names it as an area', rows, [r['area'] for r in rows])
    if rows:
        check('and says it is empty until somebody fills it',
              'Empty until' in rows[0]['gap'], rows[0]['gap'])


def a_kext_that_stops_below_the_target():
    """A kext bound below the macOS asked for has to say so, not be added quietly.

    The failure this exists for: a DW1820A read as supported, AirportBrcmFixup
    went into the config, and Sequoia came up with no Wi-Fi at all and nothing
    having said why. The kext patches Apple's own Broadcom driver, and Apple
    removed that driver - the kext's own README lists it as removed from macOS
    14 and says "[14+] Use with OCLP". A MaxKernel that release is past means
    OpenCore never loads it, so the card is simply absent.

    Reported rather than guessed: the bound is in data/network.toml, quoting
    the project that published it."""
    import advise
    import netkexts
    import summary

    sets = {s['match']: s for s in netkexts.sets()}
    brcm = sets.get('AirportBrcmFixup.kext')
    check('the Broadcom Wi-Fi set is there', brcm)
    if not brcm:
        return

    # Per device, not per set. The first version of this bounded the whole set
    # at Ventura, which is right for three ids and wrong for three more: the
    # README's table has 432b gone after 10.14 and 4331/4353 after 10.15,
    # because Apple removed the drivers one at a time. One ceiling over the set
    # claimed four more years of support than the document gives.
    rows = {d['id']: d for d in brcm.get('device') or []}
    check('it is bounded per device rather than as a whole', rows, sorted(rows))
    check('and the kext itself carries no ceiling to override them',
          not brcm['kext'][0].get('max_kernel'), brcm['kext'][0].get('max_kernel'))
    for ident, top, where in (('14e4:43a3', '22.99.99', '[13]'),
                              ('14e4:43a0', '22.99.99', '[13]'),
                              ('14e4:43ba', '22.99.99', '[13]'),
                              ('14e4:4331', '19.99.99', '[10.15]'),
                              ('14e4:4353', '19.99.99', '[10.15]'),
                              ('14e4:432b', '18.99.99', '[10.14]')):
        row = rows.get(ident)
        check(f'{ident} stops where the table last names it, {where}',
              row and row['max_kernel'] == top, row)
        check(f'  and quotes the table rather than asserting it',
              row and where in (row.get('note') or ''), row and row.get('note'))
    check('and what is needed above them is said once, for the set',
          'OpenCore Legacy Patcher' in (brcm.get('above') or {}).get('text', ''))
    check('including that an EFI cannot do it',
          'anything an EFI injects' in (brcm.get('above') or {}).get('text', ''))

    stops = summary._device_ceiling('AirportBrcmFixup.kext', '14e4:43a3')
    check('the ceiling is read back as a release name',
          stops and stops['name'] == 'Ventura', stops)
    older = summary._device_ceiling('AirportBrcmFixup.kext', '14e4:432b')
    check('and an older card reads as its own, earlier one',
          older and older['name'] == 'Mojave', older)

    # the fifteen ids the kext matches and the table never names. Absent from
    # the documentation is not supported for ever, and not unsupported either.
    unnamed = summary._device_ceiling('AirportBrcmFixup.kext', '14e4:4312')
    check('an id the table never names is marked as uncovered',
          unnamed and not unnamed['covered'], unnamed)
    check('and no ceiling is invented for it',
          unnamed and unnamed['darwin'] is None, unnamed)

    # a set that swaps one kext for another by version is not capped by the one
    # that stops first - Broadcom Bluetooth runs from 10.11 to now across five
    # bundles, and calling that "up to Mojave" would be wrong
    check('a set that hands over between kexts is not read as capped',
          summary._device_ceiling('BrcmPatchRAM3.kext', '0a5c:6412') is None,
          summary._device_ceiling('BrcmPatchRAM3.kext', '0a5c:6412'))

    import contextlib
    import io

    def said(target):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            advise.report(['14e4:43a3'], [], 'a test', target=target)
        # the sentence is wrapped to the console width, so a phrase in it is
        # split across lines and a plain substring search misses
        return re.sub(r'\s+', ' ', out.getvalue())

    above = said(24)                     # Sequoia
    check('asking for a macOS past it is told so',
          'not on the macOS you asked for' in above and 'Ventura' in above, above)
    # and the older card is told a different, earlier answer
    with contextlib.redirect_stdout(io.StringIO()) as out:
        advise.report(['14e4:432b'], [], 'a test', target=19)   # Catalina
    older = re.sub(r'\s+', ' ', out.getvalue())
    check('an older card is told its own ceiling, not this one',
          'this stops at Mojave' in older, older)
    # and one the table never names is told that, rather than a ceiling
    with contextlib.redirect_stdout(io.StringIO()) as out:
        advise.report(['14e4:4312'], [], 'a test', target=24)
    quiet = re.sub(r'\s+', ' ', out.getvalue())
    check('and an id with no documented range is told exactly that',
          'no macOS range is documented' in quiet, quiet)
    check('and told to use Ethernet for the install',
          'Ethernet during the install' in above)
    within = said(22)                    # Ventura
    check('asking for one it covers is not warned off',
          'not on the macOS you asked for' not in within, within)
    check('but still told where it stops', 'up to Ventura' in within, within)

    # the builder has to pass the answer through, or none of this ever fires
    flow = Path('tools/setup.py').read_text(encoding='utf-8')
    check('the builder passes the macOS it asked for into the report',
          'target=target' in flow)

    # and the machine's own range moves with it
    e570, _ = detect.read_report('tools/fixtures/thinkpad-e570.json')
    _, ceiling = summary.macos_range(e570)
    check('a machine with that card reads as topping out at Ventura',
          ceiling and ceiling[0] == 'Broadcom Wi-Fi' and ceiling[2] == 22, ceiling)

    # what was actually seen, recorded as an observation rather than a rule
    field = ocgen.read_toml('data/field.toml')
    seen = [r for r in field.get('network', []) if r.get('id') == '14e4:43a3']
    check('and somebody ran it, and said what they saw', seen, seen)
    if seen:
        check('naming who', seen[0].get('observed_by'), seen[0])
        check('and that the icon appears without working',
              'lists no networks' in seen[0].get('observed', ''), seen[0])
        check('and that a recovery has none of the patches anyway',
              'recovery environment has none' in seen[0].get('note', ''), seen[0])


def building_an_installer_image():
    """The guide's long way round, done in one run - and what it must not do.

    Two of its steps need root, and this is the only place in the program that
    asks for a password. An unsigned application asking for one is a thing to
    be careful with, so what is asked for has to be readable before it is
    approved and identical to what then runs. `--installer-script` prints it
    and must create nothing while doing so.

    It is macOS-only, because createinstallmedia is an Apple binary inside the
    installer app. The pane says that on other systems rather than offering
    buttons that cannot work."""
    import installer

    # sizing, against the run that was actually done
    was = installer.app_size
    installer.app_size = lambda _app: int(17 * installer.GiB)
    try:
        p = installer.plan('anything')
    finally:
        installer.app_size = was
    check('a 17 GiB app plans a 20 GiB image', p['gib'] == 20, p['gib'])
    check('which is what the Tahoe stick was really built with', p['gib'] == 20)
    check('and the overhead is the measured one, not a guess',
          abs(p['overhead'] - 2.5 * installer.GiB) < 1, p['overhead'])
    check('the volume it plans is bigger than the app',
          p['volume_needs'] > p['app'])
    # every one of them whole. 2.5 * GiB is a float in Python, JSON writes it
    # as 2684354560.0, and the pane refused it: "The JSON value could not be
    # converted to System.Int64". Sizes are bytes, and bytes are integers.
    floats = {k: v for k, v in p.items() if isinstance(v, float)}
    check('and every size it reports is a whole number', not floats, floats)
    import json as _json
    written = _json.dumps(p)
    check('so nothing in the JSON carries a decimal point',
          '.' not in written, written)

    # the privileged half: readable, and the same text that runs
    tools = installer.legacy_tools()
    check('the DuetPkg files are vendored with OpenCore', tools,
          'tools/opencore.py vendors Utilities/LegacyBoot')
    if tools:
        for name in ('boot0', 'boot1f32', 'bootX64', 'BootInstall_X64.tool'):
            check(f'  {name} is there', (tools / name).exists())
        runnable = tools / 'BootInstall_X64.tool'
        check('  and the tool can be executed', os.access(runnable, os.X_OK),
              oct(runnable.stat().st_mode)[-3:])

    was_creator = installer.creator
    installer.creator = lambda app: Path(app) / 'Contents/Resources/createinstallmedia'
    try:
        script = installer.privileged('/Applications/Install macOS X.app', '/dev/disk9')
    finally:
        installer.creator = was_creator
    check('the script names createinstallmedia', 'createinstallmedia' in script)
    check('and drives the vendored tool rather than repeating what it does',
          'BootInstall_X64.tool' in script and 'dd if=' not in script, script)
    check('and answers its question with the disk it made',
          'echo 9 |' in script, script)
    check('and says why root is needed, in the script itself',
          'needs root' in script, script)
    check('and stops on the first failure',
          'set -e' in script, script)

    # what --installer-script must not do
    flow = Path('tools/setup.py').read_text(encoding='utf-8')
    check('the engine can print that script without running any of it',
          "'--script'" in flow and 'installer_script' in flow)
    check('and the window asks for the printed one, not the doing one',
          '--installer-script' in
          Path('gui/Engine/Inventory.cs').read_text(encoding='utf-8'))

    # An .app is a directory and a package at once. A folder picker greys it
    # out - macOS does not offer a bundle as somewhere to descend into - so it
    # has to be asked for as a file, by the type it is. This was the first
    # thing that went wrong with the pane: Choose... opened, and the app could
    # not be clicked.
    pane = Path('gui/Views/InstallerView.axaml.cs').read_text(encoding='utf-8')
    # macOS will not let a package be confirmed in a panel that is choosing
    # files: Open stays grey however the type filter is written, with or
    # without com.apple.application-bundle. Both were tried. So the button asks
    # for the folder the app is in - which a panel is happy to return - and the
    # bundle is found inside it.
    chooser = pane.split('async Task ChooseApp()')[1][:1400]
    check('the button asks for a folder, which macOS will return',
          'OpenFolderPickerAsync' in chooser, chooser[:200])
    check('and finds the installer inside it',
          'Installers(' in chooser and 'static List<string> Installers' in pane)
    check('by what makes one, not by its name, which is localised',
          'createinstallmedia' in pane.split('static List<string> Installers')[1][:400])
    check('and says so when there is none',
          'No installer app in there' in pane)
    # several in one folder is a choice, not a dead end. Naming them and
    # stopping left somebody with nothing to click.
    check('and offers a choice when there is more than one',
          'void Offer(' in pane and 'Found.ItemsSource' in pane)
    check('with the handler bound once, not once per folder chosen',
          pane.count('Found.SelectionChanged') == 1
          and 'List<string> _found' in pane,
          'subscribing inside Offer stacks a handler per choice')
    # an unreadable answer is not a bad app, and calling it one sends somebody
    # to look at the wrong thing
    check('an unreadable answer is told apart from a bad app',
          "The engine's answer could not be read" in pane
          and 'That is not an installer app' in pane)
    check('and a path inside the bundle is walked back up to it',
          'static string Bundled' in pane)
    # a picker and a bundle do not always get on, so a path can be typed
    markup_app = Path('gui/Views/InstallerView.axaml').read_text(encoding='utf-8')
    check('and the path can be typed or dragged in instead',
          '<TextBox' in markup_app and 'Name="AppPath"' in markup_app)
    check('and a typed path is read when it is finished',
          'LostFocus' in pane and 'Key.Enter' in pane)
    # the note says it can be dragged in, so it has to be droppable: a TextBox
    # does not take files on its own, and a promise the pane does not keep is
    # worse than no promise
    check('and the pane really accepts a dropped app',
          'DragDrop.SetAllowDrop' in pane and 'DragDrop.DropEvent' in pane)
    check('which is what the note under the box promises',
          'drag the app onto this pane' in markup_app, markup_app[:0] or
          'the note and the handler have to promise the same thing')
    # a picker that hands back nothing has to say so rather than doing nothing
    check('and a path that cannot be read is reported, not swallowed',
          'could not be read as a path' in pane)
    check('with a second way of getting one before giving up',
          'static string? Local(' in pane and 'uri.LocalPath' in pane)

    # macOS only, said rather than half-worked
    check('the pane knows it is macOS only',
          'IsOSPlatform(OSPlatform.OSX)' in pane)
    check('and says so instead of drawing buttons that cannot work',
          'NotHere.IsVisible = true' in pane)
    check('and points at what does work on this system',
          'Everything else in this program works here' in pane)

    # the password is explained before it is asked for
    markup = Path('gui/Views/InstallerView.axaml').read_text(encoding='utf-8')
    check('the pane warns about the password before the button',
          markup.index('administrator password') < markup.index('Build the image'))
    check('and offers the script to read first',
          'Show what will run' in markup)

    # the guide has to know the pane exists, or the two describe the same job
    # without either mentioning the other
    for page in ('guide/mac-installer.md', 'guide/mac-installer.tr.md'):
        said = Path(page).read_text(encoding='utf-8')
        check(f'{page} points at the pane',
              'Installer' in said and 'by hand' in said or 'elle' in said, page)
    for page in ('guide/app.md', 'guide/app.tr.md'):
        said = Path(page).read_text(encoding='utf-8')
        check(f'{page} names it among the ways onto a stick',
              'Installer image' in said, page)
    # and counts them right, since the number is written out
    panes = Path('gui/Views/MainWindow.axaml').read_text(encoding='utf-8')
    how_many = panes.count('Classes="nav"')
    for page, word in (('guide/app.md', 'six'), ('guide/app.tr.md', 'Altı')):
        check(f'{page} says how many there are, and is right',
              f'{word} pane' in Path(page).read_text(encoding='utf-8')
              or f'{word} panel' in Path(page).read_text(encoding='utf-8'),
              f'{how_many} in the window')
    check('and the window really has that many', how_many == 6, how_many)
    # Report, Recovery and Installer were panes; now they live where the work is
    window = Path('gui/Views/MainWindow.axaml').read_text(encoding='utf-8')
    check('a report is part of the Machine pane',
          '<v:ReportView Name="ReportPart" />' in window and 'ToReport' not in window)
    check('the three ways onto a stick are one pane that asks which',
          '<v:MediaView Name="StickPane"' in window
          and 'RecoveryPane' not in window and 'InstallerPane' not in window)
    media = Path('gui/Views/MediaView.axaml.cs').read_text(encoding='utf-8')
    check('  and marks the way this machine\'s network makes sensible',
          'Recovery.Verdict' in media and '("offline", "no") => true' in media)
    check('  and downloads recovery straight onto the stick, not into a folder',
          'Recovery.FetchTo(stick)' in media and 'Stick.PlaceEfi(stick)' in media)
    # something being read says so with something moving, not only a sentence
    busy = Path('gui/Views/Busy.axaml').read_text(encoding='utf-8')
    check('the window has one turning "working on it"',
          'IterationCount="Infinite"' in busy and 'RotateTransform.Angle' in busy)
    waits = {f: Path(f'gui/Views/{f}.axaml.cs').read_text(encoding='utf-8')
             for f in ('MediaView', 'StickView', 'MachineView', 'BuilderView',
                       'DevicesView', 'KextsView', 'AboutView')}
    check('  and every pane that reads on first sight shows it while it reads',
          all('.Say(' in src for src in waits.values()),
          [f for f, src in waits.items() if '.Say(' not in src])
    check('  the USB stick pane fades in once its first read is done',
          'Body.Opacity = 1' in waits['MediaView'])
    check('the open report is what the builder and the recovery verdict judge',
          '"--machine"' in Path('gui/Engine/Session.cs').read_text(encoding='utf-8')
          and '"recovery", "--machine", report' in Path('gui/Engine/Inventory.cs').read_text(encoding='utf-8'))
    check('  and the engine takes the machine out of the pair load_machine returns',
          'carried = load_machine(a.machine)[0]' in Path('tools/setup.py').read_text(encoding='utf-8'))

    # A macOS package holds two programs and both have to be the architecture
    # the file is named for. .NET cross-compiles the window from -r osx-x64;
    # PyInstaller cannot cross-compile at all, so an x64 package built on an
    # Apple silicon runner ships an arm64 engine. It did, and an Intel Mac
    # answered "Bad CPU type in executable" - issue #101.
    flow = Path('.github/workflows/gui.yml').read_text(encoding='utf-8')
    check('the x64 macOS package is built on an Intel runner',
          'macos-26-intel' in flow,
          'PyInstaller builds for the runner it is on, whatever -r says')
    check('and both halves are checked against the name on the file',
          'Both programs are the architecture on the tin' in flow)
    check('with no flag left that skips running the package',
          'matrix.cross' not in flow,
          'the skipped run is what let the mixed package through')

    # and the render pass looks at it
    capture = Path('gui/App.axaml.cs').read_text(encoding='utf-8')
    check('the screenshot pass opens the pane', '"installer"' in capture)
    check('but never presses the button',
          'make-installer' not in capture and 'InstallerState' in capture)


def what_the_download_shows():
    """The bar is drawn from somebody else's print statement.

    macrecovery redraws one line while it downloads, and the window reads the
    numbers out of it to draw a bar, a rate and a time left. That makes the
    window depend on the exact shape of a string in a vendored tool - and if
    acidanthera reformats it, the bar stops moving and nothing says why.

    So the format is checked here against the source it comes from: the print
    statement is read out of the vendored macrecovery, a line is rendered the
    way that statement would render it, and the pattern the window compiles is
    applied to it. Both halves are read from the tree, so neither can be
    updated without the other being checked."""
    import recovery

    tool = recovery.vendored()
    check('macrecovery is vendored', tool is not None)
    if tool is None:
        return
    source = tool.read_text(encoding='utf-8', errors='replace')

    # the statement the bar depends on
    printed = re.search(r"print\(f'\\r\{size / \(2\*\*20\):\.1f\}"
                        r"/\{totalsize / \(2\*\*20\):\.1f\} MB ", source)
    check('it still prints how much of how much has arrived', printed,
          'the download progress line has been reformatted upstream')
    check('and the percentage beside it',
          "% downloaded" in source)

    # a line exactly as that statement would produce it
    size, total = 123.4 * 2 ** 20, 700.0 * 2 ** 20
    progress = size / total
    rendered = (f'{size / (2 ** 20):.1f}/{total / (2 ** 20):.1f} MB '
                f'|{"=" * 6:<20}| {progress * 100:.1f}% downloaded')

    # and the pattern the window compiles, read out of the window
    pane = Path('gui/Views/RecoveryView.axaml.cs').read_text(encoding='utf-8')
    found = re.search(r'new\(@"([^"]+)"', pane)
    check('the window compiles a pattern for it', found)
    if not found:
        return
    pattern = found.group(1).replace('\\\\', '\\')
    hit = re.search(pattern, rendered)
    check('and it matches what macrecovery prints', hit, (pattern, rendered))
    if hit:
        check('reading back the megabytes done and the total',
              hit.group(1) == '123.4' and hit.group(2) == '700.0', hit.groups())

    # what the pane does with them
    check('the pane draws a bar', 'ProgressBar' in
          Path('gui/Views/RecoveryView.axaml').read_text(encoding='utf-8'))
    check('and a rate', 'MB/s' in pane)
    check('and how much longer', 'left' in pane and 'static string Left' in pane)
    # measured over a window: an average since the start hides a slow patch
    check('and measures the rate over a window rather than since the start',
          'seen.Dequeue' in pane, 'the rate is averaged over the whole download')
    # the numbers are parsed with an invariant culture: a machine whose decimal
    # separator is a comma parsed "123.4" as 1234 and the bar jumped to 100%
    check('and parses them the same way on every machine',
          'InvariantCulture' in pane)

    # and the stream has to arrive while it is happening. Python block-buffers
    # stdout into a pipe, so without this the whole download reported at once
    # at the end and the bar sat on "connecting..." throughout.
    launcher = Path('gui/Engine/Builder.cs').read_text(encoding='utf-8')
    check('the window runs the engine unbuffered',
          launcher.count('PYTHONUNBUFFERED') >= 2,
          'both Run and Stream have to set it, or one of the two buffers')

    # a failure has to say which failure it was
    src = Path('tools/recovery.py').read_text(encoding='utf-8')
    check('a bad download and a moved folder are told apart',
          'No such file or directory' in src and 'moved or renamed it' in src)
    check('and the bad-bytes case says downloading again is the fix',
          'downloading it again is the fix' in src)
    # which needs the tool's own last words kept
    import io as _io
    said = recovery.Progress(0.5, out=_io.StringIO())
    said.write('Image verification failed. ([Errno 2] No such file or directory)\n')
    check('the tool\'s last lines are kept to say it with', said.frames, said.frames)

    # sampled often enough to move
    every = re.search(r'def fetch\(choice, into, tool=None, every=([\d.]+)\)',
                      Path('tools/recovery.py').read_text(encoding='utf-8'))
    check('and the engine samples often enough for a bar to move',
          every and float(every.group(1)) <= 1.0,
          every.group(1) if every else 'no default found')


def whether_recovery_can_land():
    """Recovery downloads on the machine being installed, not on this one.

    The pane said "it boots, connects, and downloads the rest" and never asked
    whether the target had a card macOS drives. A Realtek Wi-Fi laptop makes
    that sentence false, and the way it fails is expensive: the stick is made,
    the BIOS is set, the installer boots, and only there is there no network.

    The case worth the most is 'cable' - Wi-Fi with no driver and Ethernet with
    one. Recovery works perfectly on that machine, and the only missing piece
    is knowing to plug the cable in first."""
    import recovery
    import summary

    def machine(wifi, ethernet):
        """A report shaped only as far as network_rows reads it."""
        rows = []
        for part, state in (('Wi-Fi', wifi), ('Ethernet', ethernet)):
            if state == 'absent':
                continue
            rows.append({'part': part, 'verdict':
                         summary.SUPPORTED if state == 'driven'
                         else summary.UNSUPPORTED})
        was = summary.network_rows
        summary.network_rows = lambda _hw, rows=rows: rows
        try:
            return recovery.carries({'anything': True})
        finally:
            summary.network_rows = was

    verdict, said = machine('driven', 'driven')
    check('a machine with driven Wi-Fi is ready', verdict == 'ready', verdict)

    verdict, said = machine('unsupported', 'driven')
    check('Wi-Fi with no driver and Ethernet with one asks for a cable',
          verdict == 'cable', verdict)
    check('and says so in the sentence, not only in the verdict',
          'Ethernet cable' in said, said)
    check('and says why: the download happens on that machine',
          'happens on this machine' in said, said)

    verdict, said = machine('absent', 'driven')
    check('a machine with no Wi-Fi at all still gets the cable answer',
          verdict == 'cable', verdict)
    check('and is not told its Wi-Fi lacks a driver',
          'no macOS driver' not in said, said)

    verdict, _ = machine('unsupported', 'unsupported')
    check('neither driven is a refusal', verdict == 'no', verdict)
    verdict, _ = machine('absent', 'absent')
    check('and so is no card at all', verdict == 'no', verdict)

    verdict, said = recovery.carries(None)
    check('with no report it declines rather than guesses',
          verdict == 'unknown', verdict)
    check('and says the machine it means is the one being installed',
          'machine being installed' in said or 'that machine' in said, said)

    # both surfaces, one sentence
    document = Path('tools/inventory.py').read_text()
    check('the window is told the verdict',
          "'network': verdict" in document and "'network_note'" in document)
    console = Path('tools/recovery.py').read_text()
    check('and the console says it too', '_say_network' in console)
    pane = Path('gui/Views/RecoveryView.axaml.cs').read_text()
    check('and the pane draws it', 'SayNetwork' in pane)
    check('and names the cable case in the words a person acts on',
          'Use an Ethernet cable' in pane and 'Use an Ethernet cable' in console)


def a_mark_for_every_macos():
    """Every release offered gets a mark, including ones nobody has seen.

    The offer list comes from macrecovery's board table and grows the day Apple
    serves something new. A grid whose tiles came from a hand-kept file would
    arrive with a hole in it that day, so anything the table has not heard of
    falls back to a hue derived from its own name.

    None of these are Apple's artwork. The About pane and the guide's footer
    both say nothing of Apple's is redistributed here, and a folder of their
    wallpapers inside the binary would make both untrue."""
    import recovery

    table = Path('data/macosmark.toml')
    check('the marks are a table of their own', table.exists())
    # the prose is a wrapped comment block, so a sentence in it is split
    # across lines and a plain substring search misses every time
    said = re.sub(r'\s+', ' ', table.read_text(encoding='utf-8').replace('#', ' '))
    check('and it says they are chosen rather than derived from anything',
          'chosen, not derived' in said)
    check('and why they are not Apple\'s', 'redistributes nothing of Apple' in said
          or 'nothing of Apple' in said)
    check('and that it is not a second list of releases',
          'data/macos.toml' in said)

    # it must not become a copy of the release list
    import ocgen
    releases = {r['name'] for r in ocgen.read_toml('data/macos.toml')['release']}
    marks = {m['name'] for m in ocgen.read_toml(table)['mark']}
    check('every mark names a release the repository knows',
          not (marks - releases), sorted(marks - releases))

    for choice in recovery.choices():
        mark = choice.get('mark')
        check(f"{choice['label']} has a mark", mark, choice['label'])
        if not mark:
            continue
        check(f"  and it is a colour pair and a letter",
              re.fullmatch(r'#[0-9a-f]{6}', mark['from'])
              and re.fullmatch(r'#[0-9a-f]{6}', mark['to'])
              and len(mark['letter']) >= 1, mark)

    # the day Apple serves something with a name nobody has typed here
    unheard = recovery.mark('Something Nobody Has Typed Here')
    # the row the board table refuses to name, named without a connection
    top = recovery.choices()[0]
    said = recovery.recorded()
    if not _boards_say_latest():
        # every row has a number now, so the newest is an ordinary row: named,
        # drawn, and asked for by its name
        check('the newest row is an ordinary one, named', top['name'] and
              top['version'][0].isdigit(), top)
        check('  and it is the release the repository records Apple serving',
              said and said['name'] == top['name'], (said, top['name']))
        check('  and asking for it by name reaches it',
              (recovery.find(top['name']) or {}).get('version') == top['version'])
    else:
        check('the unnamed row is the newest one', top['version'] == 'latest',
              top['version'])
        check('and the repository already records what that is', said, said)
    if said and _boards_say_latest():
        check('so the row opens with a name rather than a question',
              said['name'] and said['name'] in top['label'], top['label'])
        check('and with the release to draw an icon for',
              top.get('art') == said['name'], top.get('art'))
        # the version stays `latest`: that is what the download asks for, and
        # what Apple serves it may have moved on by then
        check('while still asking for whatever is newest',
              top['version'] == 'latest', top['version'])
        # `name` stays empty so find() cannot match two rows on one release
        check('and its name stays empty, for the day a real row appears',
              top['name'] == '', top['name'])
        check('asking for that release by name still reaches it',
              (recovery.find(said['name']) or {}).get('version') == 'latest')
        # a real row wins over the stand-in
        check('and a named row wins over it',
              (recovery.find('sequoia') or {}).get('name') == 'Sequoia')

    # and the live answer, which is what the button is for
    check('Apple can still be asked directly',
          'def newest' in Path('tools/recovery.py').read_text())
    engine = Path('tools/setup.py').read_text()
    check('and the engine exposes it as a command of its own',
          "'--recovery-newest'" in engine or '--recovery-newest' in engine)
    pane = Path('gui/Views/RecoveryView.axaml.cs').read_text()
    check('and the pane asks only when pressed',
          'AskApple' in pane and 'Ask.Click' in pane)
    # renaming the row has to drop the cached icon lookup, or it keeps the
    # placeholder on a row that now knows what it is
    model = Path('gui/Engine/Inventory.cs').read_text()
    check('and naming it drops the cached icon lookup',
          '_looked = false' in model)
    # the About page counted one connection, and there are two now
    import inventory as _inv
    said = _inv.about()['network']
    check('the About page names every connection the program opens',
          all(w in said for w in ('when it starts', 'that update', 'recovery installer',
                                  'serving today', 'full installers', 'UnPlugged',
                                  'community driver', 'AirportItlwm')), said)
    # found by reading every module the engine and the window run: one added
    # there is one this has to name
    reach = {p.name for p in list(Path('gui/Engine').glob('*.cs')) + list(Path('gui/Views').glob('*.cs'))
             if re.search(r'HttpClient|WebRequest|TcpClient', p.read_text(encoding='utf-8'))}
    check('and in the window only the updater opens one itself', reach == {'Updater.cs'}, reach)
    pages = {p: Path(p).read_text(encoding='utf-8') for p in
             ('README.md', 'guide/index.md', 'guide/index.tr.md', 'guide/app.md', 'guide/app.tr.md')}
    check('no page says it opens no other connection',
          not [p for p, t in pages.items()
               if re.search(r'opens no\s+connection|reaches the network|hiçbir bağlantı açmaz', t)])
    for p, words in (('guide/app.md', ('## When it goes online', 'newer build')),
                     ('guide/app.tr.md', ('## Ne zaman internete bağlanır', 'yeni bir derleme'))):
        check(f'{p} lists when it goes online', all(w in pages[p] for w in words + (
            'UnPlugged', 'AirportItlwm', 'GitHub', 'Apple')))

    check('a release the table never heard of still gets one',
          unheard['source'] == 'derived'
          and re.fullmatch(r'#[0-9a-f]{6}', unheard['from']), unheard)
    check('and the same one every time it is asked',
          unheard == recovery.mark('Something Nobody Has Typed Here'))

    # the grid, and what it replaced
    pane = Path('gui/Views/RecoveryView.axaml').read_text()
    check('the pane draws them as a grid', 'WrapPanel' in pane)
    check('rather than the drop-down that showed one at a time',
          '<ComboBox' not in pane)
    check('and each tile carries its mark', 'Binding Tile' in pane
          and 'Binding Letter' in pane)


def the_mac_a_config_pretends_to_be():
    """The identity's own ceiling, which the hardware knows nothing about.

    A Kaby Lake laptop can run every macOS its graphics support, and the
    install will still refuse if the config claims MacBookPro14,1 and the
    release stopped serving that model. The machine page used to say this was
    not recorded; it is now."""
    import smbios
    import summary

    rows = smbios.table()
    check('the identity table is here', len(rows) > 100, len(rows))
    check('every row names a model and at least one board',
          all(r['name'] and r['boards'] for r in rows))

    # the list form is not the rare case, and a parser that reads only the
    # scalar one drops those models without saying anything
    many = [r for r in rows if len(r['boards']) > 1]
    check('models with more than one board survived the parse', many,
          [r['name'] for r in many][:4])
    scalar = smbios.boards_in('SystemProductName: "X"\nBoardProduct: "Mac-1"\n')
    listed = smbios.boards_in('BoardProduct:\n  - "Mac-1"\n  - "Mac-2"\n')
    check('both spellings read', scalar == ['Mac-1'] and listed == ['Mac-1', 'Mac-2'],
          (scalar, listed))

    # every identity a profile can write has to be answerable, or the builder
    # asks a question it cannot act on
    unknown = []
    for profile in sorted(Path('profiles/cpu').rglob('*.toml')):
        identity = smbios.profile_identity(profile.read_text(encoding='utf-8'))
        if identity and smbios.reach(identity)[0] is None:
            unknown.append((profile.stem, identity))
    check('every identity a profile claims is in the table', not unknown, unknown)

    # the join itself, on the case that started this
    version, said = smbios.reach('MacBookPro14,1')
    check('MacBookPro14,1 is served up to Ventura', version == '13.7.8', said)
    fits, _ = smbios.reaches('MacBookPro14,1', '26')
    check('so Tahoe is past it', fits is False)
    fits, _ = smbios.reaches('MacBookPro14,1', '13')
    check('and Ventura is not', fits is True)
    version, _ = smbios.reach('MacBookPro16,1')
    if _boards_say_latest():
        check('an identity Apple keeps current says so rather than a number',
              version == 'latest', version)
    else:
        check('the last Intel identities stop at Tahoe, by number',
              version.startswith('26.'), version)
    check('and it reaches whatever was asked for',
          smbios.reaches('MacBookPro16,1', '26')[0] is True)
    check('an identity nothing knows is not guessed at',
          smbios.reach('MacBookPro99,9')[0] is None)

    named = smbios.higher('26')
    check('identities that do reach it can be named', named, len(named))
    check('and MacBookPro14,1 is not among them',
          'MacBookPro14,1' not in named)

    # the builder asks, and asks once
    source = Path('tools/setup.py').read_text()
    check('the builder asks which macOS',
          source.count("'Which macOS are you installing?'") == 1, 
          source.count("'Which macOS are you installing?'"))
    check('and uses that answer for the kexts rather than asking again',
          'darwin = target if mode' in source)
    check('and says what the identity reaches', 'smbios.reaches(' in source)
    check('and offers one that is served, rather than saying to edit a plist',
          'smbios.suggest(' in source and "'--smbios', claim" in source)
    check('the builder can be told which Mac to claim',
          "'--smbios'" in Path('tools/build.py').read_text())

    # nearest, not newest: the closest still-served model keeps the most of
    # what the profile was written around, and a laptop stays a laptop
    check('a laptop is offered laptops',
          all(m.startswith('MacBook')
              for m in smbios.suggest('MacBookPro14,1', '26')),
          smbios.suggest('MacBookPro14,1', '26'))
    check('and the nearest one first',
          smbios.suggest('MacBookPro14,1', '26')[0] == 'MacBookPro16,1',
          smbios.suggest('MacBookPro14,1', '26'))
    check('a desktop is offered desktops',
          not any(m.startswith('MacBook')
                  for m in smbios.suggest('MacPro6,1', '26')),
          smbios.suggest('MacPro6,1', '26'))
    check('a family that has run out falls back to the same shape',
          smbios.suggest('MacBookAir9,1', '26'),
          smbios.suggest('MacBookAir9,1', '26'))
    # always three, so the position of the decline option cannot move when
    # the model database gains a machine - a scripted answer is a number
    check('the list is a fixed length',
          all(len(smbios.suggest('MacBookPro14,1', v)) == 3
              for v in ('14', '15', '26')),
          [len(smbios.suggest('MacBookPro14,1', v)) for v in ('14', '15', '26')])
    check('and no list offers the identity somebody already has',
          all(m not in smbios.suggest(m, '26')
              for m in ('MacPro7,1', 'MacBookPro16,1', 'iMac20,1')))

    # the serial has to belong to the Mac the config claims, so the swap
    # happens before macserial is asked for one
    built = Path('tools/build.py').read_text()
    check('the identity is swapped before the serial is minted',
          built.index("gen['SystemProductName'] = a.smbios")
          < built.index('serial = apply_identity('))

    # a real Mac is judged by the same list, not by Apple\'s per-line one
    facts = summary.genuine_mac({'system': 'Darwin',
                                 'board_id': 'Mac-E1008331FDC96864'})
    if _boards_say_latest():
        check('a Mac Apple keeps current has no ceiling to name',
              facts['to'] is None and facts['current'], facts)
    else:
        check('a Mac whose last release is Tahoe is told so',
              facts['to'] and facts['to']['name'] == 'Tahoe'
              and not facts['current'], facts)
    facts = summary.genuine_mac({'system': 'Darwin',
                                 'board_id': 'Mac-B4831CEBD52A0C4C'})
    check('and one that stopped says where',
          facts['to'] and facts['to']['version'] == '13', facts)


def what_it_looks_like_when_it_arrives():
    """The icon, and the shapes each system expects a program to arrive in.

    A folder of files is not how a program arrives on any of the three. macOS
    wants a .app - without an Info.plist a double-click opens Terminal, the
    Dock draws a generic page, and the menu bar says the process name, which is
    how "Avalonia Application" ended up above a window called something else."""
    import icons

    trouble = icons.check()
    check('every icon file is here and the right shape', not trouble, trouble)

    # the master is not the drawing as it arrived: macOS applies no mask, and
    # a drawing that fills three quarters of its frame sits a size smaller than
    # everything beside it in a Dock
    w, h, left, right, top, bottom = icons.shape_of(icons.MASTER)
    check('the drawing fills the frame the way Apple\'s own icons do',
          right - left + 1 == icons.SHAPE and w == icons.FRAME,
          f'{right - left + 1} in {w}')
    check('and the source it was cut from is kept',
          (icons.ICONS / 'icon-source-2048.png').exists())

    # the .ico really holds four sizes, since nothing else here would notice
    blob = icons.ICO.read_bytes()
    import struct
    kind, count = struct.unpack('<HH', blob[2:6])
    check('the .ico is an icon file with every size in it',
          kind == 1 and count == len(icons.WINDOWS), (kind, count))

    csproj = Path('gui/Shell.csproj').read_text()
    check('the executable carries the icon', 'ApplicationIcon' in csproj)
    check('and a name Explorer can show', '<Product>' in csproj)
    layout = Path('gui/App.axaml').read_text()
    check('the application names itself, which is what the menu bar reads',
          'Name="Hackintosh EFI Builder"' in layout)
    window = Path('gui/Views/MainWindow.axaml').read_text()
    check('and the window has the icon on it', 'Assets/Icon/png' in window)
    # the sidebar drew the same chip a second time, by hand, in Path data. Two
    # drawings of one mark are one edit away from disagreeing, and the one
    # nobody re-exports is the one that goes stale.
    # the step ticks are the only paths allowed: three strokes, not a mark
    ticks = len(re.findall(r'<Path Name="\w+Done"', window))
    check('and the sidebar draws that file rather than redrawing the mark',
          window.count('Assets/Icon/png') >= 2 and window.count('<Path ') == ticks == 3)

    # the bundler
    bundler = Path('tools/appbundle.py').read_text()
    check('the bundle names itself for the menu bar',
          "'CFBundleName'" in bundler)
    # run rather than grepped: it made a bundle with no engine in it once,
    # and the window opened to "no engine found" and nothing else
    import appbundle
    with tempfile.TemporaryDirectory() as where:
        empty = Path(where) / 'published'
        empty.mkdir()
        (empty / 'HackintoshEFIBuilder').write_bytes(b'not really')
        try:
            appbundle.build(empty, Path(where) / 'x.app', '1.0.7')
            check('and refuses to ship without the engine inside it', False,
                  'it made one anyway')
        except SystemExit as refused:
            check('and refuses to ship without the engine inside it',
                  'EFIBuilderEngine' in str(refused), str(refused)[:60])
    check('and signs last, because moving a file after invalidates it',
          bundler.index('codesign') > bundler.index("PkgInfo"))
    # a keep-list. A delete-list is a list somebody forgets to add to, and the
    # first bundle this made carried NEXT-STEPS.txt and a .DS_Store
    check('it copies what belongs rather than deleting what does not',
          "item.suffix == '.dylib'" in bundler and 'left.append' in bundler)

    # the last line of a menu was under the edge, and the scroller was asked
    # to go to an end it had not measured yet
    drawn = Path('gui/Views/BuilderView.axaml.cs').read_text()
    check('the transcript follows its last line once the layout settles',
          'LayoutUpdated' in drawn and 'void StickToEnd' in drawn)
    check('and again when the question panel changes how tall it is',
          drawn.count('StickToEnd();') >= 4, drawn.count('StickToEnd();'))
    check('and it reports where it is, so a build can check',
          'scrolled {Scroll.Offset.Y' in drawn)
    # a file, not a heredoc in the workflow: written inline the same check was
    # read as shell commands, printed nothing, and passed by accident
    import scrollcheck
    check('which the render pass checks with a tool of its own',
          'scrollcheck.py' in Path('.github/workflows/gui.yml').read_text())

    # the line the workflow greps for is the line the pane prints. Adding the
    # scroll position to the middle of it broke a pattern that assumed the
    # count and the question were adjacent - and that failed the step before
    # any of the checks after it ran, which is why nothing said why.
    said = ('builder: 20 lines, scrolled 0 + 342 of 306, '
            'asking "Which machine is this EFI for?" with 4 options')
    workflow = Path('.github/workflows/gui.yml').read_text()
    for pattern in re.findall(r"grep -qE '(builder:[^']+)'", workflow):
        check('the workflow still recognises what the pane prints',
              re.search(pattern, said), pattern)
    check('that tool catches a transcript left short',
          scrollcheck.short('scrolled 0 + 70 of 337'), 'missed it')
    check('and passes one that is at the end',
          not scrollcheck.short('scrolled 63 + 274 of 337'))
    check('and does not mind a viewport taller than the content',
          not scrollcheck.short('scrolled 0 + 379 of 355'))
    shape = Path('gui/Views/BuilderView.axaml').read_text()
    # in the content, not on the viewer. A ScrollViewer's Padding shrinks what
    # is on screen without adding anything to scroll through, so the last rows
    # sat behind it while the scroller reported itself at the end - which is
    # why the check above passed and a menu still ended two lines early.
    check('the room under the last line is part of what scrolls',
          'Name="Transcript" Spacing="1" Margin="0,0,0,28"' in shape)
    check('and the viewer itself pads nothing at the bottom',
          'Padding="16,12,16,0"' in shape)
    # issue #104: thirty framebuffer ids took the window, and Continue with it
    check('a long list of answers scrolls inside the question',
          re.search(r'<ScrollViewer Name="OptionsScroll" MaxHeight="\d+"[^>]*>\s*'
                    r'<StackPanel Name="Options"', shape))
    check('  and its share follows the pane, not a number fixed for one screen',
          'OptionsScroll.MaxHeight = Math.Max(' in drawn)

    made = Path('.github/workflows/gui.yml').read_text()
    check('macOS packages as a .app', 'appbundle.py' in made)
    check('and it is checked for a name, an icon, an engine and a signature',
          all(x in made for x in ('CFBundleName', '.icns',
                                  'Resources/EFIBuilderEngine',
                                  'codesign --verify')))
    check('Linux gets one file that runs wherever',
          'appimage.py' in made and '.AppImage' in made)
    check('and the AppImage is started rather than only built',
          'the AppImage did not find its engine' in made)

    packer = Path('tools/appimage.py').read_text()
    check('the AppImage carries the engine beside the window',
          f"binaries / ENGINE" in packer)
    check('and writes what a menu needs',
          'Desktop Entry' in packer and 'AppRun' in packer)
    check('and keeps what belongs rather than deleting what does not',
          "item.suffix == '.so'" in packer and 'left.append' in packer)

    # the exercised build used to write its EFI and its notes among the two
    # programs, because it ran with the package as its working directory
    check('the runs happen somewhere else', 'mkdir -p scratch' in made)
    check('and nothing publishes debug symbols beside the program',
          'DebugType=none' in made)
    check('so the keep-list is a check, not a cleaner',
          '::warning::' in made)

    # the AppImage is the whole program again; leaving it in the folder zip
    # shipped Linux twice and took that download from 86 MB to 168
    shipped = Path('.github/workflows/release.yml').read_text()
    check('the AppImage is published on its own, not inside the folder zip',
          '.AppImage' in shipped and 'dist/*.AppImage' in shipped)
    # the release page says what changed, not how to use the program again
    oc = sorted(p.name for p in Path('vendor/opencore').glob('*') if p.is_dir())[-1]
    notes = Path(f'docs/releases/v{oc}.md')
    check(f'the release for OpenCore {oc} has notes saying what changed',
          notes.exists() and 'What changed' in notes.read_text(encoding='utf-8'))
    check('  and the workflow publishes those, and refuses without them',
          'body_path: notes.md' in shipped and 'docs/releases/$tag.md' in shipped
          and 'body: |' not in shipped)

    # and the zip is made by the build that made the thing. An artifact is a
    # file tree: carrying a .app as one lost the symlinks inside
    # Python.framework and the signature with them, and macOS called the app
    # damaged.
    check('each package zips itself', 'Into the zip it ships as' in made)
    check('with ditto on macOS, which is what keeps a bundle',
          'ditto -c -k' in made)
    check('and the release moves those zips rather than making its own',
          're-zipping' in shipped.lower() or 'as their builds zipped them' in shipped)
    check('and the bundle is unpacked again and checked before it ships',
          'does not survive its own zip' in made
          and 'the framework symlinks did not survive' in made)
    # unpacking is not enough: it has to find its engine from in there, which
    # it did not, and a bundle sitting in a clone hid that by walking up
    check('and it is run from the bundle, not only unpacked',
          'engine: inside this app' in made)
    finder = Path('gui/Engine/Builder.cs').read_text()
    check('the window looks inside its own Resources',
          '"..", "Resources", "EFIBuilderEngine"' in finder)


def what_to_show_the_igpu_as():
    """The other identity a build claims, and the same rule about inventing.

    An iGPU whose device id is not one its generation supports can sometimes be
    presented as one that is. WhateverGreen says which, in sentences; where it
    says nothing - Ice Lake - nothing here fills the gap."""
    import gpu
    import ocgen as _oc

    rows = _oc.read_toml(Path('data/framebuffer.toml')).get('fake', [])
    check('the faked ids are read out of the document', rows, len(rows))
    for row in rows:
        check(f'{row["id"]} keeps the sentence it came from',
              row['says'].strip().endswith(('.', ':')) and '`' in row['says'],
              row['says'][:60])
        check(f'{row["id"]} is eight hex digits, as a property takes it',
              len(row['id']) == 8 and all(c in '0123456789abcdef' for c in row['id']),
              row['id'])
        check(f'{row["id"]} says which profiles it is about', row['profiles'])

    # a sentence that names device ids is about those ids and no others
    exact = gpu.fakes('coffe-lake-plus', '8086:3e91')
    check('an id the document names gets that sentence and only that one',
          len(exact) == 1 and exact[0]['matches'] == ['8086:3e91'], exact)
    check('and the id it says to fake *to* is not read as one it applies to',
          '8086:3e92' not in exact[0]['matches'], exact[0]['matches'])

    # and a generation the document is silent about gets nothing *quoted*
    check('Ice Lake is quoted nothing, because nothing is written',
          gpu.fakes('ice-lake', '8086:8a56') == [],
          gpu.fakes('ice-lake', '8086:8a56'))

    # what somebody has run instead, kept apart from what is written
    seen = gpu.reported_fakes('ice-lake', '8086:8a56')
    check('but what somebody ran is offered, from the other table', seen, seen)
    if seen:
        row = seen[0]
        check('with where it came from', row['source'].startswith('http'))
        check('and the framebuffer that went with it, which is half the change',
              row.get('platform_id'), row)
        check('and it says it is not the project speaking',
              'not a sentence from the project' in row.get('note', ''))
    check('an id nobody reported gets nothing',
          gpu.reported_fakes('kaby-lake', '8086:5916') == [])

    # the sentences survived the markdown: a link full of full stops used to
    # cut them off in the middle
    check('no sentence begins mid-link',
          not any(r['says'].startswith(('org/', 'com/', 'www.')) for r in rows),
          [r['says'][:20] for r in rows])

    source = Path('tools/setup.py').read_text()
    check('the builder offers it rather than applying it',
          "'Fake the device-id?'" in source)
    check('and writes it where the framebuffer goes',
          "device_props[igpu.IGPU_PATH]['device-id']" in source)
    check('a reported one is labelled as reported in the menu itself',
          'not stated by WhateverGreen' in source)
    check('and brings its framebuffer with it',
          "chosen['platform_id']" in source)
    # `row` at that point is the profile this build is for; rebinding it
    # emptied the profile three hundred lines later
    check('and does not rebind the profile while listing sentences',
          'for sentence in said' in source)


def the_tools_a_window_can_drive():
    """Both vendored tools reach a person, whichever surface is attached.

    They read their own input, which a window has none of. One of them has a
    single input function and takes a replacement; the other is somebody else's
    executable and gets a console window of its own. Neither is refused now,
    and being refused was the state this records the end of."""
    import inspect
    import usbmap

    check('the mapper can be given a console of its own',
          'own_console' in inspect.signature(usbmap.run).parameters)
    source = Path('tools/usbmap.py').read_text()
    check('and it asks for one the way Windows spells it',
          'CREATE_NEW_CONSOLE' in source)
    check('by name, not by number, so it reads as what it is',
          '0x00000010' not in source)

    builder = Path('tools/setup.py').read_text()
    check('a front end is offered the mapper rather than skipped',
          'own_console=UI.protocol' in builder)
    check('and told where it will appear',
          'window of its own' in builder)
    # the guard that used to skip it entirely
    check('nothing skips the step for being a front end',
          'not UI.protocol and not a.usb_map' not in builder)

    # Opening it to a front end opened it to the unattended pass as well, which
    # answered yes and waited for somebody to plug in a device. An unattended
    # pass declines what it is offered.
    drive = Path('gui/Views/BuilderView.axaml.cs').read_text()
    check('an unattended pass declines rather than taking the first row',
          'o.Value is "no" or "none"' in drive, 'declining option preferred')
    check('and the value it declines by is in the question it was sent',
          "'value': v" in Path('tools/setup.py').read_text())


def what_oclp_restores():
    """Where the graphics go past their native ceiling, and whose doing it is.

    OCLP publishes this: each patch set with the macOS it applies from. The
    join between their prose and this repository's family names is the only
    part written here, and it is the part worth pinning down."""
    import oclptable
    import summary

    table = oclptable.table()
    check('the table names its source',
          'OpenCore-Legacy-Patcher' in table.get('source', ''), table.get('source'))
    check('and holds the patch sets the page lists',
          len(table.get('patch', [])) >= 8, len(table.get('patch', [])))

    kepler = oclptable.for_nvidia('GK')
    check('Kepler is restored from macOS 12',
          kepler and kepler['from'] == '12.0', kepler)
    check('and Pascal is not, because the page does not list it',
          oclptable.for_nvidia('GP') is None)
    check('Haswell graphics are restored from 13',
          (oclptable.for_igpu('haswell') or {}).get('from') == '13.0')
    check('and Polaris cards too',
          (oclptable.for_card_family('Polaris 10 and 20 series') or {}).get('from')
          == '13.0')
    check('a family nobody patches gets nothing',
          oclptable.for_nvidia('AD') is None
          and oclptable.for_igpu('raptor-lake') is None)

    # the patch page says where a set starts and never where it stops, so the
    # ceiling comes from the shape of the documentation: one support page per
    # macOS OCLP has added, and the newest of them is as far as it goes
    top = oclptable.upper_bound()
    check('there is a ceiling, and it is a macOS anybody would recognise',
          top and top[0] and top[1].isdigit(), top)
    check('and it is at least Ventura, or the pages were misread',
          top and int(top[1]) >= 13, top)
    check('the table says where the ceiling came from',
          'MODELS' in oclptable.table().get('ceiling_source', ''),
          oclptable.table().get('ceiling_source'))

    # and it reaches the machine screen, beside the range rather than inside it
    kepler_machine = {'generation': 'comet-lake', 'laptop': False,
                      'gpu_devices': [{'id': '10de:1180', 'name': 'GTX 680'}]}
    said = summary.patched_further(kepler_machine)
    check('a Kepler machine is told where the patches take it',
          said and said[0]['from'] == '12.0', said)
    window = summary.macos_windows(kepler_machine)
    check('and the range itself is untouched by it',
          all('OCLP' not in w[0] for w in window), window)

    modern = {'generation': 'comet-lake', 'laptop': False,
              'gpu_devices': [{'id': '1002:73ff', 'name': 'RX 6600'}]}
    check('a machine nothing patches is told nothing',
          summary.patched_further(modern) == [], summary.patched_further(modern))

    # one line per family, however many cards of it are in the machine
    two_keplers = dict(kepler_machine, gpu_devices=[
        {'id': '10de:1180', 'name': 'GTX 680'}, {'id': '10de:1187', 'name': 'GTX 760'}])
    check('two cards of one family say it once',
          len(summary.patched_further(two_keplers)) == 1,
          summary.patched_further(two_keplers))


def the_about_page():
    """What the program says about itself has to be true of the program.

    Every number on it is counted from the tree, because a number typed into a
    sentence goes stale silently - this page carried "OpenCore 1.0.6" and "41
    kexts" while the tree held 1.0.5 and 42."""
    import inventory

    about = inventory.about()
    check('the OpenCore version is the vendored one',
          about['opencore'] == sorted(x.name for x in Path('vendor/opencore').iterdir()
                                      if x.is_dir())[-1], about['opencore'])
    check('the kext count is what the lock holds',
          about['kexts'] == len(ocgen.read_toml(Path('vendor/kexts.lock'))['kext']))
    check('and what is actually on disk agrees with it',
          about['shipped'] == about['kexts'], (about['shipped'], about['kexts']))
    check('the config count is the catalogue length',
          about['configs'] == len(ocgen.read_toml(
              Path('profiles/catalogue.toml'))['config']))

    # the whole point of the page
    check('every source area says what it covers and what it does not',
          all(s['covers'] and s['gap'] for s in about['sources']),
          [s['area'] for s in about['sources'] if not (s['covers'] and s['gap'])])
    check('every one names a kind the page explains',
          {s['kind'] for s in about['sources']}
          <= {'derived', 'measured', 'quoted', 'reported', 'none'},
          sorted({s['kind'] for s in about['sources']}))
    check('and the tally adds up to the areas',
          sum(about['tally'].values()) == len(about['sources']))

    # vendored programs, which the page carried and never drew
    check('the vendored programs are listed', len(about['tools']) >= 5,
          len(about['tools']))
    check('each with the licence its project states',
          all(t.get('license') for t in about['tools']),
          [t['path'] for t in about['tools'] if not t.get('license')])
    check('and the upstream it came from',
          all(t.get('upstream') for t in about['tools']))

    check('this repository names its own licence',
          about['licence'] and 'License' in about['licence'], about['licence'])

    # the sentence about the network used to say "both ACPI tools" while nine
    # programs travelled in the package, so it is counted now and not written
    source = Path('gui/Views/AboutView.axaml.cs').read_text()
    layout = Path('gui/Views/AboutView.axaml').read_text()
    check('the offline sentence counts what it claims',
          'about.Tools.Count' in source, 'about.Tools.Count' in source)
    check('and is not a fixed sentence in the layout',
          'ACPI tools travel' not in layout)
    check('and the weakest sources are drawn first', '["none"] = 0' in source)


if __name__ == '__main__':
    for section in (graphics, graphics_advice, audio_advice, storage, peripherals,
                    trackpad, framebuffer, boot_args, other_machine,
                    undecodable_output, scripted_answers, hardware_summary,
                    device_names, broadcom_wifi, detection_gaps,
                    xeons_that_name_their_generation,
                    a_wifi_download_is_the_file_that_was_recorded, provenance,
                    framebuffers, native_device_ids, field_reports, load_order,
                    smbus_trackpad, macos_window, card_readers, third_party,
                    usb_mapping, acpi_tables, the_windows_only_ways_this_broke,
                    unattended_ssdts, ssdt_flow, window_stays_open,
                    frozen_names, frozen_build, workflow_flags,
                    runner_independence, tables_match_sources,
                    front_end_protocol, machine_document, machine_name,
                    embedded_fonts, macos_registry, genuine_macs,
                    the_processor_bounds_it_too, graphics_and_the_range,
                    what_the_machine_calls_its_network, the_device_catalogue,
                    nvidia_by_family, what_the_two_programs_are_called,
                    the_vendored_opencore,
                    the_tools_a_window_can_drive,
                    the_recovery_it_can_fetch,
                    the_mac_a_config_pretends_to_be,
                    whether_recovery_can_land, a_mark_for_every_macos,
                    what_it_says_about_amd_integrated,
                    cards_somebody_else_drives,
                    the_community_registry,
                    community_drivers_into_an_efi,
                    the_window_updates_itself,
                    en0_and_iservices,
                    what_it_may_destroy,
                    what_a_person_changed,
                    what_comes_from_the_network,
                    what_goes_into_an_efi,
                    what_the_builder_does_with_an_answer,
                    haswell_cursor_patch,
                    a_stick_that_needs_no_network,
                    unplugged_with_its_questions_answered,
                    what_the_download_shows,
                    building_an_installer_image,
                    a_kext_that_stops_below_the_target,
                    what_it_looks_like_when_it_arrives,
                    what_to_show_the_igpu_as,
                    the_stick_it_writes_to,
                    what_oclp_restores, the_about_page,
                    what_the_readme_shows, what_the_guide_holds):
        print(f'\n{section.__name__}')
        section()
    print()
    if FAILED:
        sys.exit(f'{len(FAILED)} failed: {", ".join(FAILED)}')
    print('  all good')
