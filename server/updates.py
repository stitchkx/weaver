"""Read public stable release metadata. Do not send local application data."""
import json
import re
from urllib.request import Request, urlopen

from agent_roundtable import __version__

REPOSITORY = 'stitchkx/weaver'
LATEST = f'https://api.github.com/repos/{REPOSITORY}/releases/latest'
TAG = re.compile(r'v?(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})')


def release_notice(release, current=__version__):
    if not isinstance(release, dict) or release.get('draft') is not False or release.get('prerelease') is not False:
        return None
    tag = release.get('tag_name')
    latest = TAG.fullmatch(tag) if isinstance(tag, str) else None
    installed = TAG.fullmatch(current)
    if not latest or not installed or tuple(map(int, latest.groups())) <= tuple(map(int, installed.groups())):
        return None
    version = '.'.join(latest.groups())
    names = tuple(
        f'{brand}-{version}-windows-x64{suffix}.zip'
        for brand in ('weaver', 'agent-roundtable')
        for suffix in ('-desktop', '')
    )
    if not release.get('assets') or not any(isinstance(a, dict) and a.get('state') == 'uploaded' and
            a.get('name') in names for a in release['assets']):
        return None
    return {'version': version, 'url': f'https://github.com/{REPOSITORY}/releases/tag/{tag}'}


def check_latest():
    req = Request(LATEST, headers={'Accept': 'application/vnd.github+json','User-Agent': 'weaver-update-check'})
    with urlopen(req, timeout=5) as response:
        data = response.read(1024 * 1024 + 1)
    if len(data) > 1024 * 1024:
        raise ValueError('release metadata too large')
    return release_notice(json.loads(data))
