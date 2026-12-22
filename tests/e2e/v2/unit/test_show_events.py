"""Viewer is diagnostic and read-only; no live lab or evidence mutation."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from core.execution_events import EventStream, PREFIX
from core.semantic_steps import semantic_scope, step_call
from show_events import main, render_lines


def sample_log():
    sink = io.StringIO()
    with contextlib.redirect_stderr(sink):
        stream = EventStream("standalone-multivtep-type2", "test", "synthetic-run")
        with semantic_scope(stream, phase="execute", case_id="case-lifecycle", contract_id="TSV2-C007"):
            step_call("ENDPOINT.REMOVE", lambda: None)
        stream.emit("V2.CASE.REUSE", phase="execute", status="PASSED", reused_from="TSV2-C007")
    return "raw component logs\n" + sink.getvalue()


class ShowEventsTests(unittest.TestCase):
    def test_plain_timeline_and_statistics_are_diagnostic_only(self):
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(render_lines(sample_log().splitlines(), out, err, summary=True), 0)
        rendered = out.getvalue()
        self.assertIn("Standalone Multi-VTEP", rendered)
        self.assertIn("V2.STEP.START ENDPOINT.REMOVE | STARTED", rendered)
        self.assertIn("V2.STEP.END ENDPOINT.REMOVE | RETURNED", rendered)
        self.assertIn("V2.CASE.REUSE | PASSED", rendered)
        self.assertIn("measured ends=1", rendered)
        self.assertIn("records, not verdicts", rendered)
        self.assertNotIn("raw component logs", rendered)
        self.assertNotIn("\x1b", rendered)
        self.assertEqual(err.getvalue(), "")

    def test_color_only_highlights_view_and_files_remain_byte_identical(self):
        raw = sample_log().encode()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "raw.log"
            path.write_bytes(raw)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(main(["--color", "always", str(path)]), 0)
            self.assertIn("\x1b[1;36mV2.STEP.START ENDPOINT.REMOVE", out.getvalue())
            self.assertEqual(path.read_bytes(), raw)

    def test_malformed_and_control_characters_are_not_echoed(self):
        valid = json.loads(sample_log().splitlines()[1][len(PREFIX):])
        valid["reason"] = "\x1b[31mPRIVATE"
        valid["unknown"] = "PRIVATE"
        broken = dict(valid, stepId="UNKNOWN")
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(render_lines([PREFIX+json.dumps(valid), PREFIX+json.dumps(broken),
                                      PREFIX+"{"], out, err), 2)
        self.assertIn("1 rendered, 2 malformed", err.getvalue())
        self.assertNotIn("PRIVATE", out.getvalue()+err.getvalue())
        self.assertNotIn("\x1b", out.getvalue())
        self.assertNotIn("UNKNOWN", out.getvalue())

    def test_empty_input_is_not_successful_view(self):
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(render_lines(["ordinary output"], out, err), 2)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("0 rendered", err.getvalue())
