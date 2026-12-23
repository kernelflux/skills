"""Portable end-to-end command tests with synthetic Figma responses."""
import contextlib
from copy import deepcopy
import io
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zlib

from test_reader import CODE, DOCUMENT, LINK, PREVIEW, SVG, figma
import design
import visual


def cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = figma.main(list(map(str, args)))
    return code, json.loads(out.getvalue() or err.getvalue())


class Routing(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.path = self.base / "input.json"
        self.data = dict(fileKey="Example", nodeId="1:2", get_metadata=[dict(text=DOCUMENT)],
                         get_design_context=[CODE, PREVIEW],
                         get_variable_defs=[dict(text='{"tone":"#ff000080"}')])
        self.path.write_text(json.dumps(self.data))
        self.remote = [LINK, "--source", "remote", "--input", self.path]

    def test_not_running_or_denied_or_timed_out(self):
        for reason, expected in [(ConnectionRefusedError, "desktop_unavailable"),
                                 (PermissionError, "desktop_denied"), (TimeoutError, "desktop_timeout")]:
            with patch.object(figma.http.client.HTTPConnection, "request", side_effect=reason), \
                    patch.object(figma, "Remote") as remote:
                code, result = cli("@"+LINK)
                self.assertEqual((code, result["error"]), (1, expected))
                self.assertEqual(result["source"], "desktop")
                remote.assert_not_called()

    def test_no_local_probe_on_remote_plan_or_conflict(self):
        with patch.object(figma, "Desktop") as desktop:
            status, plan = cli(LINK, "--source", "remote")
            self.assertEqual((status, plan["status"]), (2, "requires_host_mcp"))
            self.assertEqual(plan["nodeId"], "1:2")
            self.assertEqual(cli("doctor", "--source", "remote")[0], 2)
            self.assertEqual(cli(LINK, "--input", self.path)[1]["error"], "source_conflict")
            self.assertEqual(cli(LINK.split("?")[0])[1]["error"], "missing_node")
            desktop.assert_not_called()

    def test_no_local_access_for_remote_content(self):
        dest = self.base / "bundle"
        with patch.object(figma.http.client, "HTTPConnection") as socket:
            status, report = cli("collect", *self.remote, "--out", dest)
            self.assertEqual((status, report["source"], report["candidates"]), (0, "remote", 0))
            self.assertEqual(report["excludedUrls"], 3)
            manifest = (dest/"manifest.json").read_text(encoding="utf-8")
            self.assertNotIn("localhost", manifest)
            self.assertEqual(json.loads(manifest)["styles"]["cssColors"], ["#ff000080"])
            socket.assert_not_called()

    def test_remote_file_node_name_guards(self):
        for key in ["fileKey", "nodeId"]:
            self.path.write_text(json.dumps(dict(self.data, **{key: "different"})))
            self.assertEqual(cli(*self.remote)[1]["error"], "remote_mismatch")
        self.path.write_text(json.dumps(self.data))
        self.assertEqual(cli(*self.remote, "--expect", "wrong")[1]["error"], "wrong_name")

    def test_variable_tool_optional(self):
        with patch.object(figma, "Desktop") as desktop, patch.object(figma, "asset_bytes", return_value=SVG):
            desktop.return_value.query.side_effect = [self.data["get_metadata"], [CODE, PREVIEW],
                                                      figma.Problem("desktop_timeout", "timeout")]
            status, result = cli("collect", LINK, "--out", self.base/"capture")
            self.assertEqual((status, result["variablesAvailable"]), (0, False))

    def test_context_timeout_keeps_partial_and_never_switches(self):
        dest = self.base/"partial"
        with patch.object(figma, "Desktop") as desktop, patch.object(figma, "Remote") as remote:
            desktop.return_value.query.side_effect = [self.data["get_metadata"],
                figma.Problem("desktop_timeout", "timeout"), [PREVIEW], self.data["get_variable_defs"]]
            status, result = cli("collect", LINK, "--out", dest)
            self.assertEqual((status, result["status"], result["candidates"]), (3, "partial", 0))
            self.assertTrue((dest/"preview.png").exists())
            self.assertEqual(json.loads((dest/"manifest.json").read_text(encoding="utf-8"))["status"], "partial")
            remote.assert_not_called()

    def test_save_and_refresh(self):
        first, second = self.base/"old.json", self.base/"new.json"
        self.assertEqual(cli(*self.remote, "--save", first)[0], 0)
        self.assertEqual(cli(*self.remote, "--save", first)[1]["error"], "file_error")
        self.data["get_metadata"][0]["text"] = DOCUMENT.replace("Icon", "Badge")
        self.path.write_text(json.dumps(self.data))
        result = cli(*self.remote, "--since", first, "--save", second)[1]
        self.assertEqual(result["refresh"], ["1:3", "I1:6;2:7"])
        self.assertEqual(cli("diff", first, second)[1]["modified"], result["modified"])

    def test_asset_headers_size(self):
        path = self.base/"sample.svg"
        path.write_bytes(SVG)
        self.assertEqual(cli("asset", path, "--bytes", len(SVG))[1]["viewBox"], "0 0 24 24")
        self.assertEqual(cli("asset", path, "--bytes", 0)[0], 1)


class Analysis(unittest.TestCase):
    def setUp(self):
        xml = """<frame id="1:2" x="7" y="2" width="100" height="80">
        <frame id="1:3" x="10" y="0" width="20" height="20">
        <slice id="1:4" x="0" y="0" width="20" height="20"/></frame>
        <text id="1:5" x="29" y="0" width="10" height="20"/>
        <text id="1:6" x="30" y="0" width="10" height="20"/>
        <text id="1:7" hidden="true" x="10" y="0" width="10" height="20"/>
        </frame>"""
        self.nodes = figma.outline([{"text": xml}], "1:2")
        self.snap = dict(figma.target(LINK), source="desktop", layers=self.nodes)

    def test_overlap_across_parents_hidden_and_touching(self):
        audit = design.slices(self.nodes)["1:4"]
        self.assertEqual(audit["alternatives"], ["1:3"])
        self.assertEqual(audit["intersections"], ["1:5"])
        self.nodes["1:5"]["box"][0] = None
        self.assertTrue(design.slices(self.nodes)["1:4"]["incomplete"])

    def test_styles_and_platforms(self):
        gradient = "linear-gradient(90deg, rgba(0,0,0,.5), #12345678)"
        self.snap["styles"] = design.styles([{"text": '{"Title":"Font(family: Demo, size: 24)"}'}], gradient)
        for platform, unit in [("android", "dp"), ("ios", "pt"), ("web", "css px")]:
            handoff = design.handoff(self.snap, platform, 50)
            self.assertEqual(handoff["unit"], unit)
            self.assertEqual(handoff["layers"]["1:3"]["box"], [5, 0, 10, 10])
            self.assertEqual(handoff["layers"]["1:2"]["box"], [0, 0, 50, 40])
            self.assertEqual(handoff["gradientHints"], [gradient])
            self.assertEqual(handoff["originalFonts"]["Title"]["size"], "24")
            self.assertEqual(handoff["colors"]["#12345678"], "#78123456" if platform == "android" else "#12345678")
        for width in [0, -1, float("nan"), float("inf")]:
            with self.assertRaises(ValueError):
                design.handoff(self.snap, "web", width)

    def test_diff_scope_removed_and_style_only(self):
        for field in ("source", "requestedKey", "node"):
            with self.assertRaises(ValueError):
                design.changes(self.snap, dict(self.snap, **{field: "changed"}))
        new = deepcopy(self.snap)
        del new["layers"]["1:4"]
        self.assertEqual(design.changes(self.snap, new)["refresh"], ["1:3"])
        bundle = dict(self.snap, preview={}, candidates=[], styles={}, designReference="a")
        self.assertEqual(design.changes(bundle, dict(bundle, styles={"x": 1}))["refresh"], ["1:2"])
        with self.assertRaises(ValueError):
            design.changes(self.snap, bundle)


class Pixels(unittest.TestCase):
    def test_bounds_and_empty(self):
        image = visual.encode(3, 3, bytes(19)+b"\x01"+bytes(16))
        self.assertEqual(visual.inspect_png(image)["transparentMargins"], [1, 1, 1, 1])
        self.assertTrue(visual.inspect_png(visual.encode(1, 1, bytes(4)))["fullyTransparent"])

    def test_filters(self):
        def chunk(name, data):
            return struct.pack(">I", len(data))+name+data+struct.pack(">I", zlib.crc32(name+data))
        scan = bytes([0, 10, 20, 1, 10, 10, 2, 0, 0, 3, 5, 5, 4, 0, 0])
        png = (visual.SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 5, 8, 0, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(scan)) + chunk(b"IEND", b""))
        self.assertEqual(visual.decode(png)[2], bytes([10, 10, 10, 255, 20, 20, 20, 255])*5)
        for malformed in [png[:-1], png[:24]+b"\1"+png[25:], visual.encode(1, 1, bytes(8))]:
            with self.assertRaises(ValueError):
                visual.decode(malformed)

    def test_compare_tolerance_hidden_rgb_and_no_overwrite(self):
        a = visual.encode(2, 1, bytes([11, 0, 0, 0, 22, 0, 0, 255]))
        b = visual.encode(2, 1, bytes([99, 0, 0, 0, 24, 0, 0, 255]))
        with TemporaryDirectory() as directory:
            out = Path(directory)/"report.html"
            self.assertEqual(visual.compare(a, b, 1, out)["differenceBounds"], [1, 0, 2, 1])
            self.assertIn("data:image/png;base64,", out.read_text(encoding="utf-8"))
            with self.assertRaises(FileExistsError):
                visual.compare(a, b, 1, out)
            self.assertEqual(visual.compare(a, b, 2, out.with_suffix(".htm"))["changedPixels"], 0)
            with self.assertRaises(ValueError):
                visual.compare(a, visual.encode(1, 1, bytes(4)), 0, out)
