#!/usr/bin/env python3
"""Render the diagram sources with an opaque white SVG canvas."""

import os
from pathlib import Path
import re
import subprocess


DIRECTORY = Path(__file__).resolve().parent
BACKGROUND = '<rect width="100%" height="100%" fill="#ffffff"/>'


def main():
    environment = os.environ.copy()
    environment["JAVA_TOOL_OPTIONS"] = (
        environment.get("JAVA_TOOL_OPTIONS", "") + " -Djava.awt.headless=true"
    ).strip()
    sources = sorted(DIRECTORY.glob("*.puml"))
    subprocess.run(
        ["plantuml", "-tsvg", *(str(source) for source in sources)],
        env=environment,
        check=True,
    )
    subprocess.run(
        ["python3", str(DIRECTORY / "render-component-overview.py")],
        env=environment,
        check=True,
    )
    for source in sources:
        output = source.with_suffix(".svg")
        svg = output.read_text(encoding="utf-8")
        svg, count = re.subn(r"(<svg\b[^>]*>)", r"\1" + BACKGROUND, svg, count=1)
        if count != 1:
            raise ValueError(f"{output}: missing SVG root")
        output.write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    main()
