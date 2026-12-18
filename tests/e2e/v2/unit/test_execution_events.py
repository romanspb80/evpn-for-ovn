"""Diagnostic events must never be treated as acceptance or change dispatch."""
import contextlib
import io
import json
import unittest
from unittest.mock import patch

import run
from core import suite_contracts
from core.execution_events import EventStream, PREFIX, SCHEMA
from core.suite_runner import SuiteRunner
from core.semantic_steps import semantic_scope, step_call


def records(stream):
    return [json.loads(line[len(PREFIX):]) for line in stream.getvalue().splitlines() if line.startswith(PREFIX)]


class ExecutionEventsTests(unittest.TestCase):
    def test_paired_event_uses_monotonic_clock_and_local_sequence(self):
        sink = io.StringIO()
        with contextlib.redirect_stderr(sink), patch('core.execution_events.time.monotonic_ns', side_effect=[1000, 2501000]):
            with EventStream(suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP, 'test', 'run-123').span('PHASE', phase='setup'):
                pass
        first, end = records(sink)
        self.assertEqual([first['eventId'], end['eventId']], ['V2.PHASE.START', 'V2.PHASE.END'])
        self.assertEqual(first['schema'], SCHEMA)
        self.assertEqual(first['operationId'], end['operationId'])
        self.assertEqual([first['sequence'], end['sequence']], [1, 2])
        self.assertEqual(end['elapsedMs'], 2)
        self.assertTrue(end['timestamp'].endswith('Z'))
        self.assertEqual(end['runIdentity'], 'run-123')
        self.assertEqual(end['status'], 'RETURNED')

    def test_error_and_interrupt_preserve_original_exception(self):
        for error, status in [(ValueError('secret\ninput'), 'ERROR'), (KeyboardInterrupt(), 'INTERRUPTED')]:
            sink = io.StringIO()
            with self.subTest(status=status), contextlib.redirect_stderr(sink):
                with self.assertRaises(type(error)) as raised:
                    with EventStream(None, 'test').span('CLEANUP', phase='cleanup'):
                        raise error
                self.assertIs(raised.exception, error)
            self.assertEqual(records(sink)[-1]['status'], status)
            self.assertNotIn('secret', sink.getvalue())

    def test_broken_diagnostic_sink_does_not_change_operation(self):
        class Broken(io.StringIO):
            def write(self, data):
                raise BrokenPipeError('closed')
        with contextlib.redirect_stderr(Broken()):
            with EventStream(None, 'test').span('CLEANUP', phase='cleanup'):
                self.assertTrue(True)
            with self.assertRaisesRegex(ValueError, 'original'):
                with EventStream(None, 'test').span('CLEANUP', phase='cleanup'):
                    raise ValueError('original')

    def test_invalid_identifiers_are_not_serialized(self):
        sink = io.StringIO()
        with contextlib.redirect_stderr(sink):
            EventStream('unknown', 'bad\ncomponent', '/secret/path').emit('V2.CASE.NOT_RUN', phase='execute', status='FAILED', reason='bad secret', case_id='x\nsecret')
        record = records(sink)[0]
        self.assertIsNone(record['profileId'])
        self.assertIsNone(record['runIdentity'])
        self.assertIsNone(record['component'])
        self.assertNotIn('reason', record)
        self.assertNotIn('caseId', record)
        self.assertNotIn('secret', sink.getvalue())

    def test_cli_phase_preserves_exact_command_and_exit_status(self):
        sink, stdout = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(sink), contextlib.redirect_stdout(stdout), patch.object(run.subprocess, 'run') as invoke:
            invoke.return_value.returncode = 17
            self.assertEqual(run.main(['--profile', 'standalone-single-vtep', '--phase', 'cleanup', '--authorization', '/secret/auth', '--evidence', '/secret/evidence']), 17)
        self.assertEqual(invoke.call_count, 1)
        self.assertEqual(stdout.getvalue(), '')
        self.assertNotIn('/secret', sink.getvalue())
        self.assertEqual(records(sink)[-1]['status'], 'EXIT_NONZERO')
        self.assertEqual(records(sink)[-1]['returncode'], 17)
        self.assertEqual(records(sink)[-1]['eventId'], 'V2.CLEANUP.END')

    def test_verify_stdout_remains_json_and_verdict_is_not_inferred(self):
        sink, stdout = io.StringIO(), io.StringIO()
        verdict = {'finalAcceptance': 'INCOMPLETE'}
        with contextlib.redirect_stderr(sink), contextlib.redirect_stdout(stdout), patch.object(SuiteRunner, 'validate_kubernetes_finalization', return_value=verdict):
            self.assertEqual(run.main(['--profile', 'kubernetes-multi-vtep', '--phase', 'verify', '--evidence', '/tmp/example', '--anchor-sha256', 'a'*64, '--cleanup-sha256', 'b'*64]), 1)
        self.assertEqual(json.loads(stdout.getvalue()), verdict)
        self.assertEqual(records(sink)[-1]['status'], 'INCOMPLETE')

    def test_all_profiles_reuse_observations_without_fake_case_duration(self):
        for profile in suite_contracts.PROFILES:
            with self.subTest(profile=profile):
                calls = []
                def handler():
                    calls.append(1)
                    return {'observations': {}, 'evidence': []}
                sink = io.StringIO()
                with contextlib.redirect_stderr(sink):
                    result = SuiteRunner().execute(profile_id=profile, execute=False, run_identity='test-run', source_snapshot={}, artifact_identity={}, case_handlers={'case-control-plane-baseline': handler})
                events = records(sink)
                starts = [e for e in events if e['eventId'] == 'V2.CASE.START']
                ends = [e for e in events if e['eventId'] == 'V2.CASE.END']
                reused = [e for e in events if e['eventId'] == 'V2.CASE.REUSE']
                self.assertEqual(len(calls), 1)
                self.assertEqual(len(starts), len(ends))
                self.assertTrue(reused)
                self.assertTrue(all('elapsedMs' not in e and e['reusedFrom'] for e in reused))
                self.assertEqual(len(result['contracts']), len(SuiteRunner().resolve(profile)))
                self.assertNotIn('events', result)

    def test_failed_case_does_not_run_blocked_mutation(self):
        def fail():
            raise RuntimeError('private exception')
        sink = io.StringIO()
        with contextlib.redirect_stderr(sink):
            result = SuiteRunner().execute(profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP, execute=True, run_identity='test-run', source_snapshot={}, artifact_identity={}, case_handlers={'case-control-plane-baseline': fail})
        events = records(sink)
        self.assertEqual([e['status'] for e in events if e['eventId']=='V2.CASE.END'], ['FAILED'])
        self.assertTrue(any(e.get('reason')=='blocked-prerequisites' for e in events))
        self.assertNotIn('private exception', sink.getvalue())
        self.assertTrue(any(c['status']=='FAILED' for c in result['contracts']))

    def test_step_inside_actual_case_scope_and_reuse(self):
        calls = []
        def handler():
            result = step_call("CONTROL.BASELINE", lambda: calls.append(1) or {"a": 1})
            self.assertEqual(result, {"a": 1})
            return {"observations": result, "evidence": []}
        for profile in suite_contracts.PROFILES:
            with self.subTest(profile=profile):
                sink = io.StringIO()
                with contextlib.redirect_stderr(sink):
                    SuiteRunner().execute(profile_id=profile, execute=False, run_identity="test-run",
                                          source_snapshot={}, artifact_identity={},
                                          case_handlers={"case-control-plane-baseline": handler})
                events = records(sink)
                steps = [e for e in events if e["eventId"].startswith("V2.STEP.")]
                self.assertEqual([e["status"] for e in steps], ["STARTED", "RETURNED"])
                self.assertEqual([e["stepId"] for e in steps], ["CONTROL.BASELINE"] * 2)
                self.assertEqual({e["contractId"] for e in steps}, {"TSV2-C001"})
                self.assertEqual({e["caseId"] for e in steps}, {"case-control-plane-baseline"})
                self.assertTrue(all(e["profileId"] == profile for e in steps))
                case_begin = next(e for e in events if e["eventId"] == "V2.CASE.START")
                self.assertEqual(case_begin["operationId"], steps[0]["operationId"])
        self.assertEqual(len(calls), 3)

    def test_failed_step_preserves_exception_and_scope_reset(self):
        sink = io.StringIO()
        failure = RuntimeError("private message")
        def explode():
            raise failure
        with contextlib.redirect_stderr(sink):
            with self.assertRaises(RuntimeError) as raised:
                with semantic_scope(EventStream(None, "test"), phase="execute"):
                    step_call("ENDPOINT.REMOVE", explode)
            self.assertIs(raised.exception, failure)
            step_call("ENDPOINT.RECREATE", lambda: None)
        self.assertEqual([e["status"] for e in records(sink)], ["STARTED", "ERROR"])
        self.assertNotIn("private message", sink.getvalue())
        self.assertNotIn("ENDPOINT.RECREATE", sink.getvalue())

    def test_invalid_step_is_not_serialized(self):
        sink = io.StringIO()
        with contextlib.redirect_stderr(sink):
            stream = EventStream(None, "test")
            stream.emit("V2.STEP.START", phase="execute", status="STARTED", step_id="unregistered")
            stream.emit("V2.CASE.START", phase="execute", status="STARTED", step_id="CONTROL.BASELINE")
        self.assertEqual(sink.getvalue(), "")


if __name__ == '__main__':
    unittest.main()
