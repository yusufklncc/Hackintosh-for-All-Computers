"""Putting a folder where another one is, without losing the other one.

Three places here replaced a folder by deleting it and copying over the hole:
the build, the stick and the installer image. Whatever went wrong in between - a
full disk, a stick pulled out, a source that was the target - the old folder was
gone already, and whatever else had been in it was gone either way. An EFI
partition holds other systems' boot files in the same EFI folder, so "whatever
else" was Windows.

So nothing is deleted until what replaces it is whole, a folder with anything in
it that this did not put there is refused rather than emptied, and a failure
leaves what was there as it was.
"""
import os
import shutil
from pathlib import Path

# What an OpenCore EFI folder holds at its top. Anything else in one belongs to
# another system, or to the person.
EFI_PARTS = {'boot', 'oc'}
# what the systems leave in any folder somebody has looked at
LITTER = {'.ds_store', 'desktop.ini', 'thumbs.db', '.spotlight-v100', '.fseventsd',
          '.trashes', 'system volume information', '.localized'}


def _litter(name):
    return name.lower() in LITTER or name.startswith('._')


def foreign(efi):
    """What is in an EFI folder that is not OpenCore's, sorted."""
    efi = Path(efi)
    if not efi.is_dir():
        return []
    return sorted(p.name for p in efi.iterdir()
                  if p.name.lower() not in EFI_PARTS and not _litter(p.name))


def not_ours(efi):
    """A sentence when an EFI folder must not be replaced, or None."""
    efi = Path(efi)
    if efi.is_symlink():
        return f'{efi} is a link to somewhere else, so it is left alone'
    if efi.exists() and not efi.is_dir():
        return f'{efi} is a file, not a folder'
    found = foreign(efi)
    if not found:
        return None
    shown = ', '.join(found[:6]) + (f' and {len(found) - 6} more' if len(found) > 6 else '')
    return (f'{efi} holds {shown}, which is not part of an OpenCore EFI and would be '
            'lost. Nothing was changed: pick another folder, or move it out first')


def same(one, other):
    """Whether one path is the other, or is inside it."""
    one, other = Path(one).resolve(), Path(other).resolve()
    try:
        if one.exists() and other.exists() and os.path.samefile(one, other):
            return True
    except OSError:
        pass
    return other in one.parents or one in other.parents


def _free(target, word):
    """A name beside the target that nothing has."""
    for n in range(1000):
        name = target.with_name(f'.{target.name}.{word}' + (f'-{n}' if n else ''))
        if not os.path.lexists(name):
            return name
    raise OSError(f'no free name beside {target}')


def into(target, fill, keep=None):
    """Make `target` be what `fill(folder)` writes. Returns where the old one is.

    fill gets an empty folder beside the target. Only when it has returned is
    the old folder moved aside and the new one moved in; if that fails the old
    one is moved back. keep names a folder the old one is kept as; without it
    the old one is deleted, last.
    """
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    fresh, aside = _free(target, 'new'), None
    try:
        fresh.mkdir()
        fill(fresh)
    except BaseException:
        shutil.rmtree(fresh, ignore_errors=True)
        raise
    try:
        if target.exists():
            aside = _free(target, 'old')
            os.rename(target, aside)
        os.rename(fresh, target)
    except BaseException:
        if aside is not None and aside.exists() and not target.exists():
            os.rename(aside, target)
        shutil.rmtree(fresh, ignore_errors=True)
        raise
    if aside is None:
        return None
    if keep is None:
        shutil.rmtree(aside, ignore_errors=True)
        return None
    keep = Path(keep)
    if os.path.lexists(keep):
        # one generation is kept. Only an OpenCore EFI is written over: anything
        # else of that name is somebody's, and the old one takes another name
        if not_ours(keep):
            keep = next(k for k in (keep.with_name(f'{keep.name}-{n}') for n in range(2, 1000))
                        if not os.path.lexists(k))
        else:
            shutil.rmtree(keep)
    os.rename(aside, keep)
    return keep


def copy(source, target, keep=None):
    """into(), filled with a copy of a folder."""
    return into(target, lambda fresh: shutil.copytree(source, fresh, dirs_exist_ok=True), keep)


def place_efi(efi, root):
    """The EFI folder at the root of a volume. A complaint, or None."""
    source = Path(efi).expanduser()
    if source.name.upper() != 'EFI' and (source / 'EFI').is_dir():
        source = source / 'EFI'          # somebody named the folder above it
    if not (source / 'BOOT' / 'BOOTx64.efi').exists():
        return (f'{source} has no BOOT/BOOTx64.efi in it, so it is not an EFI '
                'folder OpenCore would boot')
    target = Path(root) / 'EFI'
    if same(source, target):
        return (f'{source} is the EFI already on that volume, so there is nothing to '
                'copy. Choose the one the builder wrote')
    complaint = not_ours(target)
    if complaint:
        return complaint
    need = sum(f.stat().st_size for f in source.rglob('*') if f.is_file())
    free = shutil.disk_usage(root).free
    # both are there for a moment: that is what makes a failure harmless
    if free < need + 4 * 1024 * 1024:
        return (f'{root} has {free // 10 ** 6} MB free and the EFI is {need // 10 ** 6} MB. '
                'Nothing was changed')
    try:
        copy(source, target)
    except OSError as exc:
        return f'the EFI could not be copied ({exc}); what was on {root} is as it was'
    return None
