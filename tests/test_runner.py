"""runner.py starts the chip_route gate, and says what it means when idle."""
import contextlib
import io
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

LAB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB))
import runner  # noqa: E402


class OpenGuard:
    breach = None

    def __init__(self, **kw):
        pass

    def preflight(self):
        return True

    def summary(self):
        return {}


class RunnerTest(unittest.TestCase):
    def test_route_gate_can_be_started(self):
        real = subprocess.run

        def refuse_after_starting(cmd, **kw):
            real(cmd, **kw)  # the gate must start on a fresh clone
            return subprocess.CompletedProcess(cmd, 3, "", "test refusal")

        # always refuse, so a test on the GPU host never takes the lock
        with mock.patch.object(runner, "Guard", OpenGuard), \
                mock.patch.object(runner.subprocess, "run", refuse_after_starting):
            res = runner.run("E1")
        self.assertEqual(res["verdict"], "ABORTED")
        self.assertIn("test refusal", res["reason"])

    def test_idle_message_does_not_claim_the_queue_is_empty(self):
        out = io.StringIO()
        with mock.patch.object(runner, "claim", lambda: None), \
                contextlib.redirect_stdout(out):
            self.assertEqual(runner.main(), 0)
        self.assertNotIn("nothing unchecked", out.getvalue())


if __name__ == "__main__":
    unittest.main()
