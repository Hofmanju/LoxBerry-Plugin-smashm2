<?php
// Öffentliche Nur-Lese-Ansicht (nur wenn in den Einstellungen freigegeben)
require_once __DIR__ . "/public_common.php";
if (!shm_public_enabled()) {
    http_response_code(403);
    echo "<!DOCTYPE html><meta charset='utf-8'><p style='font-family:sans-serif'>Die öffentliche Ansicht ist deaktiviert (Plugin-Einstellungen → Visualisierung).</p>";
    exit;
}
?><!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Energiefluss</title>
<link rel="stylesheet" href="assets/smashm2.css?v=1.0.10">
<style>html,body{margin:0;background:#0b1220}</style>
</head><body>
<div id="shm-app"></div>
<script src="assets/smashm2.js?v=1.0.10"></script>
<script>SMASHM2.init({mode:"flow", kiosk:true, state:"data.php?what=state", history:"data.php?what=history"});</script>
</body></html>
