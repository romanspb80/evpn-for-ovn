#!/usr/bin/env python3
"""Regenerate the deterministic white sequence previews (and optional DOT graph)."""
import argparse
import json
from pathlib import Path
import subprocess
import textwrap
from xml.etree import ElementTree as ET

DIRECTORY = Path(__file__).resolve().parent
NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", NS)


def element(parent, name, **attrs):
    return ET.SubElement(parent, f"{{{NS}}}{name}", {k.replace("_", "-"): str(v) for k, v in attrs.items()})


def text(parent, x, y, value, **attrs):
    element(parent, "text", x=x, y=y, **attrs).text = value


def sequence_svg(spec):
    lanes, rows = spec["lanes"], spec["rows"]
    left, lane_width, row_height, top = 660, 200, 74, 126
    width, height = left + len(lanes)*lane_width + 35, top+len(rows)*row_height+46
    root = ET.Element(f"{{{NS}}}svg", {"width": str(width), "height": str(height),
                                       "viewBox": f"0 0 {width} {height}", "role": "img"})
    element(root, "rect", width="100%", height="100%", fill="#ffffff")
    element(root, "title").text = spec["title"]
    desc = element(root, "desc")
    desc.text = "Time flows downward; each row maps a significant action to a V2 log marker. Arrows group operation boundaries, not individual network packets."
    defs = element(root, "defs")
    marker = element(defs, "marker", id="arrow", viewBox="0 0 10 10", refX=9, refY=5,
                     markerWidth=7, markerHeight=7, orient="auto-start-reverse")
    element(marker, "path", d="M 0 0 L 10 5 L 0 10 z", fill="#385a7a")
    g = element(root, "g", font_family="DejaVu Sans, sans-serif", fill="#142b40")
    text(g, 26, 34, spec["title"], font_size=25, font_weight="bold")
    text(g, 26, 60, "Action boundary and matching log identifier", font_size=15, fill="#48657c")
    text(g, 26, 96, "Action / log marker", font_size=16, font_weight="bold")
    for index, lane in enumerate(lanes):
        x = left + index*lane_width
        element(g, "rect", x=x-89, y=71, width=178, height=43, rx=8, fill="#edf4fa", stroke="#8ba4b7")
        lines = textwrap.wrap(lane, width=21)
        for i, line in enumerate(lines):
            text(g, x, 87+i*17 if len(lines)>1 else 97, line, text_anchor="middle", font_size=13, font_weight="bold")
        element(g, "line", x1=x, y1=114, x2=x, y2=height-32, stroke="#a9bac8", stroke_dasharray="5 6")
    for idx, row in enumerate(rows):
        y = top + idx*row_height
        element(g, "line", x1=24, y1=y, x2=width-24, y2=y, stroke="#e1e9ef")
        action_lines = textwrap.wrap(row["action"], width=67)
        assert len(action_lines) <= 2, row
        for i, line in enumerate(action_lines):
            text(g, 26, y+20+i*18, line, font_size=15, font_weight="bold")
        if row["event"]:
            assert len(row["event"]) <= 77, row
            text(g, 26, y+57, row["event"], font_size=14, font_family="DejaVu Sans Mono, monospace", fill="#005a87")
        x1, x2 = (left+row[key]*lane_width for key in ("from", "to"))
        a = y+36
        if x1 == x2:
            element(g, "path", d=f"M{x1},{a-12} h44 v24 H{x1+2}", fill="none", stroke="#385a7a",
                    stroke_width=2, marker_end="url(#arrow)")
        else:
            element(g, "line", x1=x1, y1=a, x2=x2, y2=a, stroke="#385a7a", stroke_width=2, marker_end="url(#arrow)")
    text(g, 26, height-14, "START/END = paired boundary; RETURNED does not mean PASS. See the retained raw evidence for acceptance.",
         font_size=13, fill="#48657c")
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)+b"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare deterministic sequence previews without writing")
    parser.add_argument("--flowchart", action="store_true", help="Also regenerate component graph using Graphviz dot")
    args = parser.parse_args()
    for name, spec in json.loads((DIRECTORY/"sequence-sources.json").read_text()).items():
        target = DIRECTORY/f"{name}.svg"
        raw = sequence_svg(spec)
        if args.check:
            if target.read_bytes() != raw:
                raise SystemExit(f"Out-of-date preview: {name}")
        else:
            target.write_bytes(raw)
    if args.flowchart:
        if args.check:
            parser.error("--flowchart is regeneration only")
        raw = subprocess.check_output(["dot", "-Tsvg", str(DIRECTORY/"framework-components.dot")])
        root = ET.fromstring(raw)
        canvas = ET.Element(f"{{{NS}}}rect", {"width": "100%", "height": "100%", "fill": "#ffffff"})
        root.insert(0, canvas)
        (DIRECTORY/"framework-components.svg").write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True)+b"\n")


if __name__ == "__main__":
    main()
