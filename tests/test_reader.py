"""Offline contract tests. All fixture IDs, names and images are synthetic."""
import base64
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/figma-desktop/scripts"))
import figma

LINK = "https://www.figma.com/design/Example/Test?node-id=1-2"
SVG = b'<svg viewBox="0 0 24 24"><mask id="m"/></svg>'
PIXEL = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
DOCUMENT = """<section id="1:2" name="Sample">
<frame name="Tile" id="1:3"><slice id="1:5" name="Icon"/></frame>
<frame name="Tile" id="1:4" hidden="true"><instance id="I1:6;2:7" name="Icon"/></frame>
</section>"""
PREVIEW = {"type": "image", "mimeType": "image/png", "data": PIXEL}
CODE = {'type': 'text', 'text': 'const a="http://localhost:3845/assets/aaa.svg"; '
        'const b="http://localhost:3845/assets/aaa.svg"; '
        'const c="https://example.invalid/private"; <div data-node-id="1:2"/>'}
HELP = {"type": "text", "text": "Example: http://localhost:3845/assets/example.svg"}


class ProtocolTests(unittest.TestCase):
    def test_link(self):
        value = figma.target("@" + LINK.replace(".", r"\.") + "&m=dev&t=ignore")
        self.assertEqual(value, {"node": "1:2", "requestedKey": "Example", "fileVerified": False})
        branch = LINK.replace("Test", "branch/Other/Test").replace("1-2", "I1%3A6%3B2%3A7")
        self.assertEqual(figma.target(branch)["requestedKey"], "Other")
        self.assertEqual(figma.target(branch)["node"], "I1:6;2:7")

    def test_invalid_input(self):
        for bad in [LINK.replace("https", "http"), LINK.replace(".com", ".com.example.org"),
                    LINK + "&node-id=3-4", LINK.split("?")[0], LINK.replace("design", "board")]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                figma.target(bad)

    def test_stream(self):
        body = BytesIO(b': heartbeat\n\ndata: {"id":7}\n\ndata: {"id":2,"result":{"ok":true}}\n\n')
        body.getheader = lambda *args: "text/event-stream"
        self.assertTrue(figma.response_object(body, 2)["ok"])

    def test_json_error(self):
        body = BytesIO(b'{\n "id":2,"error":{"message":"private"}}')
        body.getheader = lambda *args: "application/json; charset=utf-8"
        with self.assertRaisesRegex(ValueError, "rejected"):
            figma.response_object(body, 2)

    def test_heartbeat_deadline(self):
        body = BytesIO(b": ping\n")
        body.getheader = lambda *args: "text/event-stream"
        with patch.object(figma.time, "monotonic", side_effect=[0, 36]), self.assertRaises(ValueError):
            figma.response_object(body, 2)

    def test_no_redirect(self):
        with patch.object(figma.http.client, "HTTPConnection") as conn:
            conn.return_value.getresponse.return_value.status = 302
            with self.assertRaises(ValueError):
                figma.asset_bytes("/assets/abc.png")
            conn.assert_called_once_with("127.0.0.1", 3845, timeout=10)
            conn.return_value.close.assert_called_once()


class DesignTests(unittest.TestCase):
    def setUp(self):
        self.nodes = figma.outline([{"text": DOCUMENT}], "1:2")
        self.client = Mock()
        self.client.query.return_value = [CODE, HELP, PREVIEW]
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.dest = Path(directory.name) / "bundle"

    def capture(self):
        return figma.collect(self.client, figma.target(LINK), self.nodes, self.dest)

    def test_tree_keeps_parent_order_and_inherited_visibility(self):
        self.assertEqual(figma.details(self.nodes, "1:2", "Tile")["matched"], 2)
        self.assertEqual(self.nodes["1:4"]["order"], 1)
        self.assertTrue(self.nodes["I1:6;2:7"]["hidden"])
        self.assertEqual(figma.details(self.nodes, "1:2", "slice")["results"][0]["ancestors"], ["1:2", "1:3"])

    def test_ambiguous_metadata(self):
        for xml in [DOCUMENT.replace('id="1:4"', 'id="1:3"'), DOCUMENT.replace('id="1:2"', 'id="2:2"')]:
            with self.assertRaises(ValueError):
                figma.outline([{"text": xml}], "1:2")

    def test_collect_deduplicates_and_ignores_example(self):
        with patch.object(figma, "asset_bytes", return_value=SVG) as download:
            result = self.capture()
            download.assert_called_once_with("/assets/aaa.svg")
        self.assertEqual(result["candidates"], 1)
        self.assertEqual(result["excludedUrls"], 1)
        manifest = (self.dest / "manifest.json").read_text(encoding="utf-8")
        self.assertNotIn("http", manifest)
        record = json.loads(manifest)
        self.assertEqual(record["candidates"][0]["review"], ["mask"])
        self.assertEqual(record["preview"]["px"], [1, 1])
        self.assertEqual((self.dest / "candidate-01.svg").read_bytes(), SVG)
        with self.assertRaises(ValueError):
            self.capture()

    def test_failed_asset_leaves_no_bundle(self):
        with patch.object(figma, "asset_bytes", return_value=b"<html/>"), self.assertRaises(ValueError):
            self.capture()
        self.assertEqual(list(self.dest.parent.iterdir()), [])

    def test_missing_preview_and_wrong_context(self):
        self.client.query.side_effect = [[CODE], []]
        with self.assertRaisesRegex(ValueError, "preview"):
            self.capture()
        self.client.query.side_effect = [[{"text": '<div data-node-id="1:20"/>', "type": "text"}, PREVIEW]]
        with self.assertRaisesRegex(ValueError, "unbound"):
            self.capture()

    def test_slice_is_not_an_export(self):
        with self.assertRaisesRegex(ValueError, "Slice"):
            figma.collect(self.client, {"node": "1:5"}, self.nodes, self.dest)
        self.client.query.assert_not_called()

    def test_media_headers(self):
        for body, kind in [(b"", "png"), (base64.b64decode(PIXEL)[:40], "png"), (SVG, "jpg")]:
            with self.assertRaises(ValueError):
                figma.identify(body, kind)


if __name__ == "__main__":
    unittest.main()
