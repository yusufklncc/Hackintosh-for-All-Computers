"""What mkdocs is given that a page could otherwise get wrong.

The counts on the front page are the program's, read when the site is built,
and the pictures of the window are served from the site: GitHub's raw host is
for looking at a file, and it rate-limits a page that shows eight of them.
"""
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = 'https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/'


def facts():
    sys.path.insert(0, str(ROOT / 'tools'))
    here = os.getcwd()
    os.chdir(ROOT)
    try:
        import community
        import inventory
        about = inventory.about()
        devices = inventory.devices()
        return {
            'opencore': inventory.opencore_version(),
            'kexts': about['kexts'], 'configs': about['configs'], 'tally': about['tally'],
            'devices': len([d for d in devices['devices'] if d['status'] != 'third-party']),
            'categories': len(devices['categories']),
            'community': len(community.projects()),
        }
    finally:
        os.chdir(here)


def on_config(config):
    config.extra['facts'] = facts()
    return config


def on_post_page(output, page, config):
    """Every picture of the window, from this site rather than from GitHub."""
    up = '../' * page.url.strip('/').count('/') + ('../' if page.url.strip('/') else '')
    return output.replace(RAW, up + 'assets/app/')


def on_post_build(config):
    to = Path(config.site_dir) / 'assets' / 'app'
    to.mkdir(parents=True, exist_ok=True)
    for f in sorted((ROOT / 'Resources' / 'App').glob('*.png')):
        shutil.copy2(f, to / f.name)
