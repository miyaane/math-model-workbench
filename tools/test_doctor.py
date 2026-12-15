"""Readiness checks must not install packages or mistake skills for execution."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import doctor


class DoctorTests(unittest.TestCase):
    def setUp(self):
        base = Path(__file__).parent / '.test_tmp'
        base.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for name in ['AGENTS.md', 'WORKFLOW.md', 'competition.md', 'STATUS.md']:
            (self.root / name).write_text('Synthetic diagnostic fixture')

    def test_default_does_not_compile_and_optional_missing_does_not_block_core(self):
        def package(name, module, imports):
            return dict(status='missing') if name in doctor.SCIENCE else dict(status='metadata_found', version='1')
        with patch.object(doctor, 'package_check', side_effect=package), patch.object(doctor, 'tex_probe', side_effect=AssertionError('not requested')):
            result = doctor.diagnose(self.root)
        self.assertTrue(result['core_ready'])
        self.assertEqual(result['tex_probe']['status'], 'not_run')

    def test_wrong_required_version_and_core_missing_are_not_ready(self):
        (self.root / 'requirements.txt').write_text('pypdf==99\n')
        with patch.object(doctor, 'package_check', return_value=dict(status='metadata_found', version='1')):
            self.assertFalse(doctor.diagnose(self.root)['core_ready'])
        with patch.object(doctor, 'package_check', return_value=dict(status='missing')):
            self.assertFalse(doctor.diagnose(self.root)['core_ready'])

    def test_skill_file_does_not_mean_skill_ran(self):
        skill = self.root / 'skills/nature-reviewer'
        skill.mkdir(parents=True)
        (skill / 'SKILL.md').write_text('Synthetic skill placeholder')
        report = doctor.diagnose(self.root, skills_dir=self.root / 'skills')
        self.assertEqual(report['skills']['nature-reviewer']['status'], 'file_found_not_executed')


if __name__ == '__main__':
    unittest.main()
