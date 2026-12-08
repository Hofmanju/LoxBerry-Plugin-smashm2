<?php
// Gemeinsame Funktionen der smashm2-Weboberfläche
if (stream_resolve_include_path("loxberry_system.php")) {
    require_once "loxberry_system.php";
}
// Pfade aus loxberry_system.php; Platzhalter REPLACELB... setzt der LoxBerry-Installer ein
$SHM_CFGDIR = isset($lbpconfigdir) ? $lbpconfigdir : (getenv("SHM_CFGDIR") ?: "REPLACELBPCONFIGDIR");
$SHM_BINDIR = isset($lbpbindir) ? $lbpbindir : (getenv("SHM_BINDIR") ?: "REPLACELBPBINDIR");
$SHM_LOGDIR = isset($lbplogdir) ? $lbplogdir : (getenv("SHM_LOGDIR") ?: "REPLACELBPLOGDIR");
$SHM_RUNTIME = getenv("SHM_RUNTIME") ?: "/dev/shm/smashm2";
$SHM_CFGFILE = "$SHM_CFGDIR/smashm2.json";

function shm_defaults() {
    return [
        "enabled" => true, "detection" => "auto", "serial" => "", "ip" => "",
        "multicast_group" => "239.12.255.254", "port" => 9522, "interface" => "auto",
        "mqtt" => ["topic" => "smashm2", "use_loxberry" => true, "host" => "localhost", "port" => 1883,
                   "user" => "", "pass" => "", "retain" => true, "forward" => "all"],
        "publish" => ["throttle" => 5, "only_changed" => true, "phases" => true, "extended" => false, "json" => false],
        "pv" => ["source" => "none", "meter_serial" => "", "meter_direction" => "export", "topic" => "", "factor" => 1.0],
        "battery" => ["source" => "none", "power_topic" => "", "power_positive" => "discharge", "soc_topic" => ""],
        "external" => ["timeout_h" => 48],
        "visu" => ["public" => false, "max_power" => 10000],
    ];
}

// Zeilen für mqtt_subscriptions.cfg (MQTT Gateway → Miniserver); gleiche Logik wie im Dienst
function shm_subscription_lines($shm_cfg) {
    $t = trim((string)($shm_cfg["mqtt"]["topic"] ?? "smashm2"), "/");
    if ($t === "") $t = "smashm2";
    $mode = $shm_cfg["mqtt"]["forward"] ?? "all";
    if ($mode === "none") return [];
    if ($mode === "core") {
        return array_map(function ($x) use ($t) { return "$t/$x"; },
            ["grid/power", "grid/power_import", "grid/power_export", "grid/energy_import", "grid/energy_export",
             "today/#", "pv/#", "battery/#", "house/#", "kpi/#", "status"]);
    }
    return ["$t/#"];
}

function shm_merge($a, $shm_b) {
    foreach ((array)$shm_b as $k => $v) {
        if (is_array($v) && isset($a[$k]) && is_array($a[$k])) $a[$k] = shm_merge($a[$k], $v);
        else $a[$k] = $v;
    }
    return $a;
}

function shm_load_config() {
    global $SHM_CFGFILE;
    $shm_cfg = [];
    if (is_readable($SHM_CFGFILE)) {
        $shm_cfg = json_decode(file_get_contents($SHM_CFGFILE), true) ?: [];
    }
    // Übernahme des Sendeintervalls aus Version <= 1.0.1
    if (isset($shm_cfg["publish"]["interval"]) && !isset($shm_cfg["publish"]["throttle"])) {
        $shm_cfg["publish"]["throttle"] = max(2, min(10, (int)$shm_cfg["publish"]["interval"]));
    }
    return shm_merge(shm_defaults(), $shm_cfg);
}

function shm_save_config($shm_cfg) {
    global $SHM_CFGFILE, $SHM_CFGDIR;
    if (!is_dir($SHM_CFGDIR)) @mkdir($SHM_CFGDIR, 0775, true);
    $tmp = $SHM_CFGFILE . ".tmp";
    $ok = file_put_contents($tmp, json_encode($shm_cfg, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE)) !== false;
    return $ok && rename($tmp, $SHM_CFGFILE);
}

function shm_token() {
    global $SHM_CFGDIR;
    $shm_f = "$SHM_CFGDIR/.csrf";
    $t = is_readable($shm_f) ? trim(file_get_contents($shm_f)) : "";
    if (strlen($t) < 32) {
        $t = bin2hex(random_bytes(24));
        @file_put_contents($shm_f, $t);
        @chmod($shm_f, 0600);
    }
    return $t;
}

function shm_check_token($t) {
    return is_string($t) && hash_equals(shm_token(), $t);
}

function shm_valid_topic($t, $allowWildcard = false) {
    if ($t === "" || strlen($t) > 200) return false;
    if (!$allowWildcard && preg_match('/[#+]/', $t)) return false;
    return (bool)preg_match('/^[A-Za-z0-9_\-\/.:]+$/', $t);
}

function shm_valid_ip($ip) {
    return filter_var($ip, FILTER_VALIDATE_IP, FILTER_FLAG_IPV4) !== false;
}

function shm_restart() {
    global $SHM_BINDIR;
    exec(escapeshellarg("$SHM_BINDIR/smashm2_ctl.sh") . " restart > /dev/null 2>&1 &");
}

function h($s) {
    return htmlspecialchars((string)$s, ENT_QUOTES, "UTF-8");
}

// Aktuelle Logdatei des Daemons (von loxberry_log.sh angelegt, Name mit Zeitstempel)
function shm_current_logfile() {
    global $SHM_RUNTIME, $SHM_LOGDIR;
    $shm_f = @trim(@file_get_contents("$SHM_RUNTIME/logfile"));
    if ($shm_f && is_readable($shm_f)) return $shm_f;
    $files = glob("$SHM_LOGDIR/*.log") ?: [];
    usort($files, function ($a, $shm_b) { return filemtime($shm_b) - filemtime($a); });
    return $files[0] ?? null;
}
