import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main() -> int:
    root = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    inherited = ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "HOME", "USERPROFILE")
    env = {name: os.environ[name] for name in inherited if name in os.environ}
    env.update(
        {
            "ALLOWED_HOSTS": "localhost,127.0.0.1,testserver",
            "BREVO_API_KEY": "",
            "BREVO_SENDER_EMAIL": "",
            "DATABASE_URL": "sqlite:///:memory:",
            "DEBUG": "True",
            "DJANGO_SETTINGS_MODULE": "config.settings",
            "EMAIL_HOST": "",
            "EMAIL_HOST_PASSWORD": "",
            "EMAIL_HOST_USER": "",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHON_DOTENV_DISABLED": "1",
            "PYTHONUTF8": "1",
            "RUFF_NO_CACHE": "true",
            "SECRET_KEY": "local-check-only-nonproduction-key",
        }
    )

    with tempfile.TemporaryDirectory(prefix="savoure-staged-") as directory:
        prefix = str(Path(directory)) + os.sep
        subprocess.run(
            ["git", "checkout-index", "--all", f"--prefix={prefix}"], cwd=root, check=True
        )
        checks = (
            ("Ruff", [sys.executable, "-B", "-m", "ruff", "check", "."]),
            (
                "Migration consistency",
                [sys.executable, "-B", "manage.py", "makemigrations", "--check", "--dry-run"],
            ),
            ("Django tests", [sys.executable, "-B", "manage.py", "test"]),
        )
        for label, command in checks:
            print(f"\nChecking staged content: {label}", flush=True)
            result = subprocess.run(command, cwd=directory, env=env, check=False)
            if result.returncode:
                print(f"{label} failed; commit blocked.", file=sys.stderr)
                return result.returncode

    print("\nStaged checks passed; task compliance still requires human review.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
