"""--member-cli with a relative path (2026-11-28). The runner hands the path to members, which run in their own member
folders, so a relative path that exists from the runner's folder has to become absolute. Before this fix,
runs/dry-subscription-route-1 passed tests/fake_cli.py, it did not resolve inside the member folder, and no member
started."""
import os
import tempfile
import unittest
from pathlib import Path

from orgbench_preview.members import member_cli_path


def write_stand_in(folder: str) -> Path:
    cli = Path(folder) / 'stand_in.py'
    cli.write_text('print(1)\n', encoding='utf-8')
    return cli


class RelativeMemberCliTest(unittest.TestCase):
    def test_an_existing_relative_path_becomes_absolute(self):
        with tempfile.TemporaryDirectory() as folder:
            cli = write_stand_in(folder)
            old = os.getcwd()
            os.chdir(folder)
            try:
                got = member_cli_path('stand_in.py')
            finally:
                os.chdir(old)
            self.assertTrue(os.path.isabs(got), got)
            self.assertEqual(Path(got), cli.resolve())

    def test_an_absolute_path_is_kept_as_given(self):
        with tempfile.TemporaryDirectory() as folder:
            cli = write_stand_in(folder)
            self.assertEqual(member_cli_path(str(cli)), str(cli))

    def test_names_and_missing_paths_are_left_alone(self):
        self.assertIsNone(member_cli_path(None))
        self.assertIsNone(member_cli_path('claude'))
        self.assertTrue(member_cli_path('agy').endswith('bin/agy_member.py'))
        self.assertEqual(member_cli_path('no-such-member-cli-here'), 'no-such-member-cli-here')


if __name__ == '__main__':
    unittest.main()
