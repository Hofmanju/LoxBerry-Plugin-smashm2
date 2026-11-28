<?php
function shm_public_enabled() {
    // REPLACELBPCONFIGDIR setzt der LoxBerry-Installer ein
    $dir = getenv("SHM_CFGDIR") ?: "REPLACELBPCONFIGDIR";
    $f = "$dir/smashm2.json";
    $cfg = is_readable($f) ? (json_decode(file_get_contents($f), true) ?: []) : [];
    return !empty($cfg["visu"]["public"]);
}
