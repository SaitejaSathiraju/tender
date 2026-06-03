"""
Stealth helpers — make Playwright look like a real human browser.
Patches navigator.webdriver, plugins, languages, chrome runtime, etc.
Also provides human-like delay and typing helpers.
"""

import asyncio
import random

# Injected into every page before any script runs
_STEALTH_JS = """
// 1. Remove the webdriver flag (primary bot detection signal)
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});

// 2. Realistic plugin list
Object.defineProperty(navigator, 'plugins', {
    get: () => {
        const p = {
            0: {filename:'internal-pdf-viewer', description:'Portable Document Format', name:'Chrome PDF Plugin', length:1},
            1: {filename:'mhjfbmdgcfjbbpaeojofohoefgiehjai', description:'', name:'Chrome PDF Viewer', length:1},
            2: {filename:'client_id_is_still_plugin_id', description:'', name:'Native Client', length:0},
            length: 3,
        };
        return p;
    }
});

// 3. Realistic languages (India-centric)
Object.defineProperty(navigator, 'languages', {get: () => ['en-IN', 'en-US', 'en', 'hi']});

// 4. Chrome runtime (missing = headless detected)
if (!window.chrome) {
    window.chrome = {
        runtime: {},
        loadTimes: function(){},
        csi: function(){},
        app: {},
    };
}

// 5. Fix permissions API (headless returns wrong state)
const _origPerms = window.navigator.permissions && window.navigator.permissions.query;
if (_origPerms) {
    window.navigator.permissions.query = (params) =>
        params.name === 'notifications'
            ? Promise.resolve({state: Notification.permission})
            : _origPerms.call(navigator.permissions, params);
}

// 6. Realistic screen dimensions
Object.defineProperty(screen, 'width',       {get: () => 1920});
Object.defineProperty(screen, 'height',      {get: () => 1080});
Object.defineProperty(screen, 'availWidth',  {get: () => 1920});
Object.defineProperty(screen, 'availHeight', {get: () => 1040});

// 7. Hardware concurrency (real CPU count)
Object.defineProperty(navigator, 'hardwareConcurrency', {get: () => 8});

// 8. Platform
Object.defineProperty(navigator, 'platform', {get: () => 'Win32'});
"""


async def apply_stealth(page) -> None:
    """Inject stealth patches before any page script runs."""
    await page.add_init_script(_STEALTH_JS)


async def human_delay(min_s: float = 0.8, max_s: float = 2.5) -> None:
    """Random pause to mimic human reading/thinking time."""
    await asyncio.sleep(random.uniform(min_s, max_s))


async def human_type(page, selector: str, text: str) -> None:
    """Type text with per-character random delay, like a real person."""
    await page.click(selector)
    await asyncio.sleep(random.uniform(0.2, 0.5))
    # Clear existing value
    await page.fill(selector, "")
    await asyncio.sleep(random.uniform(0.1, 0.3))
    for char in text:
        await page.type(selector, char, delay=random.randint(40, 130))
    await asyncio.sleep(random.uniform(0.2, 0.5))


async def human_click(page, selector: str) -> None:
    """Move mouse naturally to element then click."""
    try:
        loc = page.locator(selector).first
        box = await loc.bounding_box()
        if box:
            x = box["x"] + box["width"]  * random.uniform(0.25, 0.75)
            y = box["y"] + box["height"] * random.uniform(0.25, 0.75)
            await page.mouse.move(x + random.uniform(-8, 8),
                                   y + random.uniform(-4, 4))
            await asyncio.sleep(random.uniform(0.05, 0.2))
            await page.mouse.click(x, y)
        else:
            await loc.click()
    except Exception:
        await page.locator(selector).first.click()
