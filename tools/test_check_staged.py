import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("check_staged.py")


class StagedCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        subprocess.run(["git", "init", "--quiet"], cwd=self.root, check=True)

    def stage(self, content: str) -> None:
        (self.root / "manage.py").write_text(content, encoding="utf-8")
        subprocess.run(["git", "add", "manage.py"], cwd=self.root, check=True)

    def run_check(self) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["BREVO_API_KEY"] = "must-not-reach-checks"
        env["DATABASE_URL"] = "must-not-reach-checks"
        env["GOOGLE_TRANSLATE_API_KEY"] = "must-not-reach-checks"
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT)],
            cwd=self.root,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )

    def test_checks_staged_content_with_isolated_settings(self) -> None:
        self.stage(
            "import os\n\n"
            "assert os.environ['DATABASE_URL'] == 'sqlite:///:memory:'\n"
            "assert os.environ['BREVO_API_KEY'] == ''\n"
            "assert os.environ['PYTHON_DOTENV_DISABLED'] == '1'\n"
            "assert 'GOOGLE_TRANSLATE_API_KEY' not in os.environ\n"
            "print('staged version')\n"
        )
        (self.root / "manage.py").write_text("raise SystemExit(9)\n", encoding="utf-8")

        result = self.run_check()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("staged version", result.stdout)

    def test_failing_staged_check_blocks_commit(self) -> None:
        self.stage("raise SystemExit(7)\n")

        result = self.run_check()

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("commit blocked", result.stderr)

    def test_git_commit_is_blocked_by_hook(self) -> None:
        hooks = self.root / ".githooks"
        tools = self.root / "tools"
        hooks.mkdir()
        tools.mkdir()
        (hooks / "pre-commit").write_bytes(
            (SCRIPT.parent.parent / ".githooks" / "pre-commit").read_bytes()
        )
        (hooks / "pre-commit").chmod(0o755)
        (tools / "check_staged.py").write_bytes(SCRIPT.read_bytes())
        (self.root / "pyproject.toml").write_text(
            '[project]\nname = "hook-test"\nversion = "0.1.0"\n', encoding="utf-8"
        )
        self.stage("raise SystemExit(7)\n")
        subprocess.run(
            ["git", "add", ".githooks", "tools", "pyproject.toml"], cwd=self.root, check=True
        )
        env = os.environ.copy()
        env["UV_PROJECT_ENVIRONMENT"] = sys.prefix
        result = subprocess.run(
            [
                "git",
                "-c",
                "core.hooksPath=.githooks",
                "-c",
                "user.name=Hook Test",
                "-c",
                "user.email=hook-test@example.invalid",
                "commit",
                "-m",
                "must not commit",
            ],
            cwd=self.root,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("commit blocked", result.stderr)
        head = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=self.root,
            capture_output=True,
            check=False,
        )
        self.assertNotEqual(head.returncode, 0)


if __name__ == "__main__":
    unittest.main()
