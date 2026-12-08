<?php
require_once __DIR__ . "/common.php";
register_shutdown_function(function () {
    $e = error_get_last();
    if ($e && in_array($e["type"], [E_ERROR, E_PARSE, E_CORE_ERROR, E_COMPILE_ERROR], true)) {
        echo "<div style='background:#fde8e8;border:1px solid #f5a3a3;color:#8a1c1c;padding:10px 14px;border-radius:10px;margin:8px 0'>smashm2 – PHP-Fehler: "
            . htmlspecialchars($e["message"] . " (" . basename($e["file"]) . ":" . $e["line"] . ")") . "</div>";
    }
});
$HAVE_LBWEB = (bool)stream_resolve_include_path("loxberry_web.php");
if ($HAVE_LBWEB) require_once "loxberry_web.php";

$shm_page = $_GET["page"] ?? "flow";
if (!in_array($shm_page, ["flow", "values", "devices", "settings", "log"], true)) $shm_page = "flow";
$shm_token = shm_token();
$shm_cfg = shm_load_config();
$shm_messages = [];
$shm_errors = [];

// ------------------------------------------------------------------ Einstellungen speichern
if ($shm_page === "settings" && $_SERVER["REQUEST_METHOD"] === "POST") {
    if (!shm_check_token($_POST["token"] ?? "")) {
        $shm_errors[] = "Sicherheits-Token ungültig – bitte Seite neu laden.";
    } else {
        $shm_p = $_POST;
        $shm_b = function ($k) use ($shm_p) { return isset($shm_p[$k]) && $shm_p[$k] === "1"; };
        $shm_n = $shm_cfg;
        $shm_n["enabled"] = $shm_b("enabled");
        $shm_n["detection"] = in_array($shm_p["detection"] ?? "", ["auto", "serial", "ip"], true) ? $shm_p["detection"] : "auto";
        $shm_n["serial"] = preg_replace('/\D/', '', $shm_p["serial"] ?? "");
        $shm_n["ip"] = trim($shm_p["ip"] ?? "");
        if ($shm_n["detection"] === "serial" && $shm_n["serial"] === "") $shm_errors[] = "Für „Seriennummer“ muss eine Seriennummer angegeben werden.";
        if ($shm_n["detection"] === "ip" && !shm_valid_ip($shm_n["ip"])) $shm_errors[] = "Bitte eine gültige IPv4-Adresse des Home Managers eingeben.";
        if ($shm_n["ip"] !== "" && !shm_valid_ip($shm_n["ip"])) $shm_errors[] = "Die IP-Adresse ist ungültig.";
        $shm_iface = trim($shm_p["interface"] ?? "auto");
        if ($shm_iface !== "auto" && !shm_valid_ip($shm_iface)) $shm_errors[] = "Schnittstelle: „auto“ oder eine IPv4-Adresse des LoxBerry angeben.";
        $shm_n["interface"] = $shm_iface === "" ? "auto" : $shm_iface;
        $shm_grp = trim($shm_p["multicast_group"] ?? "239.12.255.254");
        if (!shm_valid_ip($shm_grp) || (int)explode(".", $shm_grp)[0] < 224 || (int)explode(".", $shm_grp)[0] > 239) $shm_errors[] = "Ungültige Multicast-Adresse.";
        $shm_n["multicast_group"] = $shm_grp;
        $shm_port = (int)($shm_p["port"] ?? 9522);
        if ($shm_port < 1 || $shm_port > 65535) $shm_errors[] = "Ungültiger UDP-Port.";
        $shm_n["port"] = $shm_port;

        $shm_topic = trim($shm_p["mqtt_topic"] ?? "smashm2", " /");
        if (!shm_valid_topic($shm_topic)) $shm_errors[] = "Ungültiges MQTT-Topic (erlaubt: A–Z, a–z, 0–9, _ - / . :).";
        $shm_n["mqtt"]["topic"] = $shm_topic;
        $shm_n["mqtt"]["use_loxberry"] = $shm_b("mqtt_use_loxberry");
        $shm_n["mqtt"]["host"] = trim($shm_p["mqtt_host"] ?? "localhost");
        if (!$shm_n["mqtt"]["use_loxberry"] && !preg_match('/^[A-Za-z0-9.\-]+$/', $shm_n["mqtt"]["host"])) $shm_errors[] = "Ungültiger MQTT-Host.";
        $shm_n["mqtt"]["port"] = max(1, min(65535, (int)($shm_p["mqtt_port"] ?? 1883)));
        $shm_n["mqtt"]["user"] = trim($shm_p["mqtt_user"] ?? "");
        if (($shm_p["mqtt_pass"] ?? "") !== "********") $shm_n["mqtt"]["pass"] = $shm_p["mqtt_pass"] ?? "";
        $shm_n["mqtt"]["retain"] = $shm_b("mqtt_retain");
        $shm_n["mqtt"]["forward"] = in_array($shm_p["mqtt_forward"] ?? "", ["all", "core", "none"], true) ? $shm_p["mqtt_forward"] : "all";

        $shm_thr = (int)($shm_p["pub_throttle"] ?? 5);
        if ($shm_thr < 2 || $shm_thr > 10) $shm_errors[] = "Drosselfaktor muss zwischen 2 und 10 liegen.";
        $shm_n["publish"]["throttle"] = max(2, min(10, $shm_thr));
        unset($shm_n["publish"]["interval"]);
        $shm_n["publish"]["only_changed"] = $shm_b("pub_only_changed");
        $shm_n["publish"]["phases"] = $shm_b("pub_phases");
        $shm_n["publish"]["extended"] = $shm_b("pub_extended");
        $shm_n["publish"]["json"] = $shm_b("pub_json");

        $shm_n["pv"]["source"] = in_array($shm_p["pv_source"] ?? "", ["none", "meter", "mqtt"], true) ? $shm_p["pv_source"] : "none";
        $shm_n["pv"]["meter_serial"] = preg_replace('/\D/', '', $shm_p["pv_meter_serial"] ?? "");
        $shm_n["pv"]["meter_direction"] = ($shm_p["pv_meter_direction"] ?? "") === "import" ? "import" : "export";
        $shm_n["pv"]["topic"] = trim($shm_p["pv_topic"] ?? "");
        $shm_n["pv"]["factor"] = (float)str_replace(",", ".", $shm_p["pv_factor"] ?? "1") ?: 1.0;
        if ($shm_n["pv"]["source"] === "meter" && $shm_n["pv"]["meter_serial"] === "") $shm_errors[] = "PV-Zähler: Seriennummer fehlt.";
        if ($shm_n["pv"]["source"] === "meter" && $shm_n["detection"] === "serial" && $shm_n["pv"]["meter_serial"] === $shm_n["serial"]) $shm_errors[] = "PV-Zähler und Home Manager dürfen nicht dasselbe Gerät sein.";
        if ($shm_n["pv"]["source"] === "mqtt" && !shm_valid_topic($shm_n["pv"]["topic"])) $shm_errors[] = "PV: gültiges MQTT-Topic angeben (ohne # und +).";

        $shm_n["battery"]["source"] = ($shm_p["bat_source"] ?? "") === "mqtt" ? "mqtt" : "none";
        $shm_n["battery"]["power_topic"] = trim($shm_p["bat_power_topic"] ?? "");
        $shm_n["battery"]["soc_topic"] = trim($shm_p["bat_soc_topic"] ?? "");
        $shm_n["battery"]["power_positive"] = ($shm_p["bat_power_positive"] ?? "") === "charge" ? "charge" : "discharge";
        if ($shm_n["battery"]["source"] === "mqtt") {
            if (!shm_valid_topic($shm_n["battery"]["power_topic"])) $shm_errors[] = "Batterie: gültiges Leistungs-Topic angeben.";
            if ($shm_n["battery"]["soc_topic"] !== "" && !shm_valid_topic($shm_n["battery"]["soc_topic"])) $shm_errors[] = "Batterie: ungültiges SoC-Topic.";
        }
        foreach ([$shm_n["pv"]["topic"], $shm_n["battery"]["power_topic"], $shm_n["battery"]["soc_topic"]] as $t) {
            if ($t !== "" && strpos($t . "/", $shm_topic . "/") === 0) $shm_errors[] = "Externe Topics dürfen nicht unter „$shm_topic/“ liegen.";
        }
        $shm_to = (int)($_POST["ext_timeout_h"] ?? 48);
        if ($shm_to < 1 || $shm_to > 168) $shm_errors[] = "Gültigkeit externer Werte: 1 bis 168 Stunden.";
        $shm_n["external"]["timeout_h"] = max(1, min(168, $shm_to));
        $shm_n["visu"]["max_power"] = max(1000, min(100000, (int)($shm_p["visu_max_power"] ?? 10000)));
        $shm_n["visu"]["public"] = $shm_b("visu_public");

        $shm_cfg = $shm_n;
        if (!$shm_errors) {
            if (shm_save_config($shm_n)) {
                $shm_messages[] = "Einstellungen gespeichert. Der Dienst übernimmt sie automatisch innerhalb weniger Sekunden.";
                // Subscriptions des MQTT Gateways (Weiterleitung an den Miniserver) nur bei Änderung schreiben
                $shm_subf = "$SHM_CFGDIR/mqtt_subscriptions.cfg";
                $shm_subs = implode("", array_map(function ($l) { return "$l\n"; }, shm_subscription_lines($shm_n)));
                if (!is_readable($shm_subf) || file_get_contents($shm_subf) !== $shm_subs) @file_put_contents($shm_subf, $shm_subs);
            } else {
                $shm_errors[] = "Konfiguration konnte nicht geschrieben werden ($SHM_CFGFILE).";
            }
        }
    }
}
if ($shm_page === "settings" && isset($_GET["restart"]) && shm_check_token($_GET["token"] ?? "")) {
    shm_restart();
    $shm_messages[] = "Dienst wird neu gestartet …";
}

// Adresse als markierbares Feld mit „Kopieren“-Knopf (funktioniert auch auf iPad/iPhone und ohne HTTPS)
function shm_copy_url($path, $label) {
    $id = "u" . substr(md5($path), 0, 8);
    return "<div style='margin:8px 0'><label class='l' for='$id' style='display:block;font-size:12px;color:#93a0b8;margin-bottom:4px'>" . h($label) . "</label>"
        . "<div style='display:flex;gap:8px'><input data-role='none' type='text' readonly id='$id' data-path='" . h($path) . "' value='" . h($path) . "'"
        . " onclick='this.select();this.setSelectionRange(0,9999)' style='flex:1;min-width:0;background:#0e1628;color:#e6ebf5;border:1px solid rgba(255,255,255,.14);border-radius:9px;padding:8px 10px;font-size:14px'>"
        . "<button type='button' data-role='none' onclick='shmCopy(\"$id\", this)' style='background:#8b93ff;color:#0b1220;border:0;border-radius:9px;padding:8px 14px;font-weight:700;cursor:pointer'>Kopieren</button>"
        . " <a data-role='none' data-ajax='false' href='" . h($path) . "' target='_blank' style='align-self:center;color:#b9c4ff;font-size:13px'>Öffnen</a></div></div>";
}

// ------------------------------------------------------------------ Kopf
$navbar = [];
$shm_tabs = ["flow" => "Energiefluss", "values" => "Messwerte & Topics", "devices" => "Geräte", "settings" => "Einstellungen", "log" => "Log"];
$i = 1;
foreach ($shm_tabs as $k => $label) {
    $navbar[$i] = ["Name" => $label, "URL" => "index.php?page=$k"];
    if ($k === $shm_page) $navbar[$i]["active"] = true;
    $i++;
}
$shm_template_title = "SMA Sunny Home Manager 2.0";
$shm_assets = "/plugins/smashm2/assets";
if ($HAVE_LBWEB) {
    LBWeb::lbheader($shm_template_title, "", "");
} else {
    echo "<!DOCTYPE html><html lang='de'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>" . h($shm_template_title) . "</title></head><body style='font-family:sans-serif;margin:16px;background:#eef1f5'>";
    echo "<div style='margin-bottom:12px'>";
    foreach ($navbar as $nb) echo "<a href='" . h($nb["URL"]) . "' style='margin-right:14px" . (!empty($nb["active"]) ? ";font-weight:bold" : "") . "'>" . h($nb["Name"]) . "</a>";
    echo "</div>";
    $shm_assets = getenv("SHM_ASSETS") ?: "../html/assets";
}
?>
<link rel="stylesheet" href="<?= h($shm_assets) ?>/smashm2.css?v=1.0.10">
<script src="<?= h($shm_assets) ?>/smashm2.js?v=1.0.10"></script>
<script>
document.addEventListener("DOMContentLoaded", function () {
  document.querySelectorAll("input[data-path]").forEach(function (i) {
    i.value = location.protocol + "//" + location.host + i.getAttribute("data-path");
  });
});
function shmCopy(id, btn) {
  var i = document.getElementById(id);
  function done() { btn.textContent = "Kopiert ✓"; setTimeout(function () { btn.textContent = "Kopieren"; }, 2000); }
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(i.value).then(done, fallback);
  } else fallback();
  function fallback() {
    i.focus(); i.select(); i.setSelectionRange(0, 9999);
    try { document.execCommand("copy"); done(); } catch (e) { btn.textContent = "Markiert – bitte kopieren"; }
  }
}
</script>
<?php foreach ($shm_errors as $e): ?><div style="background:#fde8e8;border:1px solid #f5a3a3;color:#8a1c1c;padding:10px 14px;border-radius:10px;margin:8px 0"><?= h($e) ?></div><?php endforeach; ?>
<?php foreach ($shm_messages as $m): ?><div style="background:#e6f7ee;border:1px solid #9fdcb9;color:#145c34;padding:10px 14px;border-radius:10px;margin:8px 0"><?= h($m) ?></div><?php endforeach; ?>

<?php if (in_array($shm_page, ["flow", "values", "devices"], true)): ?>
<div id="shm-app"></div>
<script>
SMASHM2.init({mode: <?= json_encode($shm_page) ?>, state: "ajax.php?action=state", history: "ajax.php?action=history",
              ajax: "ajax.php", token: <?= json_encode($shm_token) ?>});
</script>
<?php if ($shm_page === "flow"): ?>
<div class="shm-set" style="margin-top:12px"><?= shm_copy_url("/admin/plugins/smashm2/kiosk.php", "Vollbild-Ansicht mit Login") ?>
<?php if ($shm_cfg["visu"]["public"]): ?><?= shm_copy_url("/plugins/smashm2/index.php", "Öffentliche Adresse (ohne Login)") ?><?php endif; ?></div>
<?php endif; ?>

<?php elseif ($shm_page === "log"): ?>
<div class="shm-root">
  <div class="shm-card"><h3>Aktuelle Logdatei (letzte 300 Zeilen) <a class="shm-btn" onclick="loadLog()">Aktualisieren</a></h3>
  <div class="shm-log" id="shmlog">lade …</div></div>
</div>
<script>
function loadLog(){fetch("ajax.php?action=log",{cache:"no-store"}).then(r=>r.text()).then(t=>{var e=document.getElementById("shmlog");e.textContent=t;e.scrollTop=e.scrollHeight;});}
loadLog();
</script>

<?php else: /* settings */
$shm_lbip = $_SERVER["SERVER_ADDR"] ?? "LoxBerry-IP";
$shm_udpport = "11884";
$shm_general = @json_decode(@file_get_contents((isset($lbsconfigdir) ? $lbsconfigdir : "REPLACELBHOMEDIR/config/system") . "/general.json"), true);
if (!empty($shm_general["Mqtt"]["Udpinport"])) $shm_udpport = (string)$shm_general["Mqtt"]["Udpinport"];
$shm_st = @json_decode(@file_get_contents("$SHM_RUNTIME/state.json"), true) ?: [];
$shm_devs = $shm_st["devices"] ?? [];
$shm_ifs = $shm_st["listen"]["interfaces"] ?? [];
$shm_chk = function ($v) { return $v ? "checked" : ""; };
$shm_sel = function ($a, $shm_b) { return (string)$a === (string)$shm_b ? "selected" : ""; };
$shm_devOptions = function ($current) use ($shm_devs, $shm_sel) {
    $o = "<option value=''>– bitte wählen –</option>";
    $found = false;
    foreach ($shm_devs as $d) {
        $o .= "<option value='" . h($d["serial"]) . "' " . $shm_sel($current, $d["serial"]) . ">" . h($d["name"] . " · SN " . $d["serial"] . " · " . $d["ip"]) . "</option>";
        if ((string)$d["serial"] === (string)$current) $found = true;
    }
    if ($current !== "" && !$found) $o .= "<option value='" . h($current) . "' selected>SN " . h($current) . " (derzeit nicht empfangen)</option>";
    return $o;
};
?>
<style>
.shm-set .shm-sec{margin:0 0 16px}
.shm-set .shm-sec h3{font-size:13px}
.shm-set .hint{font-size:12px;color:#93a0b8;margin:4px 0 8px;line-height:1.45}
.shm-set .hint b,.shm-set .hint code{color:#cfd6e6}
.shm-set label{color:#e6ebf5;font-size:14px}
.shm-set label.l{display:block;font-weight:600;margin-top:12px;margin-bottom:4px;color:#cfd6e6;font-size:13px}
.shm-set label.cb{display:block;margin:7px 0;cursor:pointer}
.shm-set label.cb input,.shm-set .radios input{margin-right:8px;accent-color:#8b93ff;width:16px;height:16px;vertical-align:-3px}
.shm-set .radios{display:flex;flex-wrap:wrap;gap:6px 18px;margin:4px 0 6px}
.shm-set .row{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:0 18px}
.shm-set input[type=text],.shm-set input[type=number],.shm-set input[type=password],.shm-set select{
  width:100%;box-sizing:border-box;background:#0e1628;color:#e6ebf5;border:1px solid rgba(255,255,255,.14);
  border-radius:9px;padding:8px 10px;font-size:14px;font-family:inherit;height:auto;box-shadow:none;margin:0}
.shm-set input:focus,.shm-set select:focus{outline:none;border-color:#8b93ff}
.shm-set .actions{display:flex;gap:10px;flex-wrap:wrap;margin-top:4px}
.shm-set .actions button,.shm-set .actions a{background:#8b93ff;color:#0b1220 !important;border:0;border-radius:10px;padding:10px 18px;
  font-weight:700;font-size:14px;cursor:pointer;text-decoration:none !important;font-family:inherit}
.shm-set .actions a{background:rgba(255,255,255,.08);color:#e6ebf5 !important;border:1px solid rgba(255,255,255,.18)}
</style>

<div class="shm-root"><form method="post" action="index.php?page=settings" data-ajax="false" class="shm-set">
<input data-role="none" type="hidden" name="token" value="<?= h($shm_token) ?>">

<div class="shm-card shm-sec"><h3>Home Manager finden</h3>
  <label class="cb"><input data-role="none" type="checkbox" name="enabled" value="1" <?= $shm_chk($shm_cfg["enabled"]) ?>> Plugin aktiv (Werte per MQTT veröffentlichen)</label>
  <p class="hint">Der Sunny Home Manager 2.0 sendet seine Messwerte ca. 1× pro Sekunde per UDP-Multicast an 239.12.255.254:9522.
  Das Plugin lauscht nur passiv – keine Netzwerkscans, keine Zugangsdaten. Die automatische Erkennung ist daher die empfohlene Methode;
  mit „Seriennummer“ wird das Gerät fest zugeordnet und alle anderen Absender ignoriert.</p>
  <label class="l">Erkennung</label>
  <div class="radios">
    <label><input data-role="none" type="radio" name="detection" id="det-auto" value="auto" <?= $shm_cfg["detection"] === "auto" ? "checked" : "" ?>>Automatisch</label>
    <label><input data-role="none" type="radio" name="detection" id="det-serial" value="serial" <?= $shm_cfg["detection"] === "serial" ? "checked" : "" ?>>Seriennummer (fest)</label>
    <label><input data-role="none" type="radio" name="detection" id="det-ip" value="ip" <?= $shm_cfg["detection"] === "ip" ? "checked" : "" ?>>IP-Adresse</label>
  </div>
  <div class="row">
    <div><label class="l" for="serial">Seriennummer</label>
      <select data-role="none" name="serial" id="serial"><?= $shm_devOptions($shm_cfg["serial"]) ?></select>
      <p class="hint">Bei „Automatisch“ wird bevorzugt ein Gerät vom Typ Sunny Home Manager 2.0 gewählt.</p></div>
    <div><label class="l" for="ip">IP-Adresse des Home Managers</label>
      <input data-role="none" type="text" name="ip" id="ip" value="<?= h($shm_cfg["ip"]) ?>" placeholder="z. B. 192.168.178.40">
      <p class="hint">Nur nötig bei Erkennung „IP-Adresse“. Kommt kein Multicast an (anderes VLAN, IGMP-Snooping), im Sunny Portal beim Home Manager die IP des LoxBerry als <b>Unicast-Ziel</b> eintragen – das Plugin empfängt beides.</p></div>
  </div>
  <div class="row">
    <div><label class="l" for="interface">Netzwerkschnittstelle</label>
      <input data-role="none" type="text" name="interface" id="interface" value="<?= h($shm_cfg["interface"]) ?>">
      <p class="hint">„auto“ = alle IPv4-Schnittstellen<?= $shm_ifs ? " (derzeit: " . h(implode(", ", $shm_ifs)) . ")" : "" ?>, oder eine LoxBerry-IP.</p></div>
    <div><label class="l" for="multicast_group">Multicast-Gruppe</label>
      <input data-role="none" type="text" name="multicast_group" id="multicast_group" value="<?= h($shm_cfg["multicast_group"]) ?>"></div>
    <div><label class="l" for="port">UDP-Port</label>
      <input data-role="none" type="number" name="port" id="port" value="<?= h($shm_cfg["port"]) ?>" min="1" max="65535"></div>
  </div>
</div>

<div class="shm-card shm-sec"><h3>MQTT</h3>
  <div class="row">
    <div><label class="l" for="mqtt_topic">Basis-Topic</label>
      <input data-role="none" type="text" name="mqtt_topic" id="mqtt_topic" value="<?= h($shm_cfg["mqtt"]["topic"]) ?>">
      <p class="hint">Standard: <b>smashm2</b> → z. B. <code>smashm2/grid/power</code> → Loxone-Eingang <code>smashm2_grid_power</code></p></div>
    <div><label class="l" for="pub_throttle">Drosselfaktor x</label>
      <select data-role="none" name="pub_throttle" id="pub_throttle"><?php for ($x = 2; $x <= 10; $x++) echo "<option value='$x' " . $shm_sel((int)$shm_cfg["publish"]["throttle"], $x) . ">$x – jedes {$x}. Telegramm (ca. alle $x s)</option>"; ?></select>
      <p class="hint">Der Home Manager sendet ca. 1 Telegramm pro Sekunde. Übertragen wird nur jeder x-te Wert. Leistungen, Ströme, Spannungen,
      cos φ und Frequenz werden dabei über die letzten x Telegramme <b>gemittelt</b>; Zählerstände, Ladezustand und Geräteinfos
      werden mit dem letzten Wert gesendet, Autarkie und Eigenverbrauch aus den Mittelwerten berechnet.
      Die Visualisierung bleibt im Sekundentakt.</p></div>
  </div>
  <label class="cb"><input data-role="none" type="checkbox" name="mqtt_use_loxberry" value="1" <?= $shm_chk($shm_cfg["mqtt"]["use_loxberry"]) ?>> Broker-Zugangsdaten aus LoxBerry (MQTT Gateway) übernehmen</label>
  <div class="row">
    <div><label class="l" for="mqtt_host">Broker (nur ohne LoxBerry-Daten)</label><input data-role="none" type="text" name="mqtt_host" id="mqtt_host" value="<?= h($shm_cfg["mqtt"]["host"]) ?>"></div>
    <div><label class="l" for="mqtt_port">Port</label><input data-role="none" type="number" name="mqtt_port" id="mqtt_port" value="<?= h($shm_cfg["mqtt"]["port"]) ?>"></div>
    <div><label class="l" for="mqtt_user">Benutzer</label><input data-role="none" type="text" name="mqtt_user" id="mqtt_user" value="<?= h($shm_cfg["mqtt"]["user"]) ?>" autocomplete="off"></div>
    <div><label class="l" for="mqtt_pass">Passwort</label><input data-role="none" type="password" name="mqtt_pass" id="mqtt_pass" value="<?= $shm_cfg["mqtt"]["pass"] !== "" ? "********" : "" ?>" autocomplete="new-password"></div>
  </div>
  <div class="row">
    <div><label class="l" for="mqtt_forward">Weiterleitung an den Miniserver (MQTT Gateway)</label>
      <select data-role="none" name="mqtt_forward" id="mqtt_forward">
        <option value="all" <?= $shm_sel($shm_cfg["mqtt"]["forward"], "all") ?>>Alle Werte (<?= h($shm_cfg["mqtt"]["topic"]) ?>/#)</option>
        <option value="core" <?= $shm_sel($shm_cfg["mqtt"]["forward"], "core") ?>>Nur Kernwerte (Netz, Tageswerte, PV, Batterie, Haus, Kennzahlen)</option>
        <option value="none" <?= $shm_sel($shm_cfg["mqtt"]["forward"], "none") ?>>Keine – nur MQTT, nichts an den Miniserver</option>
      </select>
      <p class="hint">Legt fest, welche Topics das MQTT Gateway an den Miniserver schickt (Datei <code>mqtt_subscriptions.cfg</code>).
      Jeder weitergeleitete Wert ist ein eigener Aufruf des Gateways beim Miniserver. Laufen über das Gateway noch andere Plugins
      oder virtuelle Ausgänge, „Nur Kernwerte“ oder „Keine“ wählen. Die Werte bleiben im MQTT-Broker in jedem Fall verfügbar.</p></div>
  </div>
  <label class="cb"><input data-role="none" type="checkbox" name="mqtt_retain" value="1" <?= $shm_chk($shm_cfg["mqtt"]["retain"]) ?>> Retain-Flag setzen</label>
  <label class="cb"><input data-role="none" type="checkbox" name="pub_only_changed" value="1" <?= $shm_chk($shm_cfg["publish"]["only_changed"]) ?>> Nur geänderte Werte senden (alle 5 min vollständig)</label>
  <label class="cb"><input data-role="none" type="checkbox" name="pub_phases" value="1" <?= $shm_chk($shm_cfg["publish"]["phases"]) ?>> Phasenwerte L1–L3 senden</label>
  <label class="cb"><input data-role="none" type="checkbox" name="pub_extended" value="1" <?= $shm_chk($shm_cfg["publish"]["extended"]) ?>> Erweitert: Blind-/Scheinleistung und Phasenzähler</label>
  <label class="cb"><input data-role="none" type="checkbox" name="pub_json" value="1" <?= $shm_chk($shm_cfg["publish"]["json"]) ?>> Zusätzlich alles als JSON unter <code>…/json</code></label>
</div>

<div class="shm-card shm-sec"><h3>Energiefluss: PV &amp; Batterie (optional)</h3>
  <p class="hint">Der Home Manager misst nur am Netzanschlusspunkt (Bezug/Einspeisung). Für PV-Erzeugung, Hausverbrauch, Autarkie und Batterie
  braucht die Visualisierung eine zusätzliche Quelle: einen zweiten SMA Energy Meter als PV-Zähler oder ein MQTT-Topic (z. B. von einem Wechselrichter-Plugin).</p>
  <div class="row">
    <div><label class="l" for="pv_source">PV-Quelle</label>
      <select data-role="none" name="pv_source" id="pv_source">
        <option value="none" <?= $shm_sel($shm_cfg["pv"]["source"], "none") ?>>keine</option>
        <option value="meter" <?= $shm_sel($shm_cfg["pv"]["source"], "meter") ?>>Speedwire Energy Meter (PV-Zähler)</option>
        <option value="mqtt" <?= $shm_sel($shm_cfg["pv"]["source"], "mqtt") ?>>MQTT-Topic</option>
      </select></div>
    <div><label class="l" for="pv_meter_serial">PV-Zähler</label><select data-role="none" name="pv_meter_serial" id="pv_meter_serial"><?= $shm_devOptions($shm_cfg["pv"]["meter_serial"]) ?></select></div>
    <div><label class="l" for="pv_meter_direction">PV-Zähler misst Erzeugung als</label>
      <select data-role="none" name="pv_meter_direction" id="pv_meter_direction">
        <option value="export" <?= $shm_sel($shm_cfg["pv"]["meter_direction"], "export") ?>>Einspeisung (−)</option>
        <option value="import" <?= $shm_sel($shm_cfg["pv"]["meter_direction"], "import") ?>>Bezug (+)</option>
      </select></div>
  </div>
  <div class="row">
    <div><label class="l" for="pv_topic">PV-Leistung Topic (W)</label><input data-role="none" type="text" name="pv_topic" id="pv_topic" value="<?= h($shm_cfg["pv"]["topic"]) ?>" placeholder="z. B. sma/inverter/pac"></div>
    <div><label class="l" for="pv_factor">Faktor</label><input data-role="none" type="text" name="pv_factor" id="pv_factor" value="<?= h($shm_cfg["pv"]["factor"]) ?>">
      <p class="hint">1000 wenn das Topic kW liefert.</p></div>
  </div>
  <div class="row">
    <div><label class="l" for="ext_timeout_h">Gültigkeit externer Werte (Stunden)</label>
      <input data-role="none" type="number" name="ext_timeout_h" id="ext_timeout_h" min="1" max="168" step="1" value="<?= h($shm_cfg["external"]["timeout_h"]) ?>">
      <p class="hint">So lange gilt der letzte PV-/Batteriewert aus MQTT, bevor eine Warnung erscheint. Loxone sendet nur bei Änderung – im Winter
      bleiben 0 W bzw. 0 % oft lange gleich. Standard: 48 h (2 Tage).</p></div>
  </div>
  <details style="margin:10px 0 4px"><summary style="cursor:pointer;color:#b9c4ff;font-size:13px">PV- und Batteriewerte aus Loxone senden – Anleitung</summary>
  <div class="hint" style="margin-top:8px">
  Der Miniserver kann Werte über das LoxBerry-MQTT-Gateway veröffentlichen. In Loxone Config einen <b>virtuellen Ausgang</b> anlegen:<br>
  Adresse: <code>/dev/udp/<?= h($shm_lbip) ?>/<?= h($shm_udpport) ?></code><br>
  Darunter je Wert einen <b>virtuellen Ausgangsbefehl</b> (Analogausgang, „Befehl bei EIN“):<br>
  &nbsp;• PV-Leistung in W: <code>loxone/pv/power &lt;v&gt;</code><br>
  &nbsp;• Batterieleistung in W: <code>loxone/battery/power &lt;v&gt;</code><br>
  &nbsp;• Ladezustand in %: <code>loxone/battery/soc &lt;v&gt;</code><br>
  Hier dann als Quelle „MQTT-Topic“ wählen und die Topics <code>loxone/pv/power</code>, <code>loxone/battery/power</code>, <code>loxone/battery/soc</code> eintragen.
  Liefert Loxone kW, den Faktor auf 1000 setzen; bei der Batterie das Vorzeichen passend wählen.
  Loxone sendet nur bei Änderung – das Plugin verwendet den letzten Wert daher so lange weiter, wie oben unter „Gültigkeit externer Werte“ eingestellt.
  </div></details>
  <div class="row">
    <div><label class="l" for="bat_source">Batterie-Quelle</label>
      <select data-role="none" name="bat_source" id="bat_source">
        <option value="none" <?= $shm_sel($shm_cfg["battery"]["source"], "none") ?>>keine</option>
        <option value="mqtt" <?= $shm_sel($shm_cfg["battery"]["source"], "mqtt") ?>>MQTT-Topics</option>
      </select></div>
    <div><label class="l" for="bat_power_topic">Batterie-Leistung Topic (W)</label><input data-role="none" type="text" name="bat_power_topic" id="bat_power_topic" value="<?= h($shm_cfg["battery"]["power_topic"]) ?>"></div>
    <div><label class="l" for="bat_power_positive">Positive Werte bedeuten</label>
      <select data-role="none" name="bat_power_positive" id="bat_power_positive">
        <option value="discharge" <?= $shm_sel($shm_cfg["battery"]["power_positive"], "discharge") ?>>Entladen</option>
        <option value="charge" <?= $shm_sel($shm_cfg["battery"]["power_positive"], "charge") ?>>Laden</option>
      </select></div>
    <div><label class="l" for="bat_soc_topic">Ladezustand Topic (%)</label><input data-role="none" type="text" name="bat_soc_topic" id="bat_soc_topic" value="<?= h($shm_cfg["battery"]["soc_topic"]) ?>"></div>
  </div>
</div>

<div class="shm-card shm-sec"><h3>Visualisierung &amp; Diagnose</h3>
  <div class="row">
    <div><label class="l" for="visu_max_power">Skalierung Leistungsringe (W)</label><input data-role="none" type="number" name="visu_max_power" id="visu_max_power" value="<?= h($shm_cfg["visu"]["max_power"]) ?>" min="1000" max="100000">
      <p class="hint">z. B. PV-Spitzenleistung bzw. Hausanschluss.</p></div>
    <div><label class="l">Log-Level</label>
      <p class="hint">Wird nach LoxBerry-Vorgabe in der <b>Plugin-Verwaltung</b> eingestellt (Loglevel des Plugins). Die Logdateien sind dort und im Reiter „Log“ einsehbar.</p></div>
  </div>
  <label class="cb"><input data-role="none" type="checkbox" name="visu_public" value="1" <?= $shm_chk($shm_cfg["visu"]["public"]) ?>> Öffentliche Nur-Lese-Ansicht ohne Login (z. B. für Wand-Tablet oder Loxone-Webseiten-Baustein)</label>
  <?= shm_copy_url("/plugins/smashm2/index.php", "Öffentliche Adresse (erst nach „Speichern“ aktiv)") ?>
  <?= shm_copy_url("/admin/plugins/smashm2/kiosk.php", "Vollbild-Ansicht mit Login") ?>
  <p class="hint">Achtung: Jeder im LAN kann dann die Energiewerte sehen. Einstellungen bleiben geschützt.</p>
</div>

<div class="actions">
<button type="submit" data-role="none">Speichern</button>
<a href="index.php?page=settings&amp;restart=1&amp;token=<?= h($shm_token) ?>" data-role="none" data-ajax="false">Dienst neu starten</a>
</div>
</form></div>
<?php endif; ?>
<?php
if ($HAVE_LBWEB) LBWeb::lbfooter();
else echo "</body></html>";
