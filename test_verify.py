import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from verify import LOCK, load_lock


class ReferenceValidationTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.hub = Path(scratch.name)
        self.repo = self.hub / "fixture"
        self.repo.mkdir()
        shutil.copyfile(LOCK.with_name("verify.py"), self.hub / "verify.py")
        self.git("init", "-q")
        (self.repo / "model").mkdir()
        (self.repo / "model/input").write_text("blue")
        self.git("add", "model/input")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
                 "-c", "commit.gpgsign=false", "commit", "--no-verify", "-qm", "test data")
        commit = self.git("rev-parse", "HEAD")
        self.entries = {}
        for name, subdir, rev, expected in [
            ("root", ".", "HEAD^{tree}", "model/input"), ("subtree", "model", "HEAD:model", "input")
        ]:
            self.entries[name] = {
                "url": "https://github.com/example/fixture", "commit": commit,
                "tree": self.git("rev-parse", rev), "subdir": subdir,
                "smoke": [sys.executable, "-c", f"from pathlib import Path; assert Path('{expected}').read_text() == 'blue'"],
            }

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True).strip()

    def invoke(self, *args):
        (self.hub / LOCK.name).write_text(json.dumps(self.entries))
        return subprocess.run([sys.executable, self.hub / "verify.py", *args],
                              cwd=self.hub, capture_output=True, text=True)

    def test_shipped_manifest_is_valid(self):
        self.assertEqual(len(load_lock(LOCK)), 9)

    def test_root_and_subtree_run_from_separate_directories(self):
        result = self.invoke("--checkout", "root", self.repo, "--checkout", "subtree", self.repo, "--run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("running smoke test"), 2)

    def test_wrong_tree_stops_before_any_test(self):
        self.entries["subtree"]["tree"] = "0" * 40
        result = self.invoke("--checkout", "root", self.repo, "--checkout", "subtree", self.repo, "--run")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("tree differs", result.stderr)
        self.assertNotIn("running smoke test", result.stdout)

    def test_wrong_commit_and_modified_source_rejected(self):
        self.entries["root"]["commit"] = "0" * 40
        result = self.invoke("--checkout", "root", self.repo)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("HEAD differs", result.stderr)
        (self.repo / "model/input").write_text("red")
        result = self.invoke("--checkout", "subtree", self.repo)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("local changes", result.stderr)

    def test_smoke_failure_propagates(self):
        self.entries["root"]["smoke"] = [sys.executable, "-c", "raise SystemExit(2)"]
        result = self.invoke("--checkout", "root", self.repo, "--run")
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
