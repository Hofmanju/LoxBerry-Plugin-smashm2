<?php
require_once __DIR__ . "/common.php";
$shm_assets = (bool)stream_resolve_include_path("loxberry_system.php") ? "/plugins/smashm2/assets" : (getenv("SHM_ASSETS") ?: "../html/assets");
?><!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Energiefluss · Sunny Home Manager</title>
<link rel="stylesheet" href="<?= h($shm_assets) ?>/smashm2.css?v=1.0.10">
<style>html,body{margin:0;background:#0b1220}</style>
</head><body>
<div id="shm-app"></div>
<script src="<?= h($shm_assets) ?>/smashm2.js?v=1.0.10"></script>
<script>SMASHM2.init({mode:"flow", kiosk:true, state:"ajax.php?action=state", history:"ajax.php?action=history"});</script>
</body></html>
