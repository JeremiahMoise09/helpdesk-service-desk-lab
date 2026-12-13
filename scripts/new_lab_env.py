"""Create docker/.env with two random, lab-only database passwords.

The passwords are never printed, and git ignores the file. An existing .env is
never overwritten, because the database keeps the passwords it first started with.

Usage: uv run scripts/new_lab_env.py
"""
import secrets
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / "docker" / ".env"


def create_env(path: Path) -> bool:
    """Write the file. Returns False, changing nothing, if it already exists."""
    content = (
        f"DB_ROOT_PASSWORD={secrets.token_hex(24)}\n"
        f"DB_PASSWORD={secrets.token_hex(24)}\n"
    )
    try:
        # Mode "x" refuses to open a file that already exists
        with open(path, "x", encoding="utf-8", newline="\n") as file:
            file.write(content)
    except FileExistsError:
        return False
    return True


if __name__ == "__main__":
    if create_env(ENV_FILE):
        print(f"Created {ENV_FILE} (passwords not shown)")
    else:
        print(f"Already exists, left unchanged: {ENV_FILE}")
