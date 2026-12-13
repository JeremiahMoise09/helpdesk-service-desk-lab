"""Check that the GLPI lab is up, and that only this PC can reach it.

Usage: uv run scripts/check_glpi.py
Exit code 0 = all checks passed, 1 = at least one failed.
"""
import subprocess
import sys
import urllib.request

URL = "http://localhost:8080"


def docker(*args: str) -> str:
    """Run a docker command and return its output. Raises an error if it fails."""
    result = subprocess.run(["docker", *args], capture_output=True, text=True, check=True, timeout=30)
    return result.stdout.strip()


def login_page_loads() -> bool:
    with urllib.request.urlopen(URL, timeout=30) as response:
        return response.status == 200 and 'type="password"' in response.read().decode("utf-8")


CHECKS = {
    "Database container is healthy":
        lambda: docker("inspect", "glpi-db", "--format", "{{.State.Health.Status}}") == "healthy",
    "GLPI container is running":
        lambda: docker("inspect", "glpi-app", "--format", "{{.State.Running}}") == "true",
    "GLPI login page loads":
        login_page_loads,
    "Web port is open to this PC only":
        lambda: docker("port", "glpi-app", "80/tcp") == "127.0.0.1:8080",
    "Database port is not published":
        lambda: docker("port", "glpi-db") == "",
}


def main() -> int:
    failed = 0
    for name, check in CHECKS.items():
        try:
            passed, detail = check(), ""
        except (OSError, subprocess.SubprocessError) as error:
            passed, detail = False, f" ({error})"
        print(f"{'PASS' if passed else 'FAIL'}  {name}{detail}")
        failed += not passed
    print(f"{failed} check(s) failed" if failed else "All checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
