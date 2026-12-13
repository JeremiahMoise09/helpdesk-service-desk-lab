<?php
/**
 * Sets up GLPI as a Level 1 service desk: categories, SLAs, users, KB categories.
 *
 * Run it through scripts/Initialize-Glpi.ps1. It executes inside the GLPI
 * container and uses GLPI's own classes, so GLPI applies its usual validation.
 * Safe to run again: anything that already exists is left alone.
 * No passwords are set here. Set them in the web page afterwards.
 */

if (PHP_SAPI !== 'cli') {
    exit("Command line only\n");
}

chdir('/var/www/glpi');
include '/var/www/glpi/inc/includes.php';

$failed = 0;

/** Adds an item unless one matching $match exists. Returns its id (0 = failed). */
function ensure(CommonDBTM $item, array $match, array $extra = []): int
{
    global $failed;
    $label = $item::getType() . ' "' . reset($match) . '"';
    if ($item->getFromDBByCrit($match)) {
        echo "exists   $label\n";
        return (int) $item->getID();
    }
    $id = (int) $item->add($match + $extra);
    if ($id > 0) {
        echo "created  $label\n";
    } else {
        echo "FAILED   $label\n";
        $failed++;
    }
    return $id;
}

// 1. Ticket categories
$categories = ['Network', 'Account/Access', 'Hardware/Peripherals', 'Performance', 'Software Request'];
foreach ($categories as $name) {
    ensure(new ITILCategory(), ['name' => $name], [
        'entities_id'         => 0,
        'is_recursive'        => 1,
        'is_incident'         => 1,
        'is_request'          => 1,
        'is_helpdeskvisible'  => 1,
    ]);
}

// 2. Service level: own within 1 hour, resolve within 4 hours, clock runs 24/7
$slmId = ensure(new SLM(), ['name' => 'Level 1 Support'], [
    'entities_id'  => 0,
    'is_recursive' => 1,
    'calendars_id' => 0, // 0 = no calendar, so 24/7
]);
$slas = [
    ['L1 Time to Own', SLM::TTO, 1],
    ['L1 Time to Resolve', SLM::TTR, 4],
];
foreach ($slas as [$name, $type, $hours]) {
    ensure(new SLA(), ['name' => $name], [
        'slms_id'         => $slmId,
        'type'            => $type,
        'number_time'     => $hours,
        'definition_time' => 'hour',
        'entities_id'     => 0,
        'is_recursive'    => 1,
        'calendars_id'    => 0,
    ]);
}

// 3. People: one end user and one technician. No password yet, so no login yet.
$people = [
    ['maria.lopez', 'Maria', 'Lopez', 'Self-Service'],
    ['jeremiah.tech', 'Jeremiah', 'Tech', 'Technician'],
];
foreach ($people as [$login, $first, $last, $profileName]) {
    $profile = new Profile();
    if (!$profile->getFromDBByCrit(['name' => $profileName])) {
        echo "FAILED   profile \"$profileName\" not found\n";
        $failed++;
        continue;
    }
    $userId = ensure(new User(), ['name' => $login], [
        'firstname'     => $first,
        'realname'      => $last,
        'authtype'      => Auth::DB_GLPI,
        'is_active'     => 1,
    ]);
    if ($userId <= 0) {
        continue;
    }

    // GLPI gives every new user the default profile (Self-Service), and ignores a
    // stronger one when no admin is logged in. So set the profile directly.
    $wanted = ['users_id' => $userId, 'profiles_id' => $profile->getID(), 'entities_id' => 0];
    $link   = new Profile_User();
    if (!$link->getFromDBByCrit($wanted)) {
        $link->add($wanted + ['is_recursive' => 1]);
    }
    foreach ($link->find(['users_id' => $userId]) as $row) {
        if ((int) $row['profiles_id'] !== (int) $profile->getID()) {
            $link->delete(['id' => $row['id']], true);
        }
    }

    // Read it back instead of trusting the calls above
    $rows = array_values((new Profile_User())->find(['users_id' => $userId]));
    $ok   = count($rows) === 1 && (int) $rows[0]['profiles_id'] === (int) $profile->getID();
    echo ($ok ? 'PASS' : 'FAIL') . "     $login has only the $profileName profile\n";
    $failed += $ok ? 0 : 1;
}

// 4. Turn off the sample accounts, because their default passwords are public
foreach (['tech', 'normal', 'post-only'] as $login) {
    $user = new User();
    if ($user->getFromDBByCrit(['name' => $login]) && $user->fields['is_active']) {
        if ($user->update(['id' => $user->getID(), 'is_active' => 0])) {
            echo "disabled User \"$login\"\n";
        } else {
            echo "FAILED   disable \"$login\"\n";
            $failed++;
        }
    } else {
        echo "already off or missing: User \"$login\"\n";
    }
}

// 5. Knowledge base categories
foreach (['Windows', 'Network'] as $name) {
    ensure(new KnowbaseItemCategory(), ['name' => $name], [
        'entities_id'  => 0,
        'is_recursive' => 1,
    ]);
}

// 6. Check the SLA maths: the due time should be 1 and 4 hours after the start
$start = '2026-01-05 22:30:00'; // late evening, to prove the clock runs 24/7
foreach ([['L1 Time to Own', 1], ['L1 Time to Resolve', 4]] as [$name, $hours]) {
    $sla = new SLA();
    $due = $sla->getFromDBByCrit(['name' => $name]) ? $sla->computeDate($start) : null;
    $ok  = $due !== null && strtotime($due) - strtotime($start) === $hours * 3600;
    echo ($ok ? 'PASS' : 'FAIL') . "     $name: $start -> " . ($due ?? 'none') . "\n";
    $failed += $ok ? 0 : 1;
}

echo $failed ? "$failed problem(s)\n" : "Configuration OK\n";
exit($failed ? 1 : 0);
