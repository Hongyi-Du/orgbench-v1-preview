"""Relative paths from the command line must reach member processes as absolute paths.

Members run with their own home folder as working directory, so a relative settings or run path given on the
command line points into the wrong folder there (2026-11-18: --run-dir runs/x made every member exit at once with
"Settings file not found").
"""
import os
from pathlib import Path
import tempfile
import unittest

from orgbench_preview import route
from orgbench_preview.members import cli_timeout_env
from orgbench_preview.runner import RunConfig, Runner


class RelativePathTest(unittest.TestCase):
    def setUp(self):
        self.old_cwd = os.getcwd()
        self.tmp = tempfile.TemporaryDirectory()
        os.chdir(self.tmp.name)

    def tearDown(self):
        os.chdir(self.old_cwd)
        self.tmp.cleanup()

    def test_runner_makes_run_dir_absolute(self):
        runner = Runner(RunConfig(mode='solve', tasks=[], model='m', run_dir='runs/x'))
        self.assertTrue(runner.run_dir.is_absolute())
        self.assertEqual(runner.run_dir, Path(self.tmp.name).resolve() / 'runs' / 'x')
        self.assertTrue(runner.state.is_absolute())

    def test_settings_argument_is_absolute(self):
        args = route.cli_settings_args('user-settings', 'state')
        self.assertEqual(args[0], '--settings')
        self.assertTrue(Path(args[1]).is_absolute())
        self.assertTrue(Path(args[1]).is_file())


class CliTimeoutTest(unittest.TestCase):
    def test_shell_tool_waits_as_long_as_the_bridge(self):
        env = cli_timeout_env(600, 1800)
        self.assertEqual(env['BASH_DEFAULT_TIMEOUT_MS'], '630000')
        self.assertEqual(env['BASH_MAX_TIMEOUT_MS'], '1830000')
        self.assertEqual(env['CLAUDE_CODE_DISABLE_BACKGROUND_TASKS'], '1')

    def test_prompt_tells_members_to_cover_long_commands(self):
        from orgbench_preview.members import render_prompt
        text = render_prompt('r1', ['r1'], 'task', '/app', 0.0, '', exec_timeout=600, exec_max_timeout=1800)
        self.assertIn('up to 1830000 ms', text)

    def test_prompt_teaches_the_write_path_that_passes_the_permission_check(self):
        # 2026-11-18: heredocs and contents inside the quoted command were refused by the member CLI's permission
        # check; the Write tool into the member's own folder plus --stdin < file passed.
        from orgbench_preview.members import ENTRY, render_prompt
        text = render_prompt('r1', ['r1'], 'task', '/app', 0.0, '')
        self.assertIn("%s r1 'cat > /path/in/environment' --stdin < yourfile" % ENTRY, text)
        self.assertIn('Write tool', text)
        self.assertNotIn("<<'EOF'", text)


if __name__ == '__main__':
    unittest.main()
