"""Test-only projection of pinned historical observations to current resource names.

Never use this module in runtime acceptance. The recorded files and their raw
hashes remain unchanged; projected observations are synthetic regression inputs,
not a replay or qualification of the historical run.

Historical Lab A = Standalone Single-VTEP; Lab B = Standalone Multi-VTEP;
Lab C = Kubernetes Multi-VTEP. The exact keys below are archive identities;
never use them as current resource names. See docs/testing/terminology.md.
"""
from pathlib import Path
import hashlib
import json

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
_PINS = {
    'native-runtime-014c6k16.json': 'e8b8fa0274c8ca36dd24000ac78dd465935f100cd59fccd49097124f65b95a86',
    'multi-vtep-import-recovery-regression.json': '0c6b87344bc4ec1e7d68fbae94d59f16217479001003d416de5fc7d4f3b397a1',
    'multi-vtep-export-recovery-regression.json': '53903ac6594aae4026b5d67df8f3a1d0c5466b1010565486a4f7adab7c009110',
    'multi-vtep-external-rd-regression.json': '7e63d33aacf8992374947c540455274c6166039944db926b9019a45b82737374',
}
_IDENTITIES = {
    '/opt/lab-a/bin/gobgpd': '/opt/evpn-e2e/bin/gobgpd',
    'evpn-lab-a-ovn': 'evpn-standalone-single-vtep-ovn',
    'evpn-lab-b-ovn-a': 'evpn-standalone-multi-vtep-ovn-a',
    'lab-a-ext': 'single-vtep-ext',
    'lab-a-local-endpoint': 'single-vtep-local-endpoint',
    'lab-a-survivor-endpoint': 'single-vtep-survivor-endpoint',
    'lab-b-ext': 'multi-vtep-ext',
    'ls-lab-b': 'ls-multi-vtep',
    'lab-b-local-endpoint-a': 'multi-vtep-local-endpoint-a',
    'lab-b-local-endpoint-b': 'multi-vtep-local-endpoint-b',
    'lab-b-survivor-endpoint-a': 'multi-vtep-survivor-endpoint-a',
}


def load_original_fixture(name):
    """Read pinned original JSON without rewriting historical identities."""
    if name not in _PINS:
        raise ValueError("unsupported historical fixture")
    original = (_FIXTURES / name).read_bytes()
    if hashlib.sha256(original).hexdigest() != _PINS[name]:
        raise ValueError("historical fixture changed")
    return json.loads(original)


def load_projected_fixture(name):
    def project(value):
        if isinstance(value, str):
            return _IDENTITIES.get(value, value)
        if isinstance(value, dict):
            return {key: project(item) for key, item in value.items()}
        if isinstance(value, list):
            return [project(item) for item in value]
        return value

    return project(load_original_fixture(name))
