"""Set up the PC monitor: GLPI first, then the lab VM.

GLPI part (runs GLPI's own code inside the glpi-app container, as the glpi admin):
- Turns the REST API on, for tokens only (no passwords), and only for one API client:
  "PC monitor (lab VM)", limited to this PC's Docker gateway and locked with an app token.
  GLPI's built-in "full access from localhost" client is turned off.
- Creates the "pc-monitor" account with the Self-Service profile, the lowest one that can
  open tickets, and gives it a new API token. It has no password, so it can't sign in to the web page.
- Adds two ticket rules: every new ticket gets the 1-hour and 4-hour SLAs, and tickets
  from the monitor are assigned to jeremiah.tech.
- Saves the tokens in secrets/monitor.env, which git ignores. Running this again makes new tokens.

VM part (--vm, needs labadmin signed in to the VM's own window):
- Copies the monitor to C:\\ProgramData\\PcMonitor, where only SYSTEM and Administrators can read it,
  and runs it as SYSTEM at every startup with a scheduled task. Then checks it can reach GLPI.

Usage:
    uv run scripts/set_up_monitor.py          # GLPI part
    uv run scripts/set_up_monitor.py --vm     # both parts
"""
import argparse
import json
import secrets
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

import pc_monitor
from finish_windows import GUEST_FOLDER, Guest, grade
from install_windows import load_passwords

REPO = Path(__file__).resolve().parent.parent
SETTINGS = REPO / "secrets" / "monitor.env"
API_CLIENT = "PC monitor (lab VM)"
MONITOR_LOGIN = "pc-monitor"
HOST_API = "http://localhost:8080/apirest.php"
VM_API = "http://10.0.2.2:8080/apirest.php"  # VirtualBox NAT sends 10.0.2.2 to this PC
VM_FOLDER = r"C:\ProgramData\PcMonitor"
PYTHON = r"C:\Program Files\Python315\python.exe"
TASK = "PC Monitor"

PHP = r"""<?php
chdir('/var/www/glpi'); define('GLPI_ROOT', '/var/www/glpi');
include GLPI_ROOT . '/inc/includes.php';
$input = json_decode(stream_get_contents(STDIN), true);
$auth = new Auth(); $auth->user = new User();
if (!$auth->user->getFromDBbyName('glpi')) { fwrite(STDERR, "no glpi account\n"); exit(1); }
$auth->auth_succeded = true; $auth->user_present = 1; @Session::init($auth);
$out = [];

// 1. API: tokens only, one client
Config::setConfigurationValues('core', ['enable_api' => 1, 'enable_api_login_external_token' => 1,
                                        'enable_api_login_credentials' => 0]);
$client = new APIClient();
foreach ($client->find(['name' => 'full access from localhost']) as $row) $client->update(['id' => $row['id'], 'is_active' => 0]);
$fields = ['name' => $input['client'], 'is_active' => 1, 'ipv4_range_start' => $input['gateway'],
           'ipv4_range_end' => $input['gateway'], 'ipv6' => '', 'app_token' => $input['app_token'], 'dolog_method' => 0];
$found = $client->find(['name' => $input['client']]);
$found ? $client->update(['id' => array_key_first($found)] + $fields) : $client->add($fields);

// 2. The monitor's account: Self-Service only, API token, no password
$user = new User();
if (!$user->getFromDBbyName($input['login'])) {
    $user->add(['name' => $input['login'], 'firstname' => 'PC', 'realname' => 'Monitor', 'authtype' => 1, 'is_active' => 1]);
}
$profile = new Profile(); $profile->getFromDBByCrit(['name' => 'Self-Service']);
$link = new Profile_User();
if (!$link->find(['users_id' => $user->getID(), 'profiles_id' => $profile->getID()])) {
    $link->add(['users_id' => $user->getID(), 'profiles_id' => $profile->getID(), 'entities_id' => 0, 'is_recursive' => 1]);
}
foreach ($link->find(['users_id' => $user->getID(), ['NOT' => ['profiles_id' => $profile->getID()]]]) as $row) {
    $link->delete(['id' => $row['id']], true);
}
$user->update(['id' => $user->getID(), '_reset_api_token' => true, 'profiles_id' => $profile->getID()]);
$user->getFromDB($user->getID());
$out['user_token'] = (new GLPIKey())->decrypt($user->fields['api_token']);
$out['monitor_id'] = $user->getID();

// 3. Ticket rules
function ensure_rule($name, $criteria, $actions) {
    $rule = new RuleTicket();
    foreach ($rule->find(['name' => $name, 'sub_type' => 'RuleTicket']) as $row) $rule->delete(['id' => $row['id']], true);
    $id = $rule->add(['name' => $name, 'sub_type' => 'RuleTicket', 'match' => 'AND', 'is_active' => 1,
                      'condition' => RuleTicket::ONADD, 'entities_id' => 0, 'is_recursive' => 1]);
    foreach ($criteria as [$field, $condition, $pattern]) {
        (new RuleCriteria())->add(['rules_id' => $id, 'criteria' => $field, 'condition' => $condition, 'pattern' => $pattern]);
    }
    foreach ($actions as [$field, $value]) {
        (new RuleAction())->add(['rules_id' => $id, 'action_type' => 'assign', 'field' => $field, 'value' => $value]);
    }
    return $id;
}
$sla = fn($name) => (new SLA())->find(['name' => $name]);
$tto = array_key_first($sla('L1 Time to Own')); $ttr = array_key_first($sla('L1 Time to Resolve'));
$tech = new User(); $tech->getFromDBbyName('jeremiah.tech');
$out['rules'] = [
    ensure_rule('Lab: every new ticket gets the L1 SLAs', [['name', Rule::REGEX_MATCH, '/.*/']],
                [['slas_id_tto', $tto], ['slas_id_ttr', $ttr]]),
    ensure_rule('Lab: PC monitor tickets go to jeremiah.tech', [['_users_id_requester', Rule::PATTERN_IS, $user->getID()]],
                [['_users_id_assign', $tech->getID()]]),
];

// 4. IDs the monitor relies on
foreach ((new ITILCategory())->find() as $row) $out['categories'][$row['name']] = $row['id'];
foreach ((new KnowbaseItem())->find() as $row) $out['kb'][substr($row['name'], 0, 6)] = $row['id'];
echo json_encode($out);
"""


def docker(*args: str, stdin: str | None = None) -> str:
    result = subprocess.run(["docker", *args], input=stdin, capture_output=True, text=True, encoding="utf-8", timeout=120)
    errors = [line for line in result.stderr.splitlines() if line.strip() and "Warning" not in line]
    if result.returncode or errors:
        raise RuntimeError(f"docker {args[0]} failed: {' '.join(errors) or result.stdout.strip()}")
    return result.stdout.strip()


def set_up_glpi() -> dict[str, str]:
    gateway = docker("inspect", "glpi-app", "--format", "{{range .NetworkSettings.Networks}}{{.Gateway}}{{end}}")
    app_token = secrets.token_hex(20)
    # Copy the PHP in as a file, so its input (with the new token) can go in through stdin
    docker("exec", "-i", "glpi-app", "sh", "-c", "cat > /tmp/set_up_monitor.php", stdin=PHP)
    try:
        reply = json.loads(docker("exec", "-i", "glpi-app", "php", "/tmp/set_up_monitor.php", stdin=json.dumps(
            {"client": API_CLIENT, "gateway": gateway, "app_token": app_token, "login": MONITOR_LOGIN})))
    finally:
        docker("exec", "glpi-app", "rm", "-f", "/tmp/set_up_monitor.php")
    print(f"API on for tokens only, limited to {gateway} with an app token")
    print(f"Account {MONITOR_LOGIN} (ID {reply['monitor_id']}) has the Self-Service profile and a new API token")
    print(f"Ticket rules: {reply['rules']}")

    problems = [f"category {name}: monitor uses {wanted}, GLPI has {reply['categories'].get(name)}"
                for name, wanted in pc_monitor.CATEGORY.items() if reply["categories"].get(name) != wanted]
    problems += [f"{name}: monitor uses {wanted}, GLPI has {reply['kb'].get(name)}"
                 for name, wanted in pc_monitor.KB.items() if reply["kb"].get(name) != wanted]
    if problems:
        raise RuntimeError("pc_monitor.py has the wrong GLPI IDs:\n" + "\n".join(problems))
    print("Category and KB IDs in pc_monitor.py match GLPI")

    settings = {"GLPI_API_URL": VM_API, "GLPI_WEB_URL": "http://localhost:8080",
                "GLPI_APP_TOKEN": app_token, "GLPI_USER_TOKEN": reply["user_token"]}
    SETTINGS.parent.mkdir(exist_ok=True)
    SETTINGS.write_text("# Lab only. Made by set_up_monitor.py. Never commit this file.\n" +
                        "".join(f"{name}={value}\n" for name, value in settings.items()), encoding="utf-8")
    print(f"Tokens saved in {SETTINGS.relative_to(REPO)} (git ignores it)")
    return settings


def check_api(settings: dict[str, str]) -> None:
    """Sign in with the tokens from this PC and check the account's rights."""
    glpi = pc_monitor.Glpi(HOST_API, settings["GLPI_APP_TOKEN"], settings["GLPI_USER_TOKEN"])
    with glpi:
        session = glpi.call("GET", "getFullSession")["session"]
    profile = session["glpiactiveprofile"]["name"]
    print(f"{'PASS' if profile == 'Self-Service' else 'FAIL'}  The tokens work, and the account has the {profile} profile")
    if profile != "Self-Service":
        raise RuntimeError("The monitor account has the wrong profile")
    request = urllib.request.Request(f"{HOST_API}/initSession", headers={"Authorization": f"user_token {settings['GLPI_USER_TOKEN']}"})
    try:
        urllib.request.urlopen(request, timeout=30)
        raise RuntimeError("GLPI accepted the user token without the app token")
    except urllib.error.HTTPError:
        print("PASS  Without the app token, GLPI says no")


INSTALL = rf"""
New-Item -ItemType Directory -Force {VM_FOLDER} | Out-Null
Stop-ScheduledTask '{TASK}' -ErrorAction SilentlyContinue
foreach ($file in 'pc_monitor.py', 'collect_diagnostics.py', 'monitor.env') {{
    Move-Item {GUEST_FOLDER}\$file {VM_FOLDER}\$file -Force
}}
# Lock the folder to SYSTEM and Administrators, then make the files take the folder's permissions
# (moved files keep the permissions of labadmin's folder otherwise)
icacls {VM_FOLDER} /inheritance:r /grant:r 'SYSTEM:(OI)(CI)F' 'Administrators:(OI)(CI)F' | Out-Null
icacls {VM_FOLDER}\* /reset /T /Q | Out-Null
$action = New-ScheduledTaskAction -Execute '{PYTHON}' -Argument '{VM_FOLDER}\pc_monitor.py' -WorkingDirectory {VM_FOLDER}
$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
Register-ScheduledTask '{TASK}' -Action $action -Trigger $trigger -Settings $settings -User 'SYSTEM' -RunLevel Highest -Force | Out-Null
Start-ScheduledTask '{TASK}'
# Python took 3 minutes to start on a busy VM on 2026-12-17, so wait for the monitor's first GLPI line
$log = '{VM_FOLDER}\monitor.log'; $lines = @(Get-Content $log -ErrorAction SilentlyContinue).Count
for ($i = 0; $i -lt 48; $i++) {{
    Start-Sleep 5
    if (@(Get-Content $log -ErrorAction SilentlyContinue | Select-Object -Skip $lines | Select-String 'reachable').Count) {{ break }}
}}
"""

VM_CHECKS = [
    ("The monitor's files are in place", f"@(Get-ChildItem {VM_FOLDER} -Filter *.py).Count", "2"),
    ("Only SYSTEM and Administrators can open the folder and the tokens",
     f"((Get-Acl {VM_FOLDER}, {VM_FOLDER}\\monitor.env).Access.IdentityReference.Value | Sort-Object -Unique) -join ','",
     r"BUILTIN\Administrators,NT AUTHORITY\SYSTEM"),
    ("The scheduled task runs as SYSTEM", f"(Get-ScheduledTask '{TASK}').Principal.UserId", "SYSTEM"),
    ("The monitor is running", f"(Get-ScheduledTask '{TASK}').State", "Running"),
    ("It reached GLPI without errors",
     f"(Get-Content {VM_FOLDER}\\monitor.log | Select-String 'GLPI reachable|not reachable' | Select-Object -Last 1).Line -match 'GLPI reachable'",
     "True"),
    ("No check failed and nothing was reported on the healthy PC",
     # only the lines since the monitor last started; the log keeps older runs
     f"$log = Get-Content {VM_FOLDER}\\monitor.log; "
     f"$start = ($log | Select-String 'monitor started' | Select-Object -Last 1).LineNumber; "
     f"@($log | Select-Object -Skip ($start - 1) | Select-String 'check .* failed|confirmed').Count", "0"),
    ("The tokens are not left in labadmin's folder", f"Test-Path {GUEST_FOLDER}\\monitor.env", "False"),
]


def install_in_vm() -> bool:
    with tempfile.TemporaryDirectory() as folder:
        guest = Guest("WIN11-USER01", Path(folder), load_passwords()["labadmin"])
        guest.wait_until_ready()
        for name, source in [("pc_monitor.py", REPO / "scripts" / "pc_monitor.py"),
                             ("collect_diagnostics.py", REPO / "scripts" / "collect_diagnostics.py"),
                             ("monitor.env", SETTINGS)]:
            guest.copy_in(source, rf"{GUEST_FOLDER}\{name}")
        questions = "\n".join(f'"$({check})"' for _, check, _ in VM_CHECKS)
        try:
            return grade(guest.run_as_admin(f"{INSTALL}\n{questions}", timeout=400), VM_CHECKS)
        finally:
            guest.cmd(rf"del /q {GUEST_FOLDER}\monitor.env 2>nul")  # never leave the tokens behind


def main() -> int:
    parser = argparse.ArgumentParser(description="Set up the PC monitor in GLPI and the lab VM")
    parser.add_argument("--vm", action="store_true", help="also install it in the VM")
    args = parser.parse_args()
    try:
        settings = set_up_glpi()
        check_api(settings)
        if args.vm and not install_in_vm():
            return 1
    except (RuntimeError, OSError, KeyError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print("Done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
