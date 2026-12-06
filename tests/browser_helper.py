"""Shared Chromium launch helper for Playwright browser regression scripts."""
import os


def chromium_launch_kwargs(env=None) -> dict:
    """Resolve launch kwargs; default to local Chrome, or bundled Chromium in CI."""
    channel = (os.environ if env is None else env).get('WEAVER_BROWSER_CHANNEL', 'chrome').strip()
    if not channel or channel.lower() == 'chromium':
        return {}
    return {'channel': channel}


async def launch_chromium(pw, *, env=None, **kwargs):
    return await pw.chromium.launch(**chromium_launch_kwargs(env), **kwargs)
