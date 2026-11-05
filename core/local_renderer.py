"""Shared local HTML screenshots; never upload templates to a render service."""

import asyncio
import logging
from pathlib import Path
from uuid import uuid4

from jinja2 import Environment

logger = logging.getLogger("astrbot")


class LocalHtmlRenderer:
    """Reuse one headless browser and isolate each screenshot in a context."""

    def __init__(self, output_dir: Path):
        self.output_dir = output_dir
        self._environment = Environment(autoescape=True)
        self._playwright = None
        self._browser = None
        # Serialize screenshots to bound browser memory under concurrent commands.
        self._lock = asyncio.Lock()

    async def _ensure_browser(self):
        if self._browser is not None and self._browser.is_connected():
            return self._browser
        if self._playwright is not None:
            await self._playwright.stop()
            self._playwright = None
        from playwright.async_api import async_playwright

        self._playwright = await async_playwright().start()
        try:
            self._browser = await self._playwright.chromium.launch(headless=True)
        except BaseException:
            await self._playwright.stop()
            self._playwright = None
            self._browser = None
            raise
        return self._browser

    async def render(self, template: str, data: dict, options: dict) -> str:
        """Fill an escaped Jinja template and save a local JPEG or PNG file."""
        html = self._environment.from_string(template).render(**data)
        image_type = options.get("type", "jpeg")
        scale = {"normal": 1.0, "high": 1.3, "ultra": 1.8}.get(
            options.get("device_scale_factor_level"), 1.0
        )
        self.output_dir.mkdir(parents=True, exist_ok=True)
        path = self.output_dir / f"jx3_render_{uuid4().hex}.{image_type}"
        context = None
        async with self._lock:
            try:
                async with asyncio.timeout(20):
                    browser = await self._ensure_browser()
                    context = await browser.new_context(
                        viewport={"width": 1344, "height": 720},
                        device_scale_factor=scale,
                        java_script_enabled=options.get("java_script_enabled", False),
                        service_workers="block",
                    )
                    async def route_resource(route):
                        request = route.request
                        if (
                            options.get("allow_remote_images", False)
                            and request.resource_type == "image"
                            and request.url.startswith(("https://", "http://"))
                        ):
                            await route.continue_()
                        else:
                            await route.abort()

                    # General queries may download game icons/avatars. Templates,
                    # scripts, frames and API requests are never sent externally.
                    # Team queries explicitly disable image networking as well.
                    await context.route("**/*", route_resource)
                    page = await context.new_page()
                    await page.set_content(html, wait_until="load", timeout=10000)
                    await page.evaluate("document.fonts.ready")
                    await page.evaluate(
                        "Promise.all(Array.from(document.images, "
                        "image => image.decode().catch(() => {})))"
                    )
                    screenshot_options = {
                        "type": image_type,
                        "full_page": options.get("full_page", True),
                        "omit_background": options.get("omit_background", False),
                        "scale": options.get("scale", "device"),
                    }
                    if image_type == "jpeg":
                        screenshot_options["quality"] = options.get("quality", 100)
                    await page.screenshot(path=str(path), **screenshot_options)
                return str(path)
            except BaseException:
                path.unlink(missing_ok=True)
                raise
            finally:
                if context is not None:
                    try:
                        await asyncio.wait_for(context.close(), timeout=5)
                    except BaseException:
                        path.unlink(missing_ok=True)
                        await self._close_browser()
                        raise

    async def _close_browser(self):
        browser, self._browser = self._browser, None
        driver, self._playwright = self._playwright, None
        if browser is not None:
            try:
                await asyncio.wait_for(browser.close(), timeout=5)
            except Exception:
                logger.warning("关闭本地截图浏览器失败，将继续释放驱动", exc_info=True)
        if driver is not None:
            try:
                await asyncio.wait_for(driver.stop(), timeout=5)
            except Exception:
                logger.warning("关闭本地截图驱动失败", exc_info=True)

    async def close(self):
        """Release the browser and Playwright driver on plugin unload."""
        async with self._lock:
            await self._close_browser()
