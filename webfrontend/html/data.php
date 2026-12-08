<?php
// Datenquelle für die öffentliche Ansicht – liefert nur Messwerte, keine Konfiguration/Zugangsdaten
require_once __DIR__ . "/public_common.php";
header("Cache-Control: no-store");
header("Content-Type: application/json; charset=utf-8");
if (!shm_public_enabled()) { http_response_code(403); echo '{"error":"disabled"}'; exit; }
$rt = getenv("SHM_RUNTIME") ?: "/dev/shm/smashm2";
if (($_GET["what"] ?? "") === "history") {
    echo is_readable("$rt/history.json") ? file_get_contents("$rt/history.json") : "[]";
    exit;
}
$st = is_readable("$rt/state.json") ? (json_decode(file_get_contents("$rt/state.json"), true) ?: []) : [];
$devs = [];
foreach ($st["devices"] ?? [] as $d) {
    if (!empty($d["selected"])) $devs[] = ["name" => $d["name"], "selected" => true, "serial" => "", "ip" => "", "firmware" => ""];
}
echo json_encode([
    "ts" => $st["ts"] ?? 0,
    "age" => !empty($st["ts"]) ? round(microtime(true) - $st["ts"], 1) : null,
    "flow" => $st["flow"] ?? ["valid" => false],
    "meter" => isset($st["meter"]) ? ["total" => $st["meter"]["total"] ?? [], "L1" => $st["meter"]["L1"] ?? [],
                                      "L2" => $st["meter"]["L2"] ?? [], "L3" => $st["meter"]["L3"] ?? []] : null,
    "visu" => $st["visu"] ?? [],
    "config" => ["pv" => $st["config"]["pv"] ?? "none", "battery" => $st["config"]["battery"] ?? "none"],
    "devices" => $devs,
    "mqtt" => ["connected" => $st["mqtt"]["connected"] ?? false],
    "warnings" => [],
]);
