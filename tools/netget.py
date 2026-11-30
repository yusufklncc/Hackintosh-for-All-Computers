"""Reading something from the network, the same way everywhere here.

Three things were wrong with each tool doing it by itself, and none of them
showed on the machine it was written on:

* The packaged program's Python looks for the certificates it trusts where the
  Python it was built with keeps them, /Library/Frameworks/Python.framework. A
  Mac without that Python installed has none there, so every download failed -
  and gibMacOS, which finds none either, turned checking off and went on.
* A connection cut in the middle raises something that is neither an OSError
  nor a URLError, so it ended the program instead of the download.
* What was downloaded was kept in the program's own folder, which is read-only
  in an AppImage and breaks the signature of a .app.
"""
import http.client
import os
import ssl
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

# Where the systems keep them, in one file. macOS has the first on every
# version; the rest are Debian, Fedora, openSUSE, Alpine and their families.
ROOTS = ('/etc/ssl/cert.pem', '/etc/ssl/certs/ca-certificates.crt',
         '/etc/pki/tls/certs/ca-bundle.crt', '/etc/ssl/ca-bundle.pem',
         '/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem', '/etc/pki/tls/cacert.pem')


def ensure_roots(env=os.environ, paths=None, candidates=ROOTS):
    """Point OpenSSL at the system's certificates when its own are not there.

    By the variable OpenSSL itself reads, so that what is not ours - macrecovery,
    and urllib under it - is covered too. One that is set is somebody's decision.
    Windows needs none of this: Python reads its certificate store."""
    if sys.platform.startswith('win') or env.get('SSL_CERT_FILE') or env.get('SSL_CERT_DIR'):
        return env.get('SSL_CERT_FILE')
    have = paths or ssl.get_default_verify_paths()
    # get_default_verify_paths gives None for what does not exist, and a folder
    # that exists and is empty for a capath, which trusts nobody
    if have.cafile or (have.capath and any(Path(have.capath).iterdir())):
        return None
    for c in candidates:
        if os.path.isfile(c):
            env['SSL_CERT_FILE'] = c
            return c
    return None


def context():
    """A TLS context that checks, with somebody to check against. Never one that does not."""
    ensure_roots()
    return ssl.create_default_context()


def read(request, timeout=120, opener=None):
    """The whole body, or an OSError. A URLError is one, and so is everything here."""
    opener = opener or (lambda r: urllib.request.urlopen(r, timeout=timeout, context=context()))
    try:
        with opener(request) as r:
            body = r.read()
            said = r.headers.get('Content-Length') if getattr(r, 'headers', None) else None
    except http.client.HTTPException as exc:
        raise urllib.error.URLError(f'the connection was cut ({type(exc).__name__})') from exc
    if said and said.isdigit() and not (r.headers.get('Content-Encoding')) and len(body) != int(said):
        raise urllib.error.URLError(f'the connection was cut: {len(body)} of {said} bytes came')
    return body


def verified(downloader):
    """Make a vendored corpnewt downloader check who it is talking to.

    It looks for the certificates where its Python was built with them, and
    finding none it turns checking off and goes on. What gibMacOS reads that way
    is Apple's catalog: the addresses, the sizes and the hashes that everything
    downloaded afterwards is checked against."""
    made = downloader.Downloader.__init__

    def init(self, *args, **kw):
        made(self, *args, **kw)
        self.ssl_context = context()
    downloader.Downloader.__init__ = init


def cache(name, env=os.environ, platform=None):
    """A folder of this program's own to keep a download in, that can be written."""
    platform = platform or sys.platform
    home = Path(env.get('HOME') or env.get('USERPROFILE') or Path.home())
    if platform == 'darwin':
        root = home / 'Library' / 'Caches' / 'Hackintosh EFI Builder'
    elif platform.startswith('win'):
        root = Path(env.get('LOCALAPPDATA') or home / 'AppData' / 'Local') / 'Hackintosh EFI Builder' / 'cache'
    else:
        root = Path(env.get('XDG_CACHE_HOME') or home / '.cache') / 'hackintosh-efi-builder'
    folder = root / name
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=folder):
            pass
        return folder
    except OSError:
        # a home that cannot be written to. Gone when the session is, and the
        # download with it, which is slower and nothing worse
        return Path(tempfile.gettempdir()) / f'hackintosh-{name}'


ensure_roots()
