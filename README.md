# smashm2 – SMA Sunny Home Manager 2.0 für LoxBerry

Liest die Messwerte des **SMA Sunny Home Manager 2.0** (und kompatibler SMA Energy Meter) direkt aus dem
Netzwerk, stellt sie über das **LoxBerry-MQTT-Gateway** unter dem Topic `smashm2/…` bereit und zeigt eine
animierte **Energiefluss-Visualisierung**.

Voraussetzung: LoxBerry ≥ 3.0 (MQTT Gateway integriert), Python 3. Es werden keine zusätzlichen Pakete installiert.

## So funktioniert es

Der Home Manager sendet ca. 1× pro Sekunde ein Speedwire-Telegramm (SMA-EMETER-Protokoll, ID 0x6069) per
UDP-Multicast an `239.12.255.254:9522`. Darin stehen die Wirk-, Blind- und Scheinleistung (Bezug/Einspeisung)
gesamt und je Phase, Zählerstände, Strom, Spannung, cos φ, die Netzfrequenz, Seriennummer, SUSy-ID (372 = HM 2.0)
und die Firmware.

**Automatische Erkennung:** Das Plugin tritt der Multicast-Gruppe bei und wertet nur passiv die ohnehin gesendeten
Telegramme aus. Es scannt nichts, braucht keine Zugangsdaten und schreibt nichts an das Gerät. Telegramme werden
geprüft (Kennung „SMA“, Protokoll 0x6069, Seriennummer). Bevorzugt wird ein Gerät mit SUSy-ID 372. Unter
„Geräte“ kann der Home Manager per Seriennummer **fest zugeordnet** werden. Dann werden andere Absender ignoriert.

**Kommt kein Multicast an** (anderes VLAN, IGMP-Snooping, Docker/VM ohne Multicast): Im Sunny Portal beim
Home Manager die IP des LoxBerry als **Unicast-Ziel** eintragen (bis zu 4 IPs möglich). Das Plugin empfängt
Unicast und Multicast auf demselben Port. Alternativ kann die Erkennung auf „IP-Adresse“ gestellt werden.

## MQTT-Topics (Basis `smashm2`)

| Topic | Inhalt |
|---|---|
| `smashm2/status` | `online` / `offline` (Last Will, retained) |
| `smashm2/grid/power` | Saldo in W (+ Bezug / − Einspeisung) |
| `smashm2/grid/power_import`, `power_export` | W |
| `smashm2/grid/energy_import`, `energy_export` | Zählerstände in kWh |
| `smashm2/grid/frequency`, `cosphi` | Hz, – |
| `smashm2/L1…L3/power`, `power_import`, `power_export`, `current`, `voltage`, `cosphi` | je Phase |
| `smashm2/today/energy_import`, `energy_export`, `pv_energy`, `house_energy` | kWh seit Mitternacht |
| `smashm2/pv/power`, `house/power`, `battery/power`, `battery/soc` | nur mit PV-/Batteriequelle |
| `smashm2/kpi/autarky`, `kpi/selfconsumption` | % |
| `smashm2/info/serial`, `device`, `firmware`, `ip`, `susyid`, `lastupdate` | Geräteinfos |

**Drosselfaktor x (2–10, Standard 5):** Übertragen wird nur jedes x-te Telegramm des Home Managers (≈ alle x Sekunden).
Leistungen, Ströme, Spannungen, cos φ und Frequenz sind dabei Mittelwerte über die x Telegramme; Zählerstände,
Ladezustand und Geräteinfos werden mit dem letzten Wert gesendet. Zusätzlich gilt „nur geänderte Werte senden“.

Optional: Blind-/Scheinleistung, Phasenzähler und ein Gesamt-JSON unter `smashm2/json`.

Das Plugin trägt `smashm2/#` per `mqtt_subscriptions.cfg` beim MQTT Gateway ein. In Loxone Config virtuelle
Eingänge anlegen, z. B. `smashm2_grid_power`. Die Seite „Messwerte & Topics“ listet alle Namen auf.
Falls die Subscription nicht automatisch erscheint, `smashm2/#` im MQTT Gateway unter „Subscriptions“ eintragen.

## PV, Hausverbrauch & Batterie

Der Home Manager misst nur am Netzanschlusspunkt. Für PV-Erzeugung, Hausverbrauch, Autarkie und Batterie
kann eine Zusatzquelle gewählt werden:

- ein zweiter **SMA Energy Meter** als PV-Erzeugungszähler (wird automatisch mit erkannt) oder
- ein **MQTT-Topic** (z. B. von einem Wechselrichter- oder Modbus-Plugin), für die Batterie Leistung + SoC.

Hausverbrauch = Netzbezug − Einspeisung + PV + Batterie-Entladung − Batterie-Ladung.

## Weboberfläche

- **Energiefluss:** animierte Flüsse PV/Netz/Haus/Batterie, Kennzahlen, Phasen, 24-h-Verlauf
- **kiosk.php:** Vollbild für Tablets
- optional öffentliche Nur-Lese-Ansicht unter `/plugins/smashm2/`, standardmäßig aus
- Messwerte & Topics, Geräte, Einstellungen, Log

## Logdateien

Das Logging folgt der LoxBerry-Vorgabe: Beim Start legt `bin/smashm2_run.sh` über `libs/bashlib/loxberry_log.sh`
eine Logsitzung an (Paket `smashm2`, Name `daemon`). Sie ist in der LoxBerry-Logdatenbank registriert und
erscheint in der Plugin-Verwaltung unter „Logdateien“. Die Zeilen haben das LoxBerry-Format
(`HH:MM:SS.mmm <INFO> …`). Das **Loglevel** wird in der Plugin-Verwaltung eingestellt und vom Daemon
alle 30 s übernommen. Weil die Logs auf dem tmpfs liegen, ist eine Logdatei auf 1 MB begrenzt.

## Dateien

- Daemon: `bin/smashm2.py`, Parser: `bin/speedwire.py`, MQTT: `bin/minimqtt.py`
- Steuerung: `bin/smashm2_ctl.sh start|stop|restart|status|check`. Ein Watchdog läuft alle 5 min per Cron.
- Laufzeitdaten: `/dev/shm/smashm2/`
- Alle Pfade setzt der LoxBerry-Installer über die `REPLACELB…`-Platzhalter ein. Es gibt keine fest kodierten Pfade.

## Installation & Updates

Aktuelle Version: <https://github.com/Hofmanju/LoxBerry-Plugin-smashm2/releases/latest>

In LoxBerry unter **Plugin-Verwaltung** die ZIP-Datei eines Releases installieren. Das Plugin unterstützt
automatische Updates. Die Einstellung dazu findest du in der Plugin-Verwaltung.

### Neue Version veröffentlichen (für den Autor)

1. Versionsnummer in `plugin.cfg` und in `release.cfg` (`VERSION`, `ARCHIVEURL`) erhöhen, `CHANGELOG.md` ergänzen.
2. Dateien ins Repository hochladen.
3. Auf GitHub ein Release mit dem Tag `v<version>` anlegen (z. B. `v1.0.8`).
4. LoxBerry findet das Update über `release.cfg`. Vorabversionen werden über `prerelease.cfg` angeboten.

## Autor & Lizenz

Jürgen Hofmann · MIT-Lizenz (siehe `LICENSE`) · <https://github.com/Hofmanju/LoxBerry-Plugin-smashm2>
