"""Original deadline, interruption, and containment tests."""

from pathlib import Path
import unittest
from unittest.mock import patch

import sql_capture_worker_recovery as runner


class FakeProcess:
    def __init__(self, alive_after_first_join: bool, alive_after_terminate: bool = False):
        self.alive = alive_after_first_join
        self.alive_after_terminate = alive_after_terminate
        self.joins: list[int] = []
        self.terminated = False
        self.killed = False
        self.pid = 1234

    def start(self) -> None:
        pass

    def join(self, seconds: int) -> None:
        self.joins.append(seconds)

    def is_alive(self) -> bool:
        return self.alive

    def terminate(self) -> None:
        self.terminated = True
        self.alive = self.alive_after_terminate

    def kill(self) -> None:
        self.killed = True
        self.alive = False


class WorkerRecoveryTests(unittest.TestCase):
    def test_parent_enforces_deadline_and_kills_unresponsive_worker(self) -> None:
        done = FakeProcess(False)
        self.assertTrue(runner._join_or_stop(done))
        self.assertEqual(done.joins, [270])
        hung = FakeProcess(True, alive_after_terminate=True)
        self.assertFalse(runner._join_or_stop(hung))
        self.assertTrue(hung.terminated)
        self.assertTrue(hung.killed)
        self.assertEqual(hung.joins, [270, 5, 5])

    def test_interrupted_parent_reaps_worker_and_records_timing(self) -> None:
        class InterruptedProcess(FakeProcess):
            def join(self, seconds: int) -> None:
                if seconds == 270:
                    raise KeyboardInterrupt()
                super().join(seconds)

        worker = InterruptedProcess(True)
        captured = []
        with (
            patch.object(runner, "_remove_unpublished"),
            patch.object(runner, "_atomic_json", side_effect=lambda *args: captured.append(args[1])),
        ):
            with self.assertRaisesRegex(RuntimeError, "supervise"):
                runner._supervise_worker(worker, Path("fictional-run"))
        self.assertTrue(worker.terminated)
        self.assertEqual(captured[0]["error"]["category"], "parent_interrupted")
        self.assertIn("started_at_utc", captured[0])
        self.assertIn("finished_at_utc", captured[0])
        self.assertIn("elapsed_seconds", captured[0])

    def test_uncontained_worker_keeps_outputs_untouched(self) -> None:
        class StubbornProcess(FakeProcess):
            def terminate(self) -> None:
                self.terminated = True

            def kill(self) -> None:
                self.killed = True

        worker = StubbornProcess(True, alive_after_terminate=True)
        with (
            patch.object(runner, "_remove_unpublished") as remove,
            patch.object(runner, "_atomic_json") as publish,
        ):
            with self.assertRaises(runner.WorkerNotStoppedError) as caught:
                runner._supervise_worker(worker, Path("fictional-run"))
        self.assertEqual(caught.exception.pid, 1234)
        remove.assert_not_called()
        publish.assert_not_called()
