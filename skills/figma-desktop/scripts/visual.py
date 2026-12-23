"""Bounded 8-bit, non-interlaced PNG inspection and offline visual review."""
import base64
import struct
import zlib

SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_PIXELS = 5_000_000


def decode(blob):
    if not blob.startswith(SIGNATURE):
        raise ValueError("需要 PNG 文件")
    pos = 8
    compressed = bytearray()
    seen = set()
    while pos + 12 <= len(blob):
        length, name = struct.unpack_from(">I4s", blob, pos)
        end = pos + 8 + length
        if end + 4 > len(blob) or zlib.crc32(blob[pos+4:end]) != struct.unpack_from(">I", blob, end)[0]:
            raise ValueError("PNG 数据损坏")
        data = blob[pos+8:end]
        pos = end + 4
        if name == b"IHDR" and not seen and length == 13:
            w, h, depth, mode, comp, filt, interlace = struct.unpack(">IIBBBBB", data)
            channels = {0: 1, 2: 3, 4: 2, 6: 4}.get(mode)
            if not w or not h or w * h > MAX_PIXELS or depth != 8 or not channels or comp or filt or interlace:
                raise ValueError("请提供 500 万像素内的 8 位 RGB、RGBA 或灰度非交错 PNG")
        elif b"IHDR" not in seen or name in (b"IHDR", b"acTL", b"tRNS"):
            raise ValueError("不支持该 PNG 结构或透明格式")
        elif name == b"IDAT":
            compressed.extend(data)
        elif name == b"IEND" and not length and pos == len(blob):
            break
        elif name[0] < 97 and name != b"PLTE":
            raise ValueError("未知 PNG 块")
        seen.add(name)
    else:
        raise ValueError("PNG 缺少结尾")
    stride = w * channels
    expected = (stride + 1) * h
    decoder = zlib.decompressobj()
    try:
        raw = decoder.decompress(compressed, expected + 1)
    except zlib.error as exc:
        raise ValueError("PNG 解压失败") from exc
    if len(raw) != expected or not decoder.eof or decoder.unused_data:
        raise ValueError("PNG 像素长度异常")
    pixels = bytearray()
    prev = bytearray(stride)
    for start in range(0, expected, stride + 1):
        method = raw[start]
        if method > 4:
            raise ValueError("PNG 滤波类型异常")
        row = bytearray(raw[start+1:start+1+stride])
        if method:
            for i in range(stride):
                a = row[i-channels] if i >= channels else 0
                b = prev[i]
                if method == 4:
                    c = prev[i-channels] if i >= channels else 0
                    pa, pb, pc = abs(b-c), abs(a-c), abs(a+b-2*c)
                    offset = a if pa <= pb and pa <= pc else b if pb <= pc else c
                else:
                    offset = a if method == 1 else b if method == 2 else (a+b)//2
                row[i] = (row[i] + offset) & 255
        if channels == 4:
            pixels.extend(row)
        else:
            rgba = bytearray(w*4)
            for i in range(3):
                rgba[i::4] = row[(i if mode == 2 else 0)::channels]
            rgba[3::4] = row[1::2] if mode == 4 else b'\xff' * w
            pixels.extend(rgba)
        prev = row
    return w, h, pixels


def encode(w, h, pixels):
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    scan = b"".join(b"\0" + pixels[i:i+w*4] for i in range(0, len(pixels), w*4))
    return (SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(scan)) + chunk(b"IEND", b""))


def bounds(w, h, mask):
    left, top, right, bottom = w, h, 0, 0
    for y in range(h):
        row = mask[y*w:(y+1)*w].strip(b"\0")
        if row:
            line = mask[y*w:(y+1)*w]
            left = min(left, w-len(line.lstrip(b"\0")))
            right = max(right, len(line.rstrip(b"\0")))
            top, bottom = min(top, y), y+1
    return [left, top, right, bottom] if bottom else None


def inspect_png(blob):
    w, h, rgba = decode(blob)
    box = bounds(w, h, rgba[3::4])
    return {"px": [w, h], "alphaBounds": box,
            "transparentMargins": [box[0], box[1], w-box[2], h-box[3]] if box else None,
            "fullyTransparent": not box}


def compare(before, after, tolerance, output):
    if not 0 <= tolerance <= 255:
        raise ValueError("容差范围为 0–255")
    w, h, a = decode(before)
    x, y, b = decode(after)
    if (w, h) != (x, y):
        raise ValueError(f"像素尺寸不一致 {w}×{h} / {x}×{y}，请核对选区、倍率和安全区")
    mask = bytearray(w*h)
    heat = bytearray(w*h*4)
    for i in range(0, len(a), 4):
        if a[i:i+4] == b[i:i+4]:
            continue
        aa, ab = a[i+3], b[i+3]
        delta = max(abs(aa-ab), *(abs(a[j]*aa-b[j]*ab)/255 for j in range(i, i+3)))
        if delta > tolerance:
            mask[i//4] = 1
            heat[i:i+4] = b"\xff\x24\x57\xff"
    count = sum(mask)
    percent = round(100*count/(w*h), 6)
    def uri(pixels):
        return "data:image/png;base64," + base64.b64encode(encode(w, h, pixels)).decode()
    # Re-encode only decoded pixels. No links, paths or source metadata in HTML.
    page = f"""<!doctype html><html lang="zh"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>视觉核对</title><style>
body{{font:16px system-ui;margin:2rem;background:#11181e;color:#f0f4f8}}
header{{position:sticky;top:0;background:#11181e;z-index:2;padding:12px 0}}
section{{position:relative;width:{w}px;background:#fff}}img{{display:block}}#actual,#diff{{position:absolute;top:0}}
#actual{{opacity:.5}}#diff{{display:none}}input{{vertical-align:middle;accent-color:#66dfc1}}
</style><header><b>视觉核对 · {w} × {h}</b>　差异 {count} px（{percent}%）　容差 {tolerance}
<p>设计 <input aria-label="实现图透明度" type="range" value="50" oninput="document.getElementById('actual').style.opacity=this.value/100;document.getElementById('design').style.visibility=this.value==100?'hidden':'visible'"> 实现　
<label><input type="checkbox" onchange="document.getElementById('diff').style.display=this.checked?'block':'none'"> 显示红色差异</label></p>
需人工复核字体、交互及各状态</header>
<section><img id="design" alt="设计" src="{uri(a)}"><img id="actual" alt="实现" src="{uri(b)}"><img id="diff" alt="差异" src="{uri(heat)}"></section></html>"""
    with output.open("x", encoding="utf8") as stream:
        stream.write(page)
    return {"px": [w, h], "changedPixels": count, "percent": percent, "tolerance": tolerance,
            "differenceBounds": bounds(w, h, mask), "report": str(output), "review": "pending"}
