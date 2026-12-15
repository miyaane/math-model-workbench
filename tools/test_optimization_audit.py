"""Synthetic negative controls for adoption audits; not competition evidence."""
import contextlib
import io
import json
import unittest
from unittest.mock import patch
import test_workbench as fixtures
from workbench import build_summary, main_cli
from optimization_audit import audit_optimization


class OptimizationAuditTest(unittest.TestCase):
    setUp = fixtures.WorkspaceTest.setUp
    put = fixtures.WorkspaceTest.put
    result_fixture = fixtures.WorkspaceTest.result_fixture

    def fixture(self, decision=False, check=False):
        record, _ = self.result_fixture()
        self.put('frozen_plan.md', 'Synthetic pre-run plan')
        self.put('adoption_gate.json', json.dumps({'checks': {'gain': check}, 'admissible': decision}))
        self.put('folds.json', '[]')
        record['artifacts'].append('adoption_gate.json')
        record['inputs'].append('folds.json')
        self.put('result.json', json.dumps(record))
        manifest = self.put('manifest.json', json.dumps({'schema_version': 1, 'runs': ['result.json']}))
        mapping = self.put('mapping.json', json.dumps({'selections': {}}))
        return record, manifest, mapping

    def test_rejection_is_valid_execution(self):
        _, manifest, mapping = self.fixture()
        result = audit_optimization(self.root, manifest, mapping)
        self.assertEqual(result['status'], 'records_consistent')
        self.assertTrue(result['rounds'][0]['all_declared_candidates_rejected'])

    def test_false_gain_cannot_be_declared_admissible(self):
        _, manifest, mapping = self.fixture(decision=True)
        result = audit_optimization(self.root, manifest, mapping)
        self.assertEqual(result['status'], 'failed')
        self.assertIn('gate_decision_mismatch', [i['code'] for i in result['issues']])

    def test_boolean_fields_reject_numeric_values(self):
        _, manifest, mapping = self.fixture()
        self.put('adoption_gate.json', '{"checks":{"gain":1},"admissible":true}')
        with self.assertRaises(ValueError):
            audit_optimization(self.root, manifest, mapping)

    def test_rejected_alias_requires_explicit_comparison_role(self):
        _, manifest, mapping = self.fixture()
        self.put('mapping.json', json.dumps({'selections': {'chosen': {'run': 'result.json', 'role': 'adopted'}}}))
        result = audit_optimization(self.root, manifest, mapping)
        self.assertIn('rejected_candidate_alias', [i['code'] for i in result['issues']])
        self.put('mapping.json', json.dumps({'selections': {'compare': {'run': 'result.json', 'role': 'comparison'}}}))
        self.assertEqual(audit_optimization(self.root, manifest, mapping)['status'], 'records_consistent')

    def test_same_folds_detected_across_different_paths(self):
        record, manifest, mapping = self.fixture()
        record['run_id'] = 'second'
        record['inputs'][-1] = 'other/folds.json'
        self.put('other/folds.json', '[]')
        record['artifacts'] = ['other/adoption_gate.json']
        self.put('other/adoption_gate.json', '{"checks":{"gain":false},"admissible":false}')
        self.put('other/frozen_plan.md', 'Synthetic plan')
        self.put('other/result.json', json.dumps(record))
        self.put('manifest.json', json.dumps({'schema_version': 1, 'runs': ['result.json', 'other/result.json']}))
        result = audit_optimization(self.root, manifest, mapping)
        self.assertEqual(result['status'], 'records_consistent')
        self.assertIn('validation_reused', [i['code'] for i in result['issues']])

    def test_multi_candidate_gates(self):
        _, manifest, mapping = self.fixture()
        self.put('adoption_gate.json', json.dumps({
            'one': {'checks': {'a': False}, 'admissible': False},
            'two': {'checks': {'a': True}, 'admissible': True}}))
        report = audit_optimization(self.root, manifest, mapping)
        self.assertEqual(report['declared_candidate_count'], 2)
        self.assertFalse(report['rounds'][0]['all_declared_candidates_rejected'])

    def test_unregistered_gate_is_error(self):
        record, manifest, mapping = self.fixture()
        record['artifacts'].remove('adoption_gate.json')
        self.put('result.json', json.dumps(record))
        result = audit_optimization(self.root, manifest, mapping)
        self.assertIn('gate_not_registered', [i['code'] for i in result['issues']])

    def test_cli_refuses_overwrite_and_stale_sources(self):
        _, manifest, _ = self.fixture()
        build_summary(self.root, manifest, self.root/'04_experiments/RESULTS_SUMMARY.md')
        arguments = ['workbench.py', '--root', str(self.root), 'optimization-audit', '--manifest', 'manifest.json', '--mapping', 'mapping.json', '--output', 'adoption_gate.json']
        with patch('sys.argv', arguments), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main_cli(), 2)
        self.put('model.py', 'Changed after freeze')
        arguments[-1] = 'audit.json'
        with patch('sys.argv', arguments), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main_cli(), 2)
        self.assertFalse((self.root/'audit.json').exists())

    def test_cli_protects_other_registered_inputs(self):
        record, manifest, _ = self.fixture()
        self.put('protected.json', '{"workflow_check_type":"optimization_audit","value":42}')
        record['inputs'].append('protected.json')
        self.put('result.json', json.dumps(record))
        build_summary(self.root, manifest, self.root/'04_experiments/RESULTS_SUMMARY.md')
        arguments = ['workbench.py', '--root', str(self.root), 'optimization-audit', '--manifest', 'manifest.json', '--mapping', 'mapping.json', '--output', 'protected.json']
        with patch('sys.argv', arguments), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main_cli(), 2)
        self.assertEqual(json.loads((self.root/'protected.json').read_text())['value'], 42)


if __name__ == '__main__':
    unittest.main()
