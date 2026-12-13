"""Offline tests of the OneClick quality gate's fail-closed reporting."""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / 'oneclick_qa.py'
SPEC = importlib.util.spec_from_file_location('oneclick_qa', SCRIPT)
qa = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(qa)


class QualityGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch.object(qa, 'REPORT_DIR', Path(self.tmp.name) / 'qa')
        patch.start()
        self.addCleanup(patch.stop)

    def steps(self):
        return [('Fake compile', ['true'], Path(self.tmp.name), 10),
                ('Fake regression', ['true'], Path(self.tmp.name), 10)]

    def test_all_required_steps_pass_but_e2e_remains_unverified(self):
        with mock.patch.object(qa, 'required_checks', return_value=self.steps()), \
             mock.patch.object(qa, 'execute', return_value=(0, 'all good', 0.1)):
            self.assertEqual(qa.run(), 0)
        report = json.loads((qa.REPORT_DIR / 'LATEST_REPORT.json').read_text())
        self.assertIn('LIVE E2E NOT TESTED', report['overall'])
        self.assertEqual([x['status'] for x in report['checks'][:2]], ['PASS', 'PASS'])
        self.assertEqual(report['checks'][-1]['status'], 'NOT TESTED')
        self.assertTrue((qa.REPORT_DIR / 'LATEST_REPORT.md').exists())

    def test_any_required_failure_blocks_startup_and_is_reported(self):
        results = iter([(0, 'okay', 0.1), (1, 'FAILED assertion', 0.1)])
        with mock.patch.object(qa, 'required_checks', return_value=self.steps()), \
             mock.patch.object(qa, 'execute', side_effect=lambda *a: next(results)):
            self.assertEqual(qa.run(), 1)
        report = json.loads((qa.REPORT_DIR / 'LATEST_REPORT.json').read_text())
        self.assertIn('BLOCKED', report['overall'])
        self.assertEqual(report['checks'][1]['status'], 'FAIL')
        self.assertIn('FAILED assertion', (qa.REPORT_DIR / report['checks'][1]['log']).read_text())

    def test_setup_failure_produces_report_and_skips_tests(self):
        with mock.patch.object(qa, 'execute') as executor:
            self.assertEqual(qa.run(setup_failed=True), 1)
            executor.assert_not_called()
        report = json.loads((qa.REPORT_DIR / 'LATEST_REPORT.json').read_text())
        self.assertIn('SETUP FAILED', report['overall'])

    def test_redacts_common_secret_formats(self):
        self.assertNotIn('123secret', qa.redact('api_key=123secret'))
        self.assertNotIn('abcdefghijklmnopqrst', qa.redact('sk_abcdefghijklmnopqrst'))


if __name__ == '__main__':
    unittest.main()
