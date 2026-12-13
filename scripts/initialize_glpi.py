"""Set up GLPI as a Level 1 service desk through its REST API.

Creates the ticket categories, SLAs, users and knowledge base categories, and turns
off GLPI's sample accounts. Safe to run again: anything that exists is left alone.

GLPI's API is off by default. This script turns it on for this PC only, and turns
it off again when it finishes, even after an error.

It asks for the password of the "glpi" admin account (or reads GLPI_PASSWORD).
It sets no passwords for the new users. Set those in the GLPI web page.

Usage: uv run scripts/initialize_glpi.py
"""
import base64
import getpass
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from contextlib import contextmanager

API_URL = "http://localhost:8080/apirest.php"
API_CLIENT = "lab setup script (temporary)"

CATEGORIES = ["Network", "Account/Access", "Hardware/Peripherals", "Performance", "Software Request"]
KB_CATEGORIES = ["Windows", "Network"]
SERVICE_LEVEL = "Level 1 Support"
# name, GLPI type number (0 = time to resolve, 1 = time to own), hours
SLAS = [("L1 Time to Own", 1, 1), ("L1 Time to Resolve", 0, 4)]
# login, first name, last name, profile
PEOPLE = [
    ("maria.lopez", "Maria", "Lopez", "Self-Service"),
    ("jeremiah.tech", "Jeremiah", "Tech", "Technician"),
]
SAMPLE_ACCOUNTS = ["tech", "normal", "post-only"]  # their default passwords are public


def docker(*args: str, stdin: str | None = None) -> str:
    result = subprocess.run(["docker", *args], input=stdin, capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise RuntimeError(f"docker {args[0]} failed: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout.strip()


def set_config(name: str, value: int) -> None:
    docker("exec", "glpi-app", "php", "bin/console", "config:set", "--no-interaction", name, str(value))


def run_sql(sql: str) -> None:
    # The password stays inside the container, and the SQL goes in through stdin
    docker("exec", "-i", "glpi-db", "sh", "-c",
           'MYSQL_PWD="$MARIADB_ROOT_PASSWORD" mariadb -uroot glpidb', stdin=sql)


@contextmanager
def temporary_api_access():
    """Turn the API on for this PC, then always turn it off again."""
    # Requests from this PC reach the container from the Docker network's gateway
    gateway = docker("inspect", "glpi-app", "--format",
                     "{{range .NetworkSettings.Networks}}{{.Gateway}}{{end}}")
    remove_client = f"DELETE FROM glpi_apiclients WHERE name = '{API_CLIENT}';"
    try:
        run_sql(remove_client +
                "INSERT INTO glpi_apiclients (name, is_active, ipv4_range_start, ipv4_range_end) "
                f"VALUES ('{API_CLIENT}', 1, INET_ATON('{gateway}'), INET_ATON('{gateway}'));")
        set_config("enable_api_login_credentials", 1)
        set_config("enable_api", 1)
        yield
    finally:
        set_config("enable_api", 0)
        set_config("enable_api_login_credentials", 0)
        run_sql(remove_client)


class Glpi:
    """A small GLPI REST API client."""

    def __init__(self, user: str, password: str):
        login = base64.b64encode(f"{user}:{password}".encode()).decode()
        self.headers = {"Content-Type": "application/json"}
        reply = self.call("GET", "initSession", headers={"Authorization": f"Basic {login}"})
        self.headers["Session-Token"] = reply["session_token"]

    def call(self, method: str, path: str, data: dict | None = None, headers: dict | None = None):
        request = urllib.request.Request(
            f"{API_URL}/{path}",
            method=method,
            headers=self.headers | (headers or {}),
            data=json.dumps({"input": data}).encode() if data is not None else None,
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                body = response.read()
        except urllib.error.HTTPError as error:
            raise RuntimeError(f"GLPI said no to {method} {path}: {error.read().decode()}") from None
        return json.loads(body) if body else None

    def find(self, item_type: str, name: str) -> dict | None:
        """Return the item with exactly this name, or None."""
        items = self.call("GET", f"{item_type}?range=0-999")
        return next((item for item in items if item["name"] == name), None)

    def ensure(self, item_type: str, name: str, **fields) -> int:
        """Create the item unless it already exists. Returns its ID."""
        existing = self.find(item_type, name)
        if existing:
            print(f'exists   {item_type} "{name}"')
            return existing["id"]
        new_id = self.call("POST", item_type, {"name": name, **fields})["id"]
        print(f'created  {item_type} "{name}"')
        return new_id


def configure(glpi: Glpi) -> None:
    everywhere = {"entities_id": 0, "is_recursive": 1}

    for name in CATEGORIES:
        glpi.ensure("ITILCategory", name, is_incident=1, is_request=1, is_helpdeskvisible=1, **everywhere)

    # calendars_id 0 means no calendar, so the SLA clock runs 24/7
    level_id = glpi.ensure("SLM", SERVICE_LEVEL, calendars_id=0, **everywhere)
    for name, sla_type, hours in SLAS:
        glpi.ensure("SLA", name, slms_id=level_id, type=sla_type, number_time=hours,
                    definition_time="hour", calendars_id=0, **everywhere)

    for login, first, last, profile_name in PEOPLE:
        profile_id = glpi.find("Profile", profile_name)["id"]
        user_id = glpi.ensure("User", login, firstname=first, realname=last, authtype=1, is_active=1)
        # New users can get the default profile, so give them exactly the one they need
        links = glpi.call("GET", f"User/{user_id}/Profile_User")
        if not any(link["profiles_id"] == profile_id for link in links):
            glpi.call("POST", "Profile_User", {"users_id": user_id, "profiles_id": profile_id, **everywhere})
        for link in links:
            if link["profiles_id"] != profile_id:
                glpi.call("DELETE", f"Profile_User/{link['id']}?force_purge=true")

    for login in SAMPLE_ACCOUNTS:
        user = glpi.find("User", login)
        if user and user["is_active"]:
            glpi.call("PUT", f"User/{user['id']}", {"is_active": 0})
            print(f'disabled User "{login}"')

    for name in KB_CATEGORIES:
        glpi.ensure("KnowbaseItemCategory", name, **everywhere)


def verify(glpi: Glpi) -> int:
    """Read the settings back from GLPI. Returns the number of problems."""
    failed = 0

    def check(passed: bool, text: str) -> None:
        nonlocal failed
        failed += not passed
        print(f"{'PASS' if passed else 'FAIL'}     {text}")

    for name, sla_type, hours in SLAS:
        sla = glpi.find("SLA", name) or {}
        actual = [sla.get(key) for key in ("type", "number_time", "definition_time", "calendars_id")]
        check(actual == [sla_type, hours, "hour", 0], f"{name} is {hours} hour(s), 24/7")
    for login, _, _, profile_name in PEOPLE:
        user, profile = glpi.find("User", login), glpi.find("Profile", profile_name)
        links = glpi.call("GET", f"User/{user['id']}/Profile_User") if user else []
        check([link["profiles_id"] for link in links] == [profile["id"]],
              f"{login} has only the {profile_name} profile")
    for login in SAMPLE_ACCOUNTS:
        user = glpi.find("User", login)
        check(not user or not user["is_active"], f"sample account {login} is off")
    return failed


def main() -> int:
    password = os.environ.get("GLPI_PASSWORD") or getpass.getpass('Password for the "glpi" account: ')
    try:
        with temporary_api_access():
            glpi = Glpi("glpi", password)
            configure(glpi)
            failed = verify(glpi)
            glpi.call("GET", "killSession")
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"{failed} problem(s)" if failed else "Configuration OK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
