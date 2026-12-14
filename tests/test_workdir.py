"""The OrgAgent's working directory when the task names none: the container's own (image WORKDIR), not always /app.
2026-12-03 calibration: three Terminal-Bench 4.1 images work in /workspace and have no /app; the member of
intrastat-meldung reported that /app did not exist and could not run a command."""
import asyncio
import unittest

from orgbench_preview.agents import org


class Result:
    def __init__(self, stdout='', return_code=0):
        self.stdout, self.stderr, self.return_code = stdout, None, return_code


class Environment:
    def __init__(self, stdout='', return_code=0, error=None):
        self.answer, self.error, self.commands = Result(stdout, return_code), error, []

    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
        self.commands.append((command, cwd, user))
        if self.error:
            raise self.error
        return self.answer


def workdir(environment):
    return asyncio.run(org.image_workdir(environment))


class ImageWorkdirTest(unittest.TestCase):
    def test_reads_the_containers_own_directory(self):
        environment = Environment('/workspace\n')
        self.assertEqual(workdir(environment), '/workspace')
        # no cwd and no user: Harbor then runs it where the image's WORKDIR puts it, as the agent's default user
        self.assertEqual(environment.commands, [('pwd', None, None)])
        self.assertEqual(workdir(Environment('/app/sglang\n')), '/app/sglang')

    def test_falls_back_to_app(self):
        for environment in (Environment('/\n'), Environment('', 1), Environment('relative\n'),
                            Environment(error=RuntimeError('container gone'))):
            self.assertEqual(workdir(environment), '/app')


if __name__ == '__main__':
    unittest.main()
