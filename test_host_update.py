"""Host-only tests. No live checkout, Docker access or network required."""
import unittest
from unittest.mock import patch
import host_update as host

TARGET = "a" * 40
OLD = "sha256:" + "b" * 64


class HostTests(unittest.TestCase):
    def setUp(self):
        runner = patch.object(host, "run", side_effect=self.fake)
        self.run = runner.start()
        self.addCleanup(runner.stop)
        self.dirty = False
        self.fail = ""
        self.calls = []

    def fake(self, *args, **options):
        self.calls.append(args)
        if args[:3] == ("git", "remote", "get-url"):
            return host.ORIGIN
        if args[:3] == ("git", "rev-parse", "--abbrev-ref"):
            return "main"
        if args[:2] == ("git", "rev-parse") or args[-1] == "SSM_REVISION":
            return TARGET
        if args[:2] == ("git", "status"):
            return " M local" if self.dirty else ""
        if args[:2] == ("docker", "inspect"):
            return OLD
        if args[:5] == (*host.COMPOSE, "ps"):
            return "c" * 64
        if self.fail and self.fail in args:
            self.fail = ""
            raise RuntimeError("test failure")
        return ""

    def test_deploy_sequence(self):
        progress = []
        self.assertEqual(host.deploy(TARGET, progress.append), "success")
        self.assertEqual(progress, ["building", "backup", "starting"])
        self.assertIn(("git", "merge", "--ff-only", "--no-edit", TARGET), self.calls)
        self.assertIn(("docker", "exec", "c"*64, "python", "-c", host.BACKUP), self.calls)
        self.run.assert_any_call(*host.COMPOSE, "build", "seed", timeout=1200, revision=TARGET)

    def test_wrong_target_or_dirty_checkout_never_deploys(self):
        host.process("main")
        self.run.assert_not_called()
        self.assertEqual(host.deploy("d"*40), "changed")
        self.dirty = True
        self.assertEqual(host.deploy(TARGET), "dirty")
        self.assertFalse(any(args[0] == "docker" for args in self.calls))

    def test_build_failure_keeps_running_container(self):
        self.fail = "build"
        with self.assertRaises(RuntimeError):
            host.deploy(TARGET, lambda _: None)
        self.assertFalse(any("up" in args for args in self.calls))

    def test_unhealthy_candidate_restores_previous_image(self):
        self.fail = "up"
        with self.assertLogs(level="ERROR"):
            self.assertEqual(host.deploy(TARGET, lambda _: None), "rollback")
        self.assertIn(("docker", "image", "tag", OLD, "ssm:local"), self.calls)
        self.assertEqual(sum("up" in args for args in self.calls), 2)
