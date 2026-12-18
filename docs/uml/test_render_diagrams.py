import unittest
import subprocess
import sys
import json
from pathlib import Path
from xml.etree import ElementTree


DIRECTORY = Path(__file__).resolve().parent
SVG = "{http://www.w3.org/2000/svg}"


class DiagramPreviewTests(unittest.TestCase):
    def test_every_source_has_an_opaque_white_preview(self):
        sources = sorted(DIRECTORY.glob("*.puml"))
        self.assertTrue(sources)
        self.assertEqual(
            {source.stem for source in sources},
            {preview.stem for preview in DIRECTORY.glob("*.svg")},
        )
        for source in sources:
            with self.subTest(source=source.name):
                root = ElementTree.parse(source.with_suffix(".svg")).getroot()
                self.assertEqual(root.tag, SVG + "svg")
                canvas = root[0]
                self.assertEqual(canvas.tag, SVG + "rect")
                self.assertEqual(canvas.get("width"), "100%")
                self.assertEqual(canvas.get("height"), "100%")
                self.assertEqual(canvas.get("fill"), "#ffffff")

    def test_testing_previews_have_opaque_white_canvases(self):
        folder = DIRECTORY.parent / "testing/diagrams"
        sequences = json.loads((folder / "sequence-sources.json").read_text())
        previews = {path.stem for path in folder.glob("*.svg")}
        self.assertEqual(previews, set(sequences) | {"framework-components"})
        for name in previews:
            with self.subTest(name=name):
                root = ElementTree.parse(folder / f"{name}.svg").getroot()
                canvas = root[0]
                self.assertEqual(canvas.tag, SVG + "rect")
                self.assertEqual((canvas.get("width"), canvas.get("height"), canvas.get("fill")),
                                 ("100%", "100%", "#ffffff"))
                self.assertIsNone(canvas.get("opacity"))
                self.assertIsNone(canvas.get("fill-opacity"))
        subprocess.run([sys.executable, "-B", str(folder / "render_sequences.py"), "--check"], check=True)


if __name__ == "__main__":
    unittest.main()
