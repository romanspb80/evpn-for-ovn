"""Verify actual namespace arguments at the profile adapter boundary."""
import subprocess
import unittest
from pathlib import Path
from unittest import mock
from profiles.standalone_single_vtep import adapter as a
from profiles.standalone_multi_vtep import adapter as b


class ForwardingNamespaceTests(unittest.TestCase):
    def test_single_vtep_paths(self):
        runtime = mock.Mock()
        result = subprocess.CompletedProcess([], 0, '', '')
        runtime.ovn.return_value = runtime.external.return_value = result
        adapter = a.build_standalone_single_vtep_forwarding_adapter(runtime)
        expected = {'a-to-external-vxlan': (runtime.ovn, 'single-vtep-local'),
                    'external-to-a-vxlan': (runtime.external, 'single-vtep-external')}
        for path in a.build_standalone_single_vtep_forwarding_profile().paths:
            with self.subTest(path=path.path_id):
                call, ns = expected[path.path_id]
                adapter.verify_workload_connectivity(path, adapter.generate_workload_traffic(path))
                call.assert_called_with('ip', 'netns', 'exec', ns, 'ping', '-n', '-c', '3', '-W', '3', path.destination_workload_ip, check=False)

    def test_multi_vtep_paths_active_and_learning(self):
        runtime = mock.Mock()
        runtime.evidence = Path('/tmp')
        runtime.run_identity = 'test-run'
        adapter = b.build_standalone_multi_vtep_forwarding_adapter(runtime)
        expected = {'multi-vtep-local-endpoint-a': (b.OVN_A, 'multi-vtep-local-a'),
                    'multi-vtep-local-endpoint-b': (b.OVN_B, 'multi-vtep-local-b'),
                    'multi-vtep-external-endpoint': (b.EXTERNAL, 'multi-vtep-external')}
        for path in b.build_standalone_multi_vtep_forwarding_profile().paths:
            with self.subTest(path=path.path_id):
                container, ns = expected[path.source_endpoint]
                adapter.generate_workload_traffic(path)
                runtime.ping.assert_called_with(container, ns, path.destination_workload_ip)
                with mock.patch.object(b, 'docker_exec', return_value=subprocess.CompletedProcess([], 0, '', '')) as execute:
                    adapter.prime_workload_learning(path)
                    execute.assert_called_once_with(container, 'ip', 'netns', 'exec', ns, 'ping', '-n', '-c', '2', '-W', '3', path.destination_workload_ip, check=False, timeout=30)

    def test_single_vtep_failure_includes_command_result(self):
        runtime = mock.Mock()
        runtime.ovn.return_value = subprocess.CompletedProcess([], 1, 'output', 'namespace error')
        adapter = a.build_standalone_single_vtep_forwarding_adapter(runtime)
        path = a.build_standalone_single_vtep_forwarding_profile().paths[0]
        with self.assertRaisesRegex(a.LabError, 'namespace error'):
            adapter.verify_workload_connectivity(path, adapter.generate_workload_traffic(path))

    def test_multi_vtep_failure_includes_command_result(self):
        runtime = b.StandaloneMultiVtep(Path('/tmp'), execute=True)
        with mock.patch.object(b, 'docker_exec', return_value=subprocess.CompletedProcess([], 1, 'output', 'namespace error')), mock.patch.object(b.time, 'sleep'):
            with self.assertRaisesRegex(b.LabError, 'namespace error'):
                runtime.ping(b.OVN_A, 'multi-vtep-local-a', '10.200.1.20')
