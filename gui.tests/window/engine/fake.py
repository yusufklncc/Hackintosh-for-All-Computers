"""A stand-in for the engine: what FAKE says, and nothing is touched but FAKE_DIR.

Each run is one line of FAKE_DIR/calls, so that what the window asked for can be
read, and not only what it then showed."""
import json
import os
import sys
import time

a = sys.argv[1:]
where, mode = os.environ['FAKE_DIR'], os.environ.get('FAKE', '').split(',')
with open(os.path.join(where, 'calls'), 'a', encoding='utf-8') as f:
    f.write(json.dumps(a) + '\n')


def opt(name):
    return a[a.index(name) + 1] if name in a else None


def out(doc):
    sys.stdout.write(json.dumps(doc) + '\n')
    sys.exit(0)


def emit(**event):
    sys.stdout.write(json.dumps(event) + '\n')
    sys.stdout.flush()


def wait(flag, most=20.0):
    """Until the test says so, by making a file: no test waits on a clock."""
    end = time.time() + most
    while not os.path.exists(os.path.join(where, flag)) and time.time() < end:
        time.sleep(0.02)


def stick(name):
    at = os.path.join(where, name)
    return {'device': name, 'key': 'key-of-' + name, 'name': name, 'size': '16 GB', 'bus': 'USB', 'mounted': [at],
            'scheme': 'GPT', 'ready': True, 'write_to': at, 'why': 'ok', 'fat': at, 'exfat': at, 'offline_why': ''}


report = opt('--machine')
if report and 'bad' in os.path.basename(report):
    if 'on-stdout' in mode:
        print('this is not a hardware report')
    else:
        sys.stderr.write('this is not a hardware report\n')
    sys.exit(1)
if '--describe' in a:
    if not report and 'slow' in mode:
        wait('first-may-end')
    out({'source': 'report' if report else 'this machine', 'profile': {'model': 'THE REPORT' if report else 'THIS PC', 'system': 'Windows'},
         'rows': [], 'macos': {'parts': []}, 'worth_showing': True, 'read': {}, 'oclp': []})
if '--usb-list' in a:
    out({'asked': True, 'trouble': '', 'erasable': True, 'recovery': 'com.apple.recovery.boot',
         'sticks': [stick('STICK-A'), stick('STICK-B')]})
if '--offline-list' in a:
    row = {'version': '1', 'build': '1', 'size': 1, 'boots': 'its own', 'steps': []}
    out({'macos': [dict(row, name='Tahoe'), dict(row, name='Ventura')], 'complaint': ''})
kind = opt('--inventory')
if kind == 'recovery':
    c = {'note': '', 'board': 'b', 'boards': 1}
    out({'folder': 'com.apple.recovery.boot', 'available': True, 'network': next((m for m in mode if m in ('no', 'cable', 'unknown')), 'ready'),
         'network_note': '', 'choices': [dict(c, version='26', name='Tahoe', label='Tahoe', fits=False, beyond='older graphics'),
                                         dict(c, version='13.1', name='Ventura', label='Ventura', fits=True, beyond='')]})
if kind == 'community':
    out({'projects': [{'name': 'Driver', 'repo': 'a/b', 'matches': bool(report), 'stage': 'experimental'}]})
if kind == 'efi':
    out({'complaint': None, 'smbios': 'MacBookPro14,1', 'kexts': [], 'community': []})
if '--recovery' in a:
    print('  10.0/700.0 MB |=    | 1.4% downloaded', flush=True)
    wait('download-may-end')
    if 'fail' in mode:
        print('the download stopped: no route to host')
        sys.exit(1)
    folder = os.path.join(opt('--recovery-to'), 'com.apple.recovery.boot')
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, 'BaseSystem.dmg'), 'w').write('x')
    sys.exit(0)
if '--usb-place' in a:
    if 'full' in mode:
        print('the stick is full')
        sys.exit(1)
    print('copied')
    sys.exit(0)
if '--protocol' in a:
    emit(t='hello', version=1)
    if 'crash' in mode:
        sys.stderr.write('Traceback (most recent call last):\nPermissionError: [Errno 13] denied\n')
        sys.exit(1)
    if 'stderr' in mode:
        sys.stderr.write('x\n' * 300000)
        sys.stderr.flush()
    if 'rc' in mode:
        emit(t='done', rc='a sentence', out=None)
        sys.exit(1)
    if 'asks' in mode or 'asks-after' in mode:
        if 'asks-after' in mode:
            emit(t='written', out=opt('--out'))
        emit(t='ask', id=1, question='Add a driver?', detected=None, options=[
            {'n': 1, 'value': 'no', 'label': 'No', 'detected': False}, {'n': 2, 'value': 'yes', 'label': 'Yes', 'detected': False}])
        sys.stdin.readline()
    emit(t='written', out=opt('--out'))
    emit(t='built', out=opt('--out'))
    emit(t='done', rc=0, out=None)
    sys.exit(0)
out({})
