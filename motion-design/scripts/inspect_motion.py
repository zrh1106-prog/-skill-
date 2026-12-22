"""Read-only checks for standalone SVG and animated WebP/GIF files."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET


def inspect_svg(path):
    root = ET.parse(path).getroot()
    if root.tag.split("}")[-1] != "svg":
        raise ValueError("根元素不是 SVG")
    ids, tags = Counter(), Counter()
    refs, links = set(), set()
    embedded = 0
    url_pattern = re.compile(r"""url\(\s*['"]?([^'")\s]+)['"]?\s*\)""", re.I)
    for node in root.iter():
        tag = node.tag.split("}")[-1]
        tags[tag] += 1
        if node.get("id"):
            ids[node.get("id")] += 1
        values = []
        for key, value in node.items():
            if key.split("}")[-1] == "href":
                values.append(value.strip())
            else:
                values.extend(url_pattern.findall(value))
        if tag == "style":
            css = re.sub(r"/\*.*?\*/", "", node.text or "", flags=re.S)
            values.extend(url_pattern.findall(css))
        for value in values:
            if value.startswith("#"):
                refs.add(value[1:])
            elif value.lower().startswith("data:"):
                embedded += 1
            elif value:
                links.add(value)
    return {
        "format": "SVG", "width": root.get("width"), "height": root.get("height"),
        "viewBox": root.get("viewBox"),
        "elements": {k: tags[k] for k in ("image", "filter", "style", "script",
                     "animate", "animateTransform", "animateMotion", "set")},
        "duplicate_ids": sorted(k for k, n in ids.items() if n > 1),
        "unresolved_fragments": sorted(refs.difference(ids)),
        "data_uri_uses": embedded, "nonlocal_or_file_link_count": len(links),
    }


def inspect_animation(path, details):
    try:
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError("读取 GIF/WebP 需要带 Pillow 的 Python 环境") from exc
    with Image.open(path, formats=["GIF", "WEBP"]) as im:
        loop = im.info.get("loop")
        durations = []
        for index in range(im.n_frames):
            im.seek(index)
            im.load()  # WebP populates duration during decoding.
            durations.append(im.info.get("duration"))
        result = {
            "format": im.format, "size_px": im.size, "frames": len(durations),
            "loop_metadata": loop, "first_ms": durations[0], "last_ms": durations[-1],
            "duration_ms_counts": dict(Counter(durations)),
            "one_pass_ms": None if None in durations else sum(durations),
        }
        if details:
            result["durations_ms"] = durations
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--frames", action="store_true", help="输出逐帧时长（毫秒）")
    args = parser.parse_args()
    failed = False
    for path in args.files:
        try:
            suffix = path.suffix.lower()
            if suffix == ".svg":
                data = inspect_svg(path)
            elif suffix in (".webp", ".gif"):
                data = inspect_animation(path, args.frames)
            else:
                raise ValueError("仅支持 .svg、.gif 和 .webp")
            print(json.dumps({"file": str(path), **data}, ensure_ascii=False))
        except (ET.ParseError, OSError, ValueError, RuntimeError, EOFError, SyntaxError) as exc:
            failed = True
            print(f"{path}: {exc}", file=sys.stderr)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
