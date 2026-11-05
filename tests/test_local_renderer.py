import ast
import asyncio
import tempfile
import threading
import types
import unittest
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, Mock
from zoneinfo import ZoneInfo

from PIL import Image

from core.local_renderer import LocalHtmlRenderer
from core.template import secure_render_template


class LocalRendererTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.renderer = LocalHtmlRenderer(Path(self.temp.name))

    async def asyncTearDown(self):
        await self.renderer.close()
        self.temp.cleanup()

    async def test_formats_scale_browser_reuse_and_close(self):
        template = '<html><body style="margin:0">{{ label }}</body></html>'
        first = await self.renderer.render(template, {"label": "团队"}, {"type": "jpeg", "quality": 90})
        browser = self.renderer._browser
        with Image.open(first) as image:
            self.assertEqual(image.format, "JPEG")
            width = image.width
        second = await self.renderer.render(template, {"label": "更新成员"}, {"type": "png", "device_scale_factor_level": "high"})
        with Image.open(second) as image:
            self.assertEqual(image.format, "PNG")
            self.assertEqual(image.width, round(width * 1.3))
        self.assertIs(self.renderer._browser, browser)
        self.assertEqual(browser.contexts, [])
        await self.renderer.close()
        self.assertFalse(browser.is_connected())
        self.assertIsNone(self.renderer._playwright)

    async def test_external_resources_scripts_and_template_injection_are_blocked(self):
        hits = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append(self.path)
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.server_port}/must-not-load"
        template = ('<html><body><style>body {background-image:url("' + url + '")}</style>'
                    '<img src="' + url + '"><iframe src="' + url + '"></iframe>'
                    '<script>fetch("' + url + '")</script>{{ name }}</body></html>')
        try:
            output = await self.renderer.render(template, {"name": '<img src="' + url + '">'}, {})
            with Image.open(output) as image:
                image.verify()
            self.assertEqual(hits, [])
        finally:
            await asyncio.to_thread(server.shutdown)
            server.server_close()
            thread.join()

    async def test_failed_screenshot_closes_context_and_removes_partial_file(self):
        await self.renderer.render("<html><body>init</body></html>", {}, {})
        browser = self.renderer._browser
        # A screenshot failure must not leave a context or a bogus image behind.
        from unittest.mock import patch
        from playwright.async_api import Page
        existing = set(Path(self.temp.name).iterdir())
        async def fail_with_partial_file(page, **kwargs):
            Path(kwargs["path"]).write_bytes(b"incomplete")
            raise TimeoutError("test timeout")
        with patch.object(Page, "screenshot", new=fail_with_partial_file):
            with self.assertRaises(TimeoutError):
                await self.renderer.render("<html><body>failure</body></html>", {}, {})
        self.assertEqual(browser.contexts, [])
        self.assertEqual(set(Path(self.temp.name).iterdir()), existing)

    async def test_failed_context_close_discards_output_and_restarts_browser(self):
        from unittest.mock import patch
        from playwright.async_api import BrowserContext
        await self.renderer.render("<body>init</body>", {}, {})
        old_browser = self.renderer._browser
        existing = set(Path(self.temp.name).iterdir())
        with patch.object(BrowserContext, "close", new=AsyncMock(side_effect=RuntimeError("close failed"))):
            with self.assertRaisesRegex(RuntimeError, "close failed"):
                await self.renderer.render("<body>failure</body>", {}, {})
        self.assertEqual(set(Path(self.temp.name).iterdir()), existing)
        self.assertFalse(old_browser.is_connected())
        await self.renderer.render("<body>recovered</body>", {}, {})
        self.assertIsNot(self.renderer._browser, old_browser)


# Match existing tests' isolated extraction of MessageBuilder methods, avoiding
# startup of AstrBot providers, event subscriptions and the live database.
root = Path(__file__).resolve().parents[1]
tree = ast.parse((root / "core/message.py").read_text(encoding="utf-8"))
builder = next(node for node in tree.body if isinstance(node, ast.ClassDef))
builder.body = [node for node in builder.body if isinstance(node, (ast.Assign, ast.AnnAssign)) or
                getattr(node, "name", "") in {"_build_render_options", "html_render", "_format_data_time", "_ensure_data_time_footer", "_render_image_file", "adaptive_msg"}]
namespace = {"Any": Any, "datetime": datetime, "ZoneInfo": ZoneInfo,
             "AstrMessageEvent": object, "logger": Mock(),
             "secure_render_template": secure_render_template,
             "ActionFailed": type("ActionFailed", (Exception,), {})}
exec(compile(ast.Module(body=[builder], type_ignores=[]), "message.py", "exec"), namespace)
MessageBuilder = namespace["MessageBuilder"]


class LocalRenderRoutingTest(unittest.IsolatedAsyncioTestCase):
    async def test_other_queries_share_local_renderer_and_allow_only_image_downloads(self):
        builder = MessageBuilder()
        builder.cache = None
        builder.render_config = {}
        builder.local_renderer = types.SimpleNamespace(render=AsyncMock(return_value="local.jpg"))
        path = await builder._render_image_file("<body>other</body>", {})
        self.assertEqual(path, "local.jpg")
        builder.local_renderer.render.assert_awaited_once()
        options = builder.local_renderer.render.call_args.args[2]
        self.assertTrue(options["allow_remote_images"])
        self.assertTrue(options["java_script_enabled"])

    async def test_team_image_uses_only_local_renderer(self):
        builder = MessageBuilder()
        builder.cache = None
        builder.render_config = {}
        builder.icons = {"sect": {}}
        builder.local_renderer = types.SimpleNamespace(render=AsyncMock(return_value="local.jpg"))
        event = types.SimpleNamespace(send=AsyncMock(), image_result=lambda p: ("image", p))
        await builder.adaptive_msg(event, AsyncMock(return_value={"code": 200, "temp": "<body>{{ mode }}</body>", "data": {"mode": "list"}}))
        builder.local_renderer.render.assert_awaited_once()
        options = builder.local_renderer.render.call_args.args[2]
        self.assertFalse(options["allow_remote_images"])
        self.assertFalse(options["java_script_enabled"])
        event.send.assert_awaited_once_with(("image", "local.jpg"))

    async def test_local_failure_never_falls_back_to_remote(self):
        builder = MessageBuilder()
        builder.cache = None
        builder.render_config = {}
        builder.icons = {}
        builder.local_renderer = types.SimpleNamespace(render=AsyncMock(side_effect=RuntimeError("browser unavailable")))
        event = types.SimpleNamespace(send=AsyncMock(), plain_result=lambda t: t)
        await builder.adaptive_msg(event, AsyncMock(return_value={"code": 200, "temp": "<body>team</body>", "data": {}}))
        builder.local_renderer.render.assert_awaited_once()
        event.send.assert_awaited_once()
        self.assertIn("本地", event.send.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
