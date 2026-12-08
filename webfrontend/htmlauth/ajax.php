<?php
require_once __DIR__ . "/common.php";
header("Cache-Control: no-store");

$shm_action = $_REQUEST["action"] ?? "state";

function out_json($data, $code = 200) {
    http_response_code($code);
    header("Content-Type: application/json; charset=utf-8");
    echo is_string($data) ? $data : json_encode($data);
    exit;
}

switch ($shm_action) {
    case "state":
        $shm_f = "$SHM_RUNTIME/state.json";
        $shm_st = is_readable($shm_f) ? (json_decode(file_get_contents($shm_f), true) ?: []) : [];
        if (!$shm_st) $shm_st = ["ts" => 0, "devices" => [], "flow" => ["valid" => false]];
        // Alter auf dem LoxBerry berechnen – unabhängig von der Uhr des Browsers
        $shm_st["age"] = !empty($shm_st["ts"]) ? round(microtime(true) - $shm_st["ts"], 1) : null;
        out_json($shm_st);
    case "history":
        $shm_f = "$SHM_RUNTIME/history.json";
        out_json(is_readable($shm_f) ? file_get_contents($shm_f) : "[]");
    case "log":
        $shm_f = shm_current_logfile();
        $shm_lines = $shm_f ? file($shm_f, FILE_IGNORE_NEW_LINES) : ["(noch kein Log vorhanden)"];
        header("Content-Type: text/plain; charset=utf-8");
        echo implode("\n", array_slice($shm_lines, -300));
        exit;
}

// Ab hier nur schreibende Aktionen: POST + Token
if ($_SERVER["REQUEST_METHOD"] !== "POST" || !shm_check_token($_POST["token"] ?? "")) {
    out_json(["ok" => false, "error" => "Ungültige Anfrage"], 403);
}
$shm_cfg = shm_load_config();
$shm_serial = preg_replace('/\D/', '', $_POST["serial"] ?? "");
switch ($shm_action) {
    case "restart":
        shm_restart();
        out_json(["ok" => true]);
    case "pin":
        if ($shm_serial === "") out_json(["ok" => false, "error" => "Seriennummer fehlt"], 400);
        $shm_cfg["detection"] = "serial";
        $shm_cfg["serial"] = $shm_serial;
        if ($shm_cfg["pv"]["meter_serial"] === $shm_serial) { $shm_cfg["pv"]["meter_serial"] = ""; if ($shm_cfg["pv"]["source"] === "meter") $shm_cfg["pv"]["source"] = "none"; }
        out_json(["ok" => shm_save_config($shm_cfg)]);
    case "pvmeter":
        if ($shm_serial === "") out_json(["ok" => false, "error" => "Seriennummer fehlt"], 400);
        if ($shm_cfg["detection"] === "serial" && $shm_cfg["serial"] === $shm_serial)
            out_json(["ok" => false, "error" => "Ist der Netzzähler"], 400);
        $shm_cfg["pv"]["source"] = "meter";
        $shm_cfg["pv"]["meter_serial"] = $shm_serial;
        out_json(["ok" => shm_save_config($shm_cfg)]);
}
out_json(["ok" => false, "error" => "Unbekannte Aktion"], 400);
