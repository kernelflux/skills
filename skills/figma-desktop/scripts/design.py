"""Analysis of observed metadata. No network requests or project writes."""
from collections import defaultdict
import json
import math
import re


def box(row):
    try:
        values = [float(v) for v in row["box"]]
        if all(math.isfinite(v) for v in values) and min(values[2:]) > 0:
            return values
    except (TypeError, ValueError):
        pass
    return None


def slices(nodes):
    children = defaultdict(list)
    for key, row in nodes.items():
        if not row["hidden"]:
            children[row["parent"]].append(key)
    results = {}
    for key, row in nodes.items():
        if row["type"] != "slice" or row["hidden"]:
            continue
        same, overlaps = [], []
        item = results[key] = dict(alternatives=same, intersections=overlaps, incomplete=False)
        rect = box(row)
        branch = key
        while (parent := nodes[branch]["parent"]) is not None and rect:
            x, y, w, h = rect
            outer = box(nodes[parent])
            if outer and [x, y, w, h] == [0, 0, *outer[2:]]:
                same.append(parent)
            for other in children[parent]:
                if other == branch or nodes[other]["type"] == "slice":
                    continue
                area = box(nodes[other])
                if not area:
                    item["incomplete"] = True
                    continue
                u, v, a, b = area
                if area == rect:
                    same.append(other)
                if x < u+a and u < x+w and y < v+b and v < y+h:
                    overlaps.append(other)
            branch = parent
            if nodes[parent]["parent"] is not None:
                rect = [x+outer[0], y+outer[1], w, h] if outer else None
        if not rect or not row["parent"]:
            item["incomplete"] = True
    return results


def styles(parts, reference, url_pattern=None):
    variables = None
    for part in parts:
        if not isinstance(part, dict) or not isinstance(part.get("text"), str):
            continue
        try:
            value = json.loads(part.get("text", ""))
            if isinstance(value, dict):
                variables = json.loads(url_pattern.sub("[URL]", json.dumps(value))) if url_pattern else value
                break
        except (json.JSONDecodeError, RecursionError):
            continue
    values = [v for v in (variables or {}).values() if isinstance(v, str)]
    fonts = {}
    for name, value in (variables or {}).items():
        if isinstance(value, str) and value.startswith("Font(") and value.endswith(")"):
            fonts[name] = {key.strip(): val.strip() for key, sep, val in
                           (pair.partition(":") for pair in value[5:-1].split(",")) if sep}
    source = "\n".join([reference, *values])
    colors = sorted(set(re.findall(r"#[\da-fA-F]{6}(?:[\da-fA-F]{2})?\b", source)))
    gradients = set()
    for found in re.finditer(r"(?:repeating-)?(?:linear|radial|conic)-gradient\(", source):
        depth = 1
        for i in range(found.end(), min(found.end()+2048, len(source))):
            depth += (source[i] == "(") - (source[i] == ")")
            if not depth:
                gradients.add(source[found.start():i+1])
                break
    return dict(variables=variables, fonts=fonts, cssColors=colors, gradientHints=sorted(gradients))


def handoff(snapshot, platform, width):
    nodes = snapshot["layers"]
    root = snapshot["node"]
    frame = box(nodes[root])
    if not frame or not math.isfinite(width) or width <= 0:
        raise ValueError("请使用有尺寸的画板，并提供正数目标逻辑宽度")
    scale = width / frame[2]
    if not math.isfinite(scale):
        raise ValueError("缩放比例超出范围")
    layers = {}
    for key, row in nodes.items():
        rect = box(row)
        if rect and key == root:
            rect[:2] = [0, 0]
        layers[key] = {"parent": row["parent"], "hidden": row["hidden"], "name": row["name"],
                       "box": [round(n*scale, 4) for n in rect] if rect else None}
    tokens = snapshot.get("styles", {})
    colors = {c: "#"+c[7:]+c[1:7] if platform == "android" and len(c) == 9 else c
              for c in tokens.get("cssColors", [])}
    return dict(platform=platform, unit={"android": "dp", "ios": "pt", "web": "css px"}[platform],
                scale=scale, layers=layers, colors=colors, originalFonts=tokens.get("fonts", {}),
                gradientHints=tokens.get("gradientHints", []))


def changes(old, new):
    for field in ("source", "requestedKey", "node"):
        if not old[field] or old[field] != new[field]:
            raise ValueError("快照来源、文件或节点不一致，请用同一通道重新采集")
    a, b = old["layers"], new["layers"]
    added, removed = sorted(b.keys()-a.keys()), sorted(a.keys()-b.keys())
    modified = {k: sorted(f for f in b[k] if a[k].get(f) != b[k][f])
                for k in sorted(a.keys() & b.keys()) if a[k] != b[k]}
    refresh = set()
    for key in added + list(modified):
        refresh.add(key)
        if "parent" in modified.get(key, []):
            refresh.add(a[key]["parent"])
    for key in removed:
        while key and key not in b:
            key = a[key]["parent"]
        refresh.add(key)
    differences = {}
    if ("preview" in old) != ("preview" in new):
        raise ValueError("请对比两份树快照或两份采集清单")
    if "preview" in new:
        for field in ("styles", "designReference", "preview", "candidates"):
            if old[field] != new[field]:
                differences[field] = True
                refresh.add(new["node"])
    # Return the smallest surviving frames/instances that own affected layers.
    targets = set()
    for key in refresh:
        while key and key != new["node"] and b[key]["type"] not in ("frame", "instance", "component"):
            key = b[key]["parent"]
        if key:
            targets.add(key)
    return dict(added=added, removed=removed, modified=modified, evidenceChanged=differences,
                refresh=sorted(targets), scope="bundle" if "preview" in new else "metadata")
