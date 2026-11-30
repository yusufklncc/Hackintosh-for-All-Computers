"""Find the USB stick, and put the EFI and the installer on it.

Everything else here writes into a folder and stops. This is the only part that
touches a whole disk, so it is the only part that can destroy something, and it
is written to make that hard rather than convenient:

  * only removable, external, physical disks are ever listed. An internal drive
    is not "hidden" behind a warning, it is not in the list at all,
  * the disk this computer booted from is removed from that list by its own
    identifier, not by being assumed to be first,
  * the list is what naming works against: a device nobody was offered cannot
    be erased by typing it in,
  * and the check is made again at the moment of erasing, because somebody can
    unplug one stick and plug in another between reading and pressing.

Copying needs none of that and is the part most people want, so it is separate:
a stick that is already FAT32 needs no erasing at all.

    python3 tools/stick.py --list
    python3 tools/stick.py --place /Volumes/USB --efi build/EFI --recovery .
    python3 tools/stick.py --prepare disk4      # erases it, and says so twice

Not called usb.py. PyInstaller ships a hook for the PyPI package of that name,
and it fires on any module called `usb` - the frozen build died on it in CI,
in a traceback about pyusb that has nothing to do with anything here.
"""
import argparse
import hashlib
import json
import os
import plistlib
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import swapin
import sysenv  # noqa: F401  diskutil and ioreg are in /usr/sbin
import ui

BOLD, DIM, GREEN, YELLOW, RED, RESET = ui.colours(
    'bold', 'dim', 'green', 'yellow', 'red', 'reset')

RECOVERY = 'com.apple.recovery.boot'
# What OpenCore boots. A stick without this is not a boot disk, whatever else
# is on it, so the copy checks for it rather than trusting a folder name.
LOADER = Path('EFI') / 'BOOT' / 'BOOTx64.efi'


class _Late:
    """A command that was still going when it was stopped being waited for."""
    returncode = -1
    stdout = ''

    def __init__(self, seconds):
        self.stderr = (f'it had not finished after {seconds} seconds. It may have '
                       'started: look at the disk before doing anything else')


def _run(*command, seconds=60):
    """A command and its output, or None when it is not there to run."""
    if command[0] == 'powershell':
        # PowerShell writes a pipe in the console's code page: a volume called
        # Yaz\u0131l\u0131m came back undecodable and the whole list with it
        command = command[:-1] + ('[Console]::OutputEncoding = '
                                  '[System.Text.Encoding]::UTF8; ' + command[-1],)
    try:
        done = subprocess.run(command, capture_output=True, encoding='utf-8',
                              errors='replace', timeout=seconds)
    except subprocess.TimeoutExpired:
        return _Late(seconds)
    except (OSError, subprocess.SubprocessError):
        return None
    return done


def _sizeof(count):
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if count < 1024 or unit == 'TB':
            return f'{count:.0f} {unit}' if unit == 'B' else f'{count:.1f} {unit}'
        count /= 1024
    return ''


# --- what this computer booted from ------------------------------------------

# Where a running Linux has its system, whichever of these a disk carries. A live
# USB's root is an overlay that names no disk at all, so the medium's own mount
# point is what gives it away.
SYSTEM_MOUNTS = {'/', '/boot', '/boot/efi', '/efi', '/usr', '/var', '/home', '/etc/hosts',
                 '/nix', '/nix/store', '/sysroot', '[SWAP]', '/cdrom', '/isodevice',
                 '/mnt/live', '/lib/live/mount/medium'}
SYSTEM_UNDER = ('/run/live/', '/run/initramfs/', '/run/archiso/', '/run/miso/',
                '/run/media/live', '/run/rootfsbase', '/lib/live/', '/run/install/')


def _everywhere(node):
    """Every mount point of a disk and of everything on it, LUKS and LVM included."""
    got = [node.get('mountpoint')] + list(node.get('mountpoints') or [])
    for child in node.get('children') or []:
        got += _everywhere(child)
    return [m for m in got if m]


def _carries_system(disk):
    return any(m in SYSTEM_MOUNTS or m.startswith(SYSTEM_UNDER) for m in _everywhere(disk))


def _booted_disks():
    """The whole disks the running system is on, or None when it could not be told.

    Named, not guessed. "the first disk" and "the internal one" are both wrong
    on some machine somebody owns. More than one, because the disk a system says
    it is on is often not the one that can be erased: on APFS it is a container
    that diskutil makes up, and the disk under it is another name."""
    if sys.platform == 'darwin':
        got = _run('diskutil', 'info', '-plist', '/')
        if not got or got.returncode != 0:
            return None
        try:
            about = plistlib.loads(got.stdout.encode())
        except Exception:                          # noqa: BLE001 - shape unknown
            return None
        names = [about.get('ParentWholeDisk')] + [
            s.get('APFSPhysicalStore') if isinstance(s, dict) else s
            for s in about.get('APFSPhysicalStores') or []]
        found = {m.group(0) for m in (re.match(r'disk\d+', n) for n in names if n) if m}
        return found or None
    if sys.platform.startswith('linux'):
        tree = _lsblk()
        if tree is None:
            return None
        found = {d['name'] for d in tree if d.get('type') == 'disk' and _carries_system(d)}
        got = _run('findmnt', '-no', 'SOURCE', '/')
        if got and got.returncode == 0 and got.stdout.strip().startswith('/dev/'):
            # btrfs adds the subvolume: /dev/sdb2[/root]
            part = re.sub(r'\[.*\]$', '', got.stdout.strip().splitlines()[0])
            # -s walks down to what it is made of, through LUKS and LVM
            under = _run('lsblk', '-s', '-n', '-l', '-o', 'NAME,TYPE', part)
            if under and under.returncode == 0:
                found |= {row[0] for row in (line.split() for line in under.stdout.splitlines())
                          if len(row) == 2 and row[1] == 'disk'}
        return found
    if sys.platform.startswith('win'):
        got = _run('powershell', '-NoProfile', '-Command',
                   '(Get-Partition -DriveLetter '
                   '$env:SystemDrive.Substring(0,1)).DiskNumber')
        if got and got.returncode == 0 and got.stdout.strip().isdigit():
            return {got.stdout.strip()}
    return None


# --- the sticks ---------------------------------------------------------------

def _macos_sticks():
    """Whole disks diskutil calls external and physical, and nothing else."""
    got = _run('diskutil', 'list', '-plist', 'external', 'physical')
    if not got or got.returncode != 0:
        return []
    try:
        listed = plistlib.loads(got.stdout.encode()).get('WholeDisks', [])
    except Exception:                              # noqa: BLE001 - shape unknown
        return []
    out = []
    for device in listed:
        info = _run('diskutil', 'info', '-plist', f'/dev/{device}')
        if not info or info.returncode != 0:
            continue
        try:
            about = plistlib.loads(info.stdout.encode())
        except Exception:                          # noqa: BLE001
            continue
        # external and physical is diskutil's answer; these are ours, and they
        # are what stops a Thunderbolt drive somebody works off
        removable = bool(about.get('Removable') or about.get('Ejectable')
                         or about.get('RemovableMediaOrExternalDevice'))
        if (about.get('Internal') or not removable
                or about.get('BusProtocol') not in ('USB', 'Secure Digital', 'FireWire')):
            continue
        scheme, volumes = _macos_layout(device)
        out.append({
            'device': device,
            'name': (about.get('MediaName') or '').strip() or 'unnamed',
            'bytes': int(about.get('TotalSize') or 0),
            'bus': about.get('BusProtocol') or '',
            'removable': removable,
            # what it is, as opposed to what it is called now: disk4 is whatever
            # was plugged in fourth, and another disk gets the name when this one
            # is pulled out
            'marks': [about.get('MediaName'), about.get('TotalSize'),
                      about.get('DeviceTreePath'), about.get('DiskUUID')]
                     + [v.get('uuid') for v in volumes],
            'scheme': scheme,
            'volumes': volumes,
            'mounted': [v['mount'] for v in volumes if v['mount']],
        })
    return out


def _macos_layout(device):
    """(scheme, volumes) for one whole disk.

    The scheme comes off the whole disk and the filesystem off each partition,
    because "it is a USB stick" says nothing about either: a stick out of a
    camera is FAT32 under MBR and one out of a Mac is APFS under GPT."""
    got = _run('diskutil', 'list', '-plist', f'/dev/{device}')
    if not got or got.returncode != 0:
        return '', []
    try:
        listed = plistlib.loads(got.stdout.encode())
    except Exception:                              # noqa: BLE001
        return '', []
    scheme, volumes = '', []
    for disk in listed.get('AllDisksAndPartitions', []):
        if disk.get('DeviceIdentifier') != device:
            continue
        scheme = disk.get('Content') or ''
        for part in disk.get('Partitions', []) or []:
            about = _run('diskutil', 'info', '-plist',
                         f"/dev/{part['DeviceIdentifier']}")
            kind, named, size, free, uuid = '', '', 0, 0, ''
            if about and about.returncode == 0:
                try:
                    read = plistlib.loads(about.stdout.encode())
                    kind = read.get('FilesystemType') or ''
                    named = read.get('FilesystemName') or ''
                    size = read.get('VolumeSize') or read.get('Size') or 0
                    free = read.get('FreeSpace') or 0
                    uuid = read.get('VolumeUUID') or read.get('DiskUUID') or ''
                except Exception:                  # noqa: BLE001
                    pass
            volumes.append({
                'name': part.get('VolumeName') or '',
                'fs': kind, 'called': named,
                'bytes': int(size or 0), 'free': int(free or 0),
                'mount': part.get('MountPoint') or '', 'uuid': uuid,
            })
    return scheme, volumes


def _macos_mounts(device):
    return [v['mount'] for v in _macos_layout(device)[1] if v['mount']]


def _mounted_soon(device, want=1, tries=10):
    """The mounts, once they are there: diskutil answers before the last of them."""
    for n in range(tries):
        got = _macos_mounts(device)
        if len(got) >= want:
            return got
        time.sleep(0.5)
    return got


# FSVER, FSSIZE and FSAVAIL are newer than lsblk itself: asking for them on an
# older util-linux fails the whole command, and a stick list that came back
# empty because of a column name is indistinguishable from no stick at all.
LSBLK_FULL = ('NAME,SIZE,RM,TRAN,MODEL,TYPE,MOUNTPOINT,FSTYPE,FSVER,FSSIZE,'
              'FSAVAIL,PTTYPE,LABEL,SERIAL,UUID')
LSBLK_PLAIN = 'NAME,SIZE,RM,TRAN,MODEL,TYPE,MOUNTPOINT,FSTYPE,PTTYPE,LABEL,SERIAL,UUID'


def _on(flag):
    """lsblk's yes and no. util-linux before 2.33 writes them as the strings "1"
    and "0", and "0" is true to Python: every internal disk was removable."""
    return flag in (True, 1, '1', 'true')


def _lsblk():
    """lsblk's tree of disks, or None when it did not answer."""
    for columns in (LSBLK_FULL, LSBLK_PLAIN):
        # without the size columns the verdict has less to go on, which is
        # better than no list
        got = _run('lsblk', '-J', '-b', '-o', columns)
        if got and got.returncode == 0:
            try:
                return json.loads(got.stdout).get('blockdevices', [])
            except json.JSONDecodeError:
                return None
    return None


def _linux_sticks():
    tree = _lsblk()
    if tree is None:
        return []
    out = []
    for disk in tree:
        if disk.get('type') != 'disk':
            continue
        removable = _on(disk.get('rm')) or disk.get('tran') == 'usb'
        if not removable:
            continue
        def _vol(p):
            # FSVER is FAT12/FAT16/FAT32 where FSTYPE is only ever "vfat", and
            # the difference is the whole answer: a 1 MB FAT12 helper is not a
            # partition an installer fits on
            return {'name': p.get('label') or '', 'fs': p.get('fstype') or '',
                    'called': p.get('fsver') or p.get('fstype') or '',
                    'bytes': int(p.get('fssize') or 0),
                    'free': int(p.get('fsavail') or 0),
                    'mount': p.get('mountpoint') or '', 'uuid': p.get('uuid') or ''}

        volumes = [_vol(p) for p in disk.get('children', []) or []]
        if not volumes and disk.get('fstype'):     # formatted with no table
            volumes = [_vol(disk)]
        out.append({
            'device': disk['name'],
            'name': (disk.get('model') or '').strip() or 'unnamed',
            'bytes': int(disk.get('size') or 0),
            'bus': disk.get('tran') or '',
            'removable': removable,
            'marks': [disk.get('model'), disk.get('size'), disk.get('serial')]
                     + [v['uuid'] for v in volumes],
            'scheme': disk.get('pttype') or '',
            'volumes': volumes,
            'mounted': [v['mount'] for v in volumes if v['mount']],
        })
    return out


def _windows_sticks():
    script = ("$disks = @(Get-Disk | Where-Object BusType -eq 'USB' | "
              "ForEach-Object { $d = $_; "
              "$v = @(Get-Partition -DiskNumber $d.Number -ErrorAction SilentlyContinue "
              "| Where-Object DriveLetter | ForEach-Object { "
              "$vol = Get-Volume -DriveLetter $_.DriveLetter "
              "-ErrorAction SilentlyContinue; "
              "[pscustomobject]@{ name = $vol.FileSystemLabel; "
              "fs = $vol.FileSystem; called = $vol.FileSystem; "
              "bytes = $vol.Size; free = $vol.SizeRemaining; uuid = $vol.UniqueId; "
              "mount = \"$($_.DriveLetter):\\\" } }); "
              "[pscustomobject]@{ device = \"$($d.Number)\"; "
              "name = $d.FriendlyName; bytes = $d.Size; bus = 'USB'; "
              "marks = @($d.SerialNumber, $d.UniqueId); "
              "scheme = \"$($d.PartitionStyle)\"; "
              "volumes = $v } }); "
              # @() because one disk serialises as an object and two as a list,
              # and -AsArray is PowerShell 7 while Windows ships 5.1 - asking
              # for it there fails the whole command and the list comes back
              # empty with nothing said
              "ConvertTo-Json -InputObject @($disks) -Depth 4")
    got = _run('powershell', '-NoProfile', '-Command', script)
    if not got or got.returncode != 0:
        return []
    try:
        listed = json.loads(got.stdout or '[]')
    except json.JSONDecodeError:
        return []
    if isinstance(listed, dict):        # one disk, not a list of one
        listed = [listed]
    out = []
    for disk in listed:
        volumes = [{'name': v.get('name') or '', 'fs': (v.get('fs') or '').lower(),
                    'called': v.get('called') or '',
                    'bytes': int(v.get('bytes') or 0),
                    'free': int(v.get('free') or 0),
                    'mount': v.get('mount') or '', 'uuid': v.get('uuid') or ''}
                   for v in (disk.get('volumes') or [])]
        out.append({
            'device': str(disk.get('device')),
            'name': (disk.get('name') or '').strip() or 'unnamed',
            'bytes': int(disk.get('bytes') or 0),
            'bus': 'USB',
            'removable': True,
            'marks': [disk.get('name'), disk.get('bytes')] + list(disk.get('marks') or [])
                     + [v['uuid'] for v in volumes],
            'scheme': disk.get('scheme') or '',
            'volumes': volumes,
            'mounted': [v['mount'] for v in volumes if v['mount']],
        })
    return out


# What FAT32 is called by the three things that report it. OpenCore's loader
# lives on a FAT partition; nothing else on a stick can hold it.
FAT = {'msdos', 'vfat', 'fat32', 'fat'}
# and the scheme the guide expects. A FAT32 stick under MBR boots on most
# firmware, so this is a remark rather than a refusal.
GPT = {'guid_partition_scheme', 'gpt'}
# What has to fit: a recovery is about 700 MB and an EFI about 10. Below this
# there is no point offering to copy, and saying so beats a copy that stops
# halfway through a 900 MB image.
ROOM = 1024 * 1024 * 1024


def verdict(stick):
    """Whether this stick can be written to as it stands, and why.

    The question people actually have is "do I need to format this?", and the
    answer is not "it is a USB stick". A stick out of a camera is FAT32 under
    MBR; one out of a Mac is APFS under GPT; one Rufus has been near has a 1 MB
    FAT12 helper partition beside an exFAT one, and calling that ready sends an
    installer at a partition with 26 KB free."""
    gpt = (stick.get('scheme') or '').lower() in GPT
    volumes = stick.get('volumes', [])
    named = ', '.join(sorted({(v.get('called') or v.get('fs') or 'unformatted')
                              for v in volumes})) or 'nothing'

    fat = [v for v in volumes if (v.get('fs') or '').lower() in FAT]
    # FAT12 and FAT16 are FAT, and neither is what OpenCore wants or big
    # enough to matter. Where the filesystem's own name says which, believe it.
    wide = [v for v in fat if 'FAT12' not in (v.get('called') or '').upper()
            and 'FAT16' not in (v.get('called') or '').upper()]
    if not fat:
        return False, '', (f'this holds {named}, and OpenCore boots from a FAT32 '
                           f'partition. It has to be erased and formatted first.')
    if not wide:
        small = ', '.join(sorted({v.get('called') or 'FAT' for v in fat}))
        return False, '', (f'the only FAT partition on it is {small} - a helper '
                           f'partition, not one an EFI and an installer fit on. '
                           f'It has to be erased and formatted first.')

    mounted = [v for v in wide if v.get('mount')]
    if not mounted:
        return False, '', ('the FAT32 partition on it is not mounted, so there is '
                           'nowhere to copy to. Mount it, or format the stick.')
    # the roomiest, because a stick can carry more than one and the small one
    # is never the one meant
    best = max(mounted, key=lambda v: v.get('free') or 0)
    where = best['mount']
    room = best.get('free') or 0
    beside = (f" It is one of {len(volumes)} partitions on the stick."
              if len(volumes) > 1 else '')

    if room < ROOM:
        return False, '', (f'{best["name"] or where} is FAT32 but has '
                           f'{_sizeof(room)} free, and a recovery installer is '
                           f'about 700 MB.{beside} Erase the stick, or clear it.')
    if gpt:
        return True, where, (f'FAT32 under GPT with {_sizeof(room)} free: ready as '
                             f'it is, nothing to erase.{beside}')
    return True, where, (f"FAT32 with {_sizeof(room)} free, so this can be written "
                         f"to - though the partition scheme is "
                         f"{stick.get('scheme') or 'unknown'} rather than GPT, "
                         f"which is what the guide expects.{beside}")


def sticks():
    """Every disk this may write to, with the boot disk taken out.

    An empty list means no removable disk was found, which on a laptop with
    nothing plugged in is the right answer and not a failure."""
    finder = {'darwin': _macos_sticks}.get(sys.platform)
    if finder is None:
        finder = _linux_sticks if sys.platform.startswith('linux') else (
            _windows_sticks if sys.platform.startswith('win') else None)
    if finder is None:
        return []
    booted = _booted_disks()
    if booted is None:
        # it could not be told which disk this computer is running from, so
        # there is none that is known not to be it
        return []
    out = []
    for stick in finder():
        if stick['device'] in booted:
            continue
        stick['size'] = _sizeof(stick['bytes'])
        stick['key'] = _key(stick)
        stick.pop('marks', None)         # serial numbers: they stay here
        stick['ready'], stick['write_to'], stick['why'] = verdict(stick)
        stick['fat'], stick['exfat'], stick['offline_why'] = offline_volumes(stick)
        out.append(stick)
    return sorted(out, key=lambda s: s['device'])


def _key(stick):
    """One word for which disk this is, whatever it is called at the moment."""
    said = '|'.join(str(m or '') for m in [stick['bytes']] + list(stick.get('marks') or []))
    return hashlib.sha256(said.encode('utf-8', 'replace')).hexdigest()[:24]


def offered(device, key=None):
    """The stick by that name, but only if it was in the list.

    Read again rather than remembered: between somebody being shown a list and
    pressing the button, a stick can be pulled out and another put in. And read
    by what it is: the one put in gets the name of the one pulled out, so a name
    that still answers proves nothing. key is the one the list gave."""
    asked = (device or '').strip().removeprefix('/dev/')
    for stick in sticks():
        if stick['device'] == asked:
            return stick if key in (None, stick['key']) else None
    return None


def holding(volume, key):
    """The listed stick a mounted volume is on, if it is the one key names."""
    for stick in sticks():
        if stick['key'] == key and any(
                m and os.path.normpath(m) == os.path.normpath(str(volume))
                for m in stick['mounted']):
            return stick
    return None


# --- putting the folders on it -------------------------------------------------

def place(volume, efi=None, recovery=None):
    """Copy an EFI folder and a recovery folder to the root of a volume.

    Returns (written, complaint). Both are optional: a stick that already has
    one of them and needs the other is an ordinary thing."""
    root = Path(volume).expanduser()
    if not root.is_dir():
        return [], f'{root} is not a folder this can write to'
    written = []

    if efi:
        complaint = swapin.place_efi(efi, root)
        if complaint:
            return [], complaint
        written.append(('EFI', sum(f.stat().st_size for f in (root / 'EFI').rglob('*')
                                   if f.is_file())))

    if recovery:
        source = Path(recovery).expanduser()
        if source.name != RECOVERY and (source / RECOVERY).is_dir():
            source = source / RECOVERY
        if not any(source.glob('BaseSystem.*')):
            return written, (f'{source} holds no BaseSystem, so there is no '
                             'installer here to copy')
        target = root / RECOVERY
        if swapin.same(source, target):
            return written, (f'{source} is the recovery already on that volume, so '
                             'there is nothing to copy')
        try:
            swapin.copy(source, target)
        except OSError as exc:
            return written, (f'the recovery could not be copied ({exc}); the one that '
                             'was there, if any, is as it was')
        written.append((RECOVERY, sum(f.stat().st_size for f in target.rglob('*')
                                      if f.is_file())))

    if not written:
        return [], 'nothing was named to copy'
    return written, None


def bootable(volume):
    """Whether what is on this volume would boot, said as a fact not a hope."""
    root = Path(volume).expanduser()
    return (root / LOADER).exists()


# --- erasing it ----------------------------------------------------------------

# The offline stick: OpenCore and a recovery on FAT32, the full installer and
# UnPlugged.command on ExFAT. Sizes and the cluster limit are UnPlugged's own,
# quoted in data/unplugged.toml.
OFFLINE = ('OPENCORE', 'UNPLUGGED')
EXFAT = {'exfat'}


def _offline_rules():
    import ocgen
    return ocgen.read_toml(Path('data/unplugged.toml'))['layout']


def offline_volumes(stick):
    """(FAT32 mount, ExFAT mount, why) for a stick laid out for UnPlugged.

    Either mount is None when the stick does not have it yet, and why says
    what is missing - the same answer whichever system did the formatting."""
    volumes = stick.get('volumes', [])
    # as verdict() does: a helper partition is FAT too. Rufus leaves a 1 MB FAT12
    # one beside an ExFAT one and Ventoy a 32 MB one, which is this layout in
    # everything but that the recovery and the EFI do not fit - and theirs is
    # the loader that would be replaced
    least = _offline_rules()['fat32_mb'] * 10 ** 6 * 0.8
    fat = [v for v in volumes if (v.get('fs') or '').lower() in FAT and v.get('mount')
           and not any(k in (v.get('called') or '').upper() for k in ('FAT12', 'FAT16'))
           and (v.get('bytes') or 0) >= least]
    # by its name too: what is typed in recovery is /Volumes/UNPLUGGED/install.sh
    big = [v for v in volumes if (v.get('fs') or '').lower() in EXFAT and v.get('mount')
           and (v.get('name') or '').upper() == OFFLINE[1]]
    fat_at = max(fat, key=lambda v: v.get('free') or 0)['mount'] if fat else None
    big_at = max(big, key=lambda v: v.get('free') or 0)['mount'] if big else None
    if fat_at and big_at:
        return fat_at, big_at, 'a mounted FAT32 partition and a mounted ExFAT one'
    missing = ' and '.join(x for x, have in (('a mounted FAT32 partition', fat_at),
                                              ('a mounted ExFAT partition', big_at))
                           if not have)
    return fat_at, big_at, f'it needs {missing}; erase it for an offline install'


def prepare(device, key, label='USB', offline=False):
    """Erase a stick under GPT. Returns (mount, complaint).

    One FAT32 partition, or with offline=True the two UnPlugged wants: about a
    gigabyte of FAT32 for OpenCore and a recovery, and ExFAT on the rest for the
    installer. For offline the mount returned is the list of both.

    This destroys what is on it. The device has to be one `sticks()` offered at
    the moment this runs, and the same one: key is what the list gave for it. A
    minute ago is not enough, and neither is the name."""
    if not key:
        return None, 'which disk this is was not said, so nothing will be erased'
    stick = offered(device)
    if stick is None:
        return None, (f'{device} is not one of the removable disks this can '
                      'write to, so it will not be erased')
    if stick['key'] != key:
        return None, (f"{device} is now {stick['name']}, {stick['size']} - not the disk "
                      'that was chosen. Nothing was erased; look at the list again')
    if offline:
        return _prepare_offline(stick)

    if sys.platform == 'darwin':
        done = _run('diskutil', 'eraseDisk', 'MS-DOS', label, 'GPT',
                    f'/dev/{stick["device"]}', seconds=900)
        if done is None or done.returncode != 0:
            return None, _said(done)
        return _mounted_soon(stick['device'])[:1], None
    if sys.platform.startswith('linux'):
        return None, ('erasing a disk needs root on Linux, and this does not ask '
                      f'for it. Run: sudo sgdisk --zap-all /dev/{stick["device"]} '
                      f'&& sudo sgdisk -n 1:0:0 -t 1:0700 /dev/{stick["device"]} '
                      f'&& sudo mkfs.vfat -F 32 -n {label} /dev/{_part(stick["device"], 1)}')
    if sys.platform.startswith('win'):
        return None, ('erasing a disk needs an administrator on Windows, and '
                      'this is not running as one. Open diskpart as '
                      f'administrator: select disk {stick["device"]}, clean, '
                      'convert gpt, create partition primary'
                      # Windows formats FAT32 up to 32 GB and refuses above it,
                      # after clean has already emptied the disk
                      + (' size=30000, ' if stick['bytes'] > 32 * 10 ** 9 else ', ')
                      + f'format fs=fat32 quick label={label}, assign')
    return None, f'no way to erase a disk on {sys.platform}'


def _part(device, n):
    """sdb1, but mmcblk0p1: a name that ends in a digit takes a p."""
    return f'{device}p{n}' if device[-1:].isdigit() else f'{device}{n}'


def _prepare_offline(stick):
    rules = _offline_rules()
    small, big = OFFLINE
    fat_mb = rules['fat32_mb']
    # ExFAT's cluster has to be 1024 KB or less for macOS to mount it; 128 KB is
    # what Windows and macOS choose for a stick this size anyway, and saying it
    # outright means a large stick does not get a larger default
    if stick.get('bytes') and stick['bytes'] < rules['min_stick_gb'] * 1000**3 * 0.9:
        return None, (f"{stick['size']} is too small: UnPlugged asks for a "
                      f"{rules['min_stick_gb']} GB stick or larger, and the "
                      f'installer alone is 13 GB or more')
    dev = stick['device']
    if sys.platform == 'darwin':
        done = _run('diskutil', 'partitionDisk', f'/dev/{dev}', 'GPT',
                    'MS-DOS', small, f'{fat_mb}M', 'ExFAT', big, 'R', seconds=900)
        if done is None or done.returncode != 0:
            return None, _said(done)
        return _mounted_soon(dev, 2), None
    if sys.platform.startswith('linux'):
        return None, ('erasing a disk needs root on Linux, and this does not ask '
                      f'for it. Run: sudo sgdisk --zap-all /dev/{dev} '
                      f'&& sudo sgdisk -n 1:0:+{fat_mb}M -t 1:0700 -n 2:0:0 -t 2:0700 /dev/{dev} '
                      f'&& sudo mkfs.vfat -F 32 -n {small} /dev/{_part(dev, 1)} '
                      f'&& sudo mkfs.exfat -c 128K -L {big} /dev/{_part(dev, 2)}')
    if sys.platform.startswith('win'):
        return None, ('erasing a disk needs an administrator on Windows, and '
                      'this is not running as one. Open diskpart as '
                      f'administrator: select disk {dev}, clean, convert gpt, '
                      f'create partition primary size={fat_mb}, '
                      f'format fs=fat32 quick label={small}, assign, '
                      'create partition primary, '
                      f'format fs=exfat quick unit=128K label={big}, assign')
    return None, f'no way to erase a disk on {sys.platform}'


def _said(done):
    if done is None:
        return 'the tool that does this is not on this machine'
    for stream in (done.stderr, done.stdout):
        if (stream or '').strip():
            return (stream or '').strip().splitlines()[-1]
    return f'it exited {done.returncode}'


def asked():
    """Whether the thing that lists disks here answered at all.

    An empty list means no removable disk. It used to also mean the command
    failed - a PowerShell flag that only exists in a version Windows does not
    ship - and those are not the same thing to tell somebody."""
    if sys.platform == 'darwin':
        got = _run('diskutil', 'list', '-plist')
        return (got is not None and got.returncode == 0,
                'diskutil did not answer')
    if sys.platform.startswith('linux'):
        return _lsblk() is not None, 'lsblk did not answer'
    if sys.platform.startswith('win'):
        got = _run('powershell', '-NoProfile', '-Command',
                   'ConvertTo-Json -InputObject @(Get-Disk | Select-Object Number)')
        return (got is not None and got.returncode == 0,
                'Get-Disk did not answer; it needs the Storage module')
    return False, f'nothing here lists disks on {sys.platform}'


def document():
    """The list as a front end reads it, with what it is allowed to do.

    `erasable` is not a guess about permissions: it is what prepare() would do
    on this system, so a window can grey a button out instead of offering one
    that always fails."""
    answered, why = asked()
    booted = _booted_disks()
    if answered and booted is None:
        answered, why = False, ('which disk this computer is running from could not '
                                'be told, so none is offered')
    return {
        't': 'sticks',
        'platform': sys.platform,
        # so that "none plugged in" and "could not ask" read differently
        'asked': answered,
        'trouble': '' if answered else why,
        'booted': ', '.join(sorted(booted)) if booted else None,
        'erasable': sys.platform == 'darwin',
        'recovery': RECOVERY,
        'sticks': sticks(),
    }


# --- the console ---------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--list', action='store_true',
                    help='the removable disks this could write to')
    ap.add_argument('--place', metavar='VOLUME',
                    help='copy onto a stick that is already formatted')
    ap.add_argument('--efi', help='the EFI folder to copy')
    ap.add_argument('--recovery', help='the folder holding com.apple.recovery.boot')
    ap.add_argument('--prepare', metavar='DEVICE',
                    help='ERASE this disk and format it FAT32 under GPT')
    ap.add_argument('--offline', action='store_true',
                    help='with --prepare: FAT32 for OpenCore and ExFAT for the '
                         'full installer, the layout UnPlugged needs')
    ap.add_argument('--yes', action='store_true',
                    help='answer the erase confirmation, for scripting')
    ap.add_argument('--key', help='which disk it is, as --list and the window give it')
    a = ap.parse_args(argv)

    if a.prepare:
        if a.yes and not a.key:
            print(f'{YELLOW}--yes needs --key: without a question asked, the key is what '
                  f'says this is the disk that was meant{RESET}')
            return 1
        stick = offered(a.prepare, a.key)
        if stick is None and a.key and offered(a.prepare):
            print(f'{YELLOW}{a.prepare} is another disk now, not the one that was '
                  f'chosen. Nothing was erased{RESET}')
            return 1
        if stick is None:
            print(f'{YELLOW}{a.prepare} is not one of the removable disks this '
                  f'can write to{RESET}')
            print(f'{DIM}  --list says which are{RESET}')
            return 1
        print(f'{RED}{BOLD}This erases everything on it.{RESET}')
        print(f"  {stick['device']}  {stick['name']}  {stick['size']}"
              + (f"  mounted at {', '.join(stick['mounted'])}"
                 if stick['mounted'] else ''))
        if not a.yes:
            # the name, not "y". A stick is picked out by what it says on it,
            # and a habit of pressing y is exactly what this is guarding
            typed = input(f"  type {stick['device']} to go ahead: ").strip()
            if typed != stick['device']:
                print(f'{DIM}  nothing was erased{RESET}')
                return 1
        mount, complaint = prepare(stick['device'], stick['key'], offline=a.offline)
        if complaint:
            print(f'{YELLOW}  {complaint}{RESET}')
            return 1
        shown = ', '.join(m for m in mount or [] if m)
        print(f'{GREEN}  erased and formatted{RESET}'
              + (f', mounted at {shown}' if shown else ''))
        return 0

    if a.place:
        if a.key and not holding(a.place, a.key):
            print(f'{YELLOW}{a.place} is not on the stick that was chosen any more. '
                  f'Nothing was copied; look at the list again{RESET}')
            return 1
        written, complaint = place(a.place, a.efi, a.recovery)
        if complaint:
            print(f'{YELLOW}{complaint}{RESET}')
            return 1
        print(f'{BOLD}Written to {a.place}{RESET}')
        for name, size in written:
            print(f'  {name:28} {_sizeof(size)}')
        if bootable(a.place):
            print(f'{GREEN}  {LOADER} is there, so this stick boots{RESET}')
        else:
            print(f'{YELLOW}  no {LOADER} here yet - copy the EFI folder too, '
                  f'or this will not boot{RESET}')
        return 0

    found = sticks()
    print(f'{BOLD}Removable disks{RESET}')
    if not found:
        print(f'{DIM}  none. Plug one in, or the disk you mean is not removable '
              f'- this only ever lists removable, external, physical disks, and '
              f'never the one this computer booted from.{RESET}')
        return 0
    for stick in found:
        mark = f'{GREEN}ready{RESET}' if stick['ready'] else f'{YELLOW}format{RESET}'
        print(f"  {stick['device']:10} {stick['name'][:28]:30} {stick['size']:>10}"
              f"  {mark}")
        print(f"{DIM}             {stick['why']}{RESET}")
        print(f"{DIM}             key {stick['key']}{RESET}")
        if stick['write_to']:
            print(f"{DIM}             write to {stick['write_to']}{RESET}")
    print(f'{DIM}\n  The disk this computer booted from is not in this list, and '
          f'cannot be.{RESET}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
