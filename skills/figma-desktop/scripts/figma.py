#!/usr/bin/env python3
"""Read Figma Desktop or process explicitly selected host MCP results. Python 3.9+."""
import argparse
import contextlib
import base64
import collections
import hashlib
import http.client
import json
from pathlib import Path
import re
import shutil
import socket
import struct
import sys
import tempfile
import time
from urllib.parse import parse_qs, urlparse
from xml.etree import ElementTree

import design
import visual

HOST = "127.0.0.1"
PORT = 3845
LIMIT = 16 * 1024 * 1024
ID = re.compile(r"I?\d+:\d+(?:;I?\d+:\d+)*")
URL = re.compile(r"""https?://[^\s'"<>)]*""", re.I)
LOCAL = re.compile(r"http://(?:127\.0\.0\.1|localhost):3845(/assets/[a-zA-Z0-9_-]+\.(svg|png|jpeg|jpg|webp|gif))")


def target(value):
    parsed = urlparse(value.strip().removeprefix("@").replace("\\", ""))
    path = re.fullmatch(r"/design/([a-zA-Z0-9]+)(?:/branch/([a-zA-Z0-9]+))?(?:/[^/]*)?/?", parsed.path)
    if parsed.scheme != "https" or parsed.netloc not in {"figma.com", "www.figma.com"} or not path:
        raise Problem("invalid_url", "请提供 Figma Design 中具体图层的 HTTPS 选区链接。")
    keys = parse_qs(parsed.query, keep_blank_values=True).get("node-id", [])
    node = keys[0].replace("-", ":") if len(keys) == 1 else ""
    if not ID.fullmatch(node):
        raise Problem("missing_node", "请在 Figma 选中目标图层，用 Copy link to selection 复制带 node-id 的链接。")
    return {"requestedKey": path[2] or path[1], "node": node, "fileVerified": False}


def response_object(stream, number, seconds=35):
    """Read one matching MCP result, even if the server keeps the SSE stream open."""
    deadline = time.monotonic() + seconds
    budget = LIMIT
    if stream.getheader("Content-Type", "").split(";")[0].strip() == "application/json":
        body = stream.read(budget + 1)
        if len(body) > budget:
            raise ValueError("Large response. Select a smaller frame")
        lines = [body]
    else:
        lines = iter(lambda: stream.readline(budget + 1), b"")
    for raw in lines:
        budget -= len(raw)
        if time.monotonic() > deadline:
            raise Problem("desktop_timeout", "Desktop 响应超时，请检查网络和目标文件，或选中较小的组件后回复「重试」。")
        if budget < 0:
            raise ValueError("MCP response exceeded the read budget. Select a smaller frame")
        data = raw.strip().removeprefix(b"data:").strip()
        if not data.startswith(b"{"):
            continue
        item = json.loads(data)
        if item.get("id") != number:
            continue
        if "error" in item or "result" not in item:
            raise ValueError("Desktop rejected the request. Check access and tool support")
        return item["result"]
    raise ValueError("No matching MCP response")


class Problem(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


@contextlib.contextmanager
def connection_errors():
    try:
        yield
    except (TimeoutError, socket.timeout) as exc:
        raise Problem("desktop_timeout", "Desktop 响应超时，请检查网络和目标文件后重试。") from exc
    except PermissionError as exc:
        raise Problem("desktop_denied", "当前助手不能访问本机端口。请允许本机访问，或回复「用远程」。") from exc
    except (OSError, http.client.HTTPException) as exc:
        raise Problem("desktop_unavailable", "暂时连不上 Figma Desktop。请在本机打开目标文件，按 Shift+D 启用 Desktop MCP，完成后回复「重试」，也可回复「用远程」。") from exc


def read_file(path, limit=LIMIT):
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("文件过大，请缩小选区")
    return data


def load_json(path):
    value = json.loads(read_file(path, LIMIT * 4))
    if not isinstance(value, dict):
        raise ValueError("需要 JSON 对象")
    return value


class Remote:
    """Offline adapter for results from the host's authenticated remote MCP."""
    def __init__(self, identity, path):
        self.data = load_json(path)
        if self.data.get("fileKey") != identity["requestedKey"] or self.data.get("nodeId") != identity["node"]:
            raise Problem("remote_mismatch", "远程结果与请求的文件或节点不符，请重新读取该链接。")

    def query(self, name, node):
        parts = self.data.get(name, [])
        if node != self.data["nodeId"] or not isinstance(parts, list):
            raise ValueError("远程输入需要对应节点的 MCP content 数组")
        return parts


class Desktop:
    def __init__(self):
        self.headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
        self.number = 0
        self.rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                "clientInfo": {"name": "figma-desktop-skill", "version": "0.2.0"}})
        self.rpc("notifications/initialized", {}, notify=True)

    @connection_errors()
    def rpc(self, method, params, notify=False):
        message = {"method": method, "params": params, "jsonrpc": "2.0"}
        if not notify:
            self.number += 1
            message["id"] = self.number
        connection = http.client.HTTPConnection(HOST, PORT, timeout=20)
        try:
            connection.request("POST", "/mcp", json.dumps(message), self.headers)
            stream = connection.getresponse()
            if stream.status not in (200, 202):
                raise Problem("desktop_http", f"Desktop MCP 返回 HTTP {stream.status}，请检查 Dev Mode 和文件访问权限后重试。")
            session = stream.getheader("Mcp-Session-Id")
            if session:
                self.headers["Mcp-Session-Id"] = session
            if not notify:
                return response_object(stream, self.number, 25 if params.get("name") == "get_design_context" else 35)
        finally:
            connection.close()

    def query(self, name, node):
        if name not in {"get_metadata", "get_design_context", "get_screenshot", "get_variable_defs"}:
            raise ValueError("Unsupported tool")
        result = self.rpc("tools/call", {"name": name, "arguments": {"nodeId": node}})
        if result.get("isError") or not result.get("content"):
            raise Problem("desktop_node", f"Desktop 未返回节点 {node}。请核对当前文件、节点和访问权限后重试。")
        return result["content"]


def outline(parts, requested):
    for part in parts:
        value = part.get("text", "").strip()
        if value.startswith("Currently selected nodes:") and "<" in value:
            value = value[value.index("<"):]
        if value.startswith("<") and "<!DOCTYPE" not in value.upper():
            root = ElementTree.fromstring(value)
            break
    else:
        raise ValueError("No usable metadata XML")
    if root.get("id") != requested:
        raise Problem("wrong_root", "返回的根节点与请求不符，请核对文件和当前选区。")
    records = {}
    queue = [(root, None, 0, False)]
    while queue:
        item, parent, order, inherited = queue.pop()
        key = item.get("id", "")
        if not ID.fullmatch(key) or key in records:
            raise ValueError("Duplicate or invalid layer ID")
        hidden = inherited or item.get("hidden") == "true"
        records[key] = {"name": item.get("name", ""), "type": item.tag, "parent": parent,
                        "order": order, "hidden": hidden, "children": len(item),
                        "box": [item.get(axis) for axis in ("x", "y", "width", "height")]}
        queue.extend((item[i], key, i, hidden) for i in reversed(range(len(item))))
    return records


def details(nodes, root, match):
    counts = collections.Counter(row["type"] for row in nodes.values())
    hits = []
    for key, row in nodes.items():
        if match is None:
            if row["parent"] != root:
                continue
        elif match not in (row["type"], key) and match.casefold() not in row["name"].casefold():
            continue
        lineage = []
        parent = row["parent"]
        while parent:
            lineage.append(parent)
            parent = nodes[parent]["parent"]
        hits.append({"id": key, **row, "ancestors": lineage[::-1]})
    if any(hit["type"] == "slice" for hit in hits[:60]):
        audits = design.slices(nodes)
        for hit in hits[:60]:
            if hit["id"] in audits:
                hit["sliceAudit"] = audits[hit["id"]]
    return {"root": nodes[root], "observed": len(nodes), "types": counts, "matched": len(hits),
            "results": hits[:60], "truncated": len(hits) > 60}


@connection_errors()
def asset_bytes(path):
    conn = http.client.HTTPConnection(HOST, PORT, timeout=10)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"Asset HTTP {response.status}. Refresh desktop context")
        return response.read(LIMIT + 1)
    finally:
        conn.close()


def identify(blob, kind):
    if not blob or len(blob) > LIMIT:
        raise ValueError("Empty or oversized image")
    if kind == "svg" and b"<!DOCTYPE" not in blob.upper():
        svg = ElementTree.fromstring(blob)
        if svg.tag.split("}")[-1] == "svg":
            tags = {element.tag.split("}")[-1] for element in svg.iter()}
            return {"viewBox": svg.get("viewBox"), "width": svg.get("width"), "height": svg.get("height"), "review": sorted(tags & {
                "mask", "filter", "pattern", "image", "text", "clipPath", "linearGradient", "radialGradient"})}
    if kind == "png" and blob.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR") and len(blob) >= 33:
        if blob.endswith(b"\0\0\0\0IEND\xaeB\x60\x82"):
            return {"px": list(struct.unpack(">II", blob[16:24]))}
    if ((kind == "webp" and blob[:4] == b"RIFF" and blob[8:12] == b"WEBP")
            or (kind == "gif" and blob[:6] in (b"GIF87a", b"GIF89a"))
            or (kind in ("jpeg", "jpg") and blob[:3] == b"\xff\xd8\xff")):
        return {}
    raise ValueError(f"Unexpected {kind} image header")


def collect(client, origin, nodes, output):
    key = origin["node"]
    if nodes[key]["type"] == "slice":
        raise Problem("slice", "Slice 可能混入相邻图层。请先核对父层和独立导出结果。")
    if output.exists() or output.is_symlink() or not output.parent.is_dir():
        raise ValueError("Choose a new output directory inside an existing workspace")
    partial = None
    try:
        parts = client.query("get_design_context", key)
    except Problem as exc:
        if exc.code != "desktop_timeout":
            raise
        parts = []
        partial = "Desktop 设计上下文超时。已保留图层和预览，未获取切图引用。请重试或明确选择远程。"

    code = next((p["text"] for p in parts if p.get("type") == "text" and
                 re.search(r"""data-node-id=["']""" + re.escape(key) + """["']""", p.get("text", ""))), None)
    if not code and not partial:
        raise Problem("sparse", "内容不足或节点未绑定（unbound），请从图层树选择可见子节点。")
    preview = next((p for p in parts if p.get("type") == "image"), None)
    if not preview:
        preview = next((p for p in client.query("get_screenshot", key) if p.get("type") == "image"), None)
    if not preview:
        raise ValueError("No preview returned")
    work = Path(tempfile.mkdtemp(dir=output.parent))
    try:
        remaining = 48 * 1024 * 1024

        def write(blob, kind, label):
            nonlocal remaining
            remaining -= len(blob)
            if remaining < 0:
                raise ValueError("Download budget exceeded. Select a smaller node")
            info = identify(blob, kind)
            if kind == "png" and label != "preview":
                try:
                    info.update(visual.inspect_png(blob))
                except ValueError as exc:
                    info["alphaUnchecked"] = str(exc)
            digest = hashlib.sha256(blob).hexdigest()
            filename = f"{label}.{kind}"
            (work / filename).write_bytes(blob)
            return dict(file=filename, bytes=len(blob), sha256=digest, **info)

        picture = write(base64.b64decode(preview["data"], validate=True),
                        preview["mimeType"].removeprefix("image/"), "preview")
        found = {}
        skipped = 0

        def replace(match):
            nonlocal skipped
            loc = LOCAL.fullmatch(match.group())
            if isinstance(client, Remote) or origin.get("source") == "remote" or not loc:
                skipped += 1
                return "[unavailable URL]"
            path, ext = loc.groups()
            if path not in found:
                if len(found) >= 20:
                    raise ValueError("Too many candidates. Select a smaller node")
                found[path] = write(asset_bytes(path), ext, f"candidate-{len(found)+1:02}")
            return found[path]["file"]

        reference = URL.sub(replace, code or "")
        try:
            definitions = client.query("get_variable_defs", key)
        except (ValueError, KeyError, TypeError, AttributeError):
            definitions = []
        tokens = design.styles(definitions, reference, URL)
        status = {"status": "partial", "message": partial} if partial else {"status": "captured"}
        manifest = dict(origin, **status, layers=nodes, preview=picture, styles=tokens,
                        sliceAudit=design.slices(nodes), candidates=list(found.values()),
                        excludedUrls=skipped, designReference=reference)
        (work / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        if output.exists() or output.is_symlink():
            raise ValueError("Output path changed during capture")
        work.rename(output)
        return dict(origin, **status, directory=str(output), candidates=len(found), excludedUrls=skipped,
                    variablesAvailable=tokens["variables"] is not None)
    finally:
        if work.exists():
            shutil.rmtree(work)


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    cmds = root.add_subparsers(dest="action", required=True)
    for action in ("doctor", "tree", "collect"):
        command = cmds.add_parser(action)
        command.add_argument("--source", choices=("desktop", "remote"), default="desktop")
        if action == "doctor":
            continue
        command.add_argument("url")
        command.add_argument("--input", type=Path, help="Remote MCP results from the host")
        command.add_argument("--expect", help="Reject a different root layer name")
        if action == "tree":
            command.add_argument("--match", help="Layer name substring, exact type or ID")
            command.add_argument("--all", action="store_true", help="Emit full observed tree as JSON")
            command.add_argument("--since", type=Path, help="List layers to refresh since an earlier tree")
            command.add_argument("--save", type=Path, help="Write a new full snapshot")
        else:
            command.add_argument("--out", type=Path, required=True)
    command = cmds.add_parser("diff", help="Compare snapshots or manifests")
    command.add_argument("old", type=Path)
    command.add_argument("new", type=Path)
    command = cmds.add_parser("handoff", help="Map design boxes to logical units")
    command.add_argument("snapshot", type=Path)
    command.add_argument("--platform", choices=("android", "ios", "web"), required=True)
    command.add_argument("--width", type=float, required=True, help="Logical width of selected root")
    command = cmds.add_parser("asset", help="Inspect one downloaded asset without network access")
    command.add_argument("path", type=Path)
    command.add_argument("--bytes", type=int, help="Expected length from download_assets")
    command = cmds.add_parser("alpha", help="Inspect PNG transparency")
    command.add_argument("png", type=Path)
    command = cmds.add_parser("compare", help="Create an offline PNG comparison")
    command.add_argument("design", type=Path)
    command.add_argument("actual", type=Path)
    command.add_argument("--tolerance", type=int, default=0)
    command.add_argument("--out", type=Path, required=True)
    return root


def run(args):
    if args.action == "asset":
        blob = read_file(args.path)
        if args.bytes is not None and args.bytes != len(blob):
            raise ValueError("文件大小与导出记录不符，请重新下载")
        kind = args.path.suffix[1:].lower()
        info = identify(blob, kind)
        if kind == "png":
            info.update(visual.inspect_png(blob))
        return dict(info, sha256=hashlib.sha256(blob).hexdigest(), bytes=len(blob), format=kind)
    if args.action == "alpha":
        return visual.inspect_png(read_file(args.png))
    if args.action == "compare":
        return visual.compare(read_file(args.design), read_file(args.actual), args.tolerance, args.out)
    if args.action == "diff":
        return design.changes(load_json(args.old), load_json(args.new))
    if args.action == "handoff":
        return design.handoff(load_json(args.snapshot), args.platform, args.width)
    identity = {} if args.action == "doctor" else target(args.url)
    if args.source == "remote" and not getattr(args, "input", None):
        plan = dict(source="remote", status="requires_host_mcp", endpoint="https://mcp.figma.com/mcp",
                    message="请由助手调用已授权的 Figma 远程 MCP。若未连接，请在客户端登录 Figma 后回复「重试」。")
        if identity:
            plan.update(fileKey=identity["requestedKey"], nodeId=identity["node"], action=args.action)
        return plan
    if args.action == "doctor":
        available = {t["name"] for t in Desktop().rpc("tools/list", {})["tools"]}
        required = {"get_metadata", "get_design_context", "get_screenshot"}
        if required - available:
            raise Problem("desktop_tools", "Desktop MCP 缺少读取工具，请检查 Dev Mode 和客户端版本。")
        return dict(source="desktop", status="ready", tools=sorted(required & available),
                    variables="get_variable_defs" in available)
    if args.input and args.source != "remote":
        raise Problem("source_conflict", "导入远程数据需明确指定 --source remote。")
    identity["source"] = args.source
    node = identity["node"]
    client = Remote(identity, args.input) if args.source == "remote" else Desktop()
    nodes = outline(client.query("get_metadata", node), node)
    if args.expect is not None and args.expect != nodes[node]["name"]:
        raise Problem("wrong_name", "根图层名称不符，请核对文件、分支和选区。")
    if args.action == "collect":
        return collect(client, identity, nodes, args.out)
    if not args.save and not args.all and not args.since:
        return dict(identity, **details(nodes, node, args.match))
    snapshot = dict(identity, layers=nodes, sliceAudit=design.slices(nodes))
    delta = design.changes(load_json(args.since), snapshot) if args.since else None
    if args.save:
        with args.save.open("x", encoding="utf8") as stream:
            json.dump(snapshot, stream, ensure_ascii=False, indent=2)
    if delta is not None:
        return dict(identity, **delta)
    return snapshot if args.all else dict(identity, **details(nodes, node, args.match))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0].startswith(("https", "@https")):
        argv = ["tree", *argv]
    args = parser().parse_args(argv)
    source = getattr(args, "source", "offline")
    try:
        answer = run(args)
        print(json.dumps(answer, ensure_ascii=False, indent=2, allow_nan=False))
        return {"requires_host_mcp": 2, "partial": 3}.get(answer.get("status"), 0)
    except Problem as exc:
        code, message = exc.code, str(exc)
    except OSError:
        code, message = "file_error", "请检查输入文件和输出目录权限，输出目标须尚不存在。"
    except (KeyError, TypeError, AttributeError, IndexError, RecursionError, ElementTree.ParseError, json.JSONDecodeError):
        code, message = "invalid_data", "未能解析返回数据，请核对选区和文件格式。"
    except ValueError as exc:
        code, message = "invalid_request", str(exc)
    print(json.dumps(dict(source=source, error=code, message=message), ensure_ascii=False), file=sys.stderr)
    return 1


if __name__ == "__main__":
    # Keep machine-readable output portable when an agent redirects a Windows console.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
