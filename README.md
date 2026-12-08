# smashm2 – SMA Sunny Home Manager 2.0 für LoxBerry

Liest die Messwerte des **SMA Sunny Home Manager 2.0** (und kompatibler SMA Energy Meter) direkt aus dem
Netzwerk, stellt sie über das **LoxBerry-MQTT-Gateway** unter dem Topic `smashm2/…` dem Loxone Miniserver bereit
und zeigt eine animierte **Energiefluss-Visualisierung**.

![Energiefluss](docs/screenshots/energiefluss.png)

## Warum dieses Plugin?

Der Sunny Home Manager 2.0 schickt seine Messwerte etwa einmal pro Sekunde per **UDP-Multicast** ins Netz
(Speedwire-Protokoll, `239.12.255.254:9522`). **Der Loxone Miniserver kann diese Telegramme nicht selbst
empfangen:** Er tritt keiner Multicast-Gruppe bei und kann das binäre Speedwire-Format nicht auswerten.
Ohne Gateway kommen die Werte des Home Managers also nicht in die Loxone-Welt.

smashm2 ist dieses Gateway. Der LoxBerry empfängt die Telegramme, wertet sie aus und gibt Netzbezug,
Einspeisung, Phasenwerte, Zählerstände und Tageswerte als einfache Zahlen per MQTT weiter. Das MQTT Gateway
des LoxBerry reicht sie an den Miniserver durch.

## Keine Konfiguration nötig

**Installieren – fertig.** Für den Grundbetrieb ist keine Einstellung und keine Änderung am System nötig:

- **Home Manager:** nichts einrichten, kein Sunny Portal, keine Zugangsdaten. Das Plugin hört nur passiv mit,
  was der Home Manager ohnehin sendet. Es scannt nichts und schreibt nichts an das Gerät.
- **Netzwerk:** keine Änderung. Der Home Manager wird automatisch erkannt.
- **LoxBerry:** keine zusätzlichen Pakete. Das Plugin nutzt das eingebaute MQTT Gateway mit dessen Zugangsdaten
  und meldet seine Subscription `smashm2/#` selbst an.
- **Loxone:** keine Änderung, solange du die Übertragung von und zu Loxone nicht nutzen möchtest.
  Energiefluss, Kennzahlen, 24-h-Verlauf und Messwerte funktionieren direkt nach der Installation.

Nur wenn du es willst, kommt Konfiguration hinzu:

- **Werte in Loxone nutzen:** In Loxone Config virtuelle Eingänge anlegen (z. B. `smashm2_grid_power`).
  Die Seite „Messwerte & Topics“ listet alle Namen fertig auf.
- **PV und Batterie aus Loxone ins Plugin senden:** Der Home Manager misst nur am Netzanschlusspunkt.
  Für PV-Erzeugung, Hausverbrauch, Autarkie und Batterie kann Loxone die Werte über das MQTT Gateway schicken.
  Eine Anleitung mit Adresse und Port steht direkt in den Einstellungen.

Voraussetzung: LoxBerry ab 3.0 mit dem eingebauten MQTT Gateway. Getestet mit LoxBerry 4.0 auf einem Raspberry Pi 4.

## Installation & Updates

1. Das ZIP des aktuellen Releases herunterladen:
   <https://github.com/Hofmanju/LoxBerry-Plugin-smashm2/releases/latest>
2. In LoxBerry unter **Plugin-Verwaltung** das ZIP installieren.
3. Plugin öffnen – nach wenigen Sekunden erscheint der Energiefluss.

Das Plugin unterstützt **automatische Updates**. Die Einstellung dazu findest du in der Plugin-Verwaltung.

## Screenshots

| Energiefluss auf dem Tablet (`kiosk.php`) | Auf dem Smartphone |
|---|---|
| ![Vollbild auf dem Tablet](docs/screenshots/kiosk-tablet.png) | ![Smartphone](docs/screenshots/smartphone.png) |

**Messwerte & Topics** – alle Messwerte je Phase und die Namen der virtuellen Eingänge für Loxone:

![Messwerte und Topics](docs/screenshots/messwerte.png)

**Geräte** – automatisch erkannte Home Manager und Energy Meter:

![Geräte](docs/screenshots/geraete.png)

**Einstellungen** – alles optional, die Vorgaben passen für die meisten Anlagen:

![Einstellungen](docs/screenshots/einstellungen.png)

<sub>Die Screenshots zeigen Beispieldaten mit PV und Batterie über MQTT.</sub>

## So funktioniert es

Der Home Manager sendet ca. 1× pro Sekunde ein Speedwire-Telegramm (SMA-EMETER-Protokoll, ID 0x6069) per
UDP-Multicast an `239.12.255.254:9522`. Darin stehen die Wirk-, Blind- und Scheinleistung (Bezug/Einspeisung)
gesamt und je Phase, Zählerstände, Strom, Spannung, cos φ, die Netzfrequenz, Seriennummer, SUSy-ID (372 = HM 2.0)
und die Firmware.

**Automatische Erkennung:** Das Plugin tritt der Multicast-Gruppe bei und wertet nur passiv die ohnehin gesendeten
Telegramme aus. Telegramme werden geprüft (Kennung „SMA“, Protokoll 0x6069, Seriennummer). Bevorzugt wird ein
Gerät mit SUSy-ID 372. Unter „Geräte“ kann der Home Manager per Seriennummer **fest zugeordnet** werden. Dann
werden andere Absender ignoriert.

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
| `smashm2/today/autarky`, `today/selfconsumption` | % aus den Tagesenergien |
| `smashm2/pv/power`, `house/power`, `battery/power`, `battery/soc` | nur mit PV-/Batteriequelle |
| `smashm2/kpi/autarky`, `kpi/selfconsumption` | % (Momentanwerte) |
| `smashm2/info/serial`, `device`, `firmware`, `ip`, `susyid`, `lastupdate` | Geräteinfos |

**Drosselfaktor x (2–10, Standard 5):** Übertragen wird nur jedes x-te Telegramm des Home Managers (≈ alle x Sekunden).
Leistungen, Ströme, Spannungen, cos φ und Frequenz sind dabei Mittelwerte über die x Telegramme; Zählerstände,
Ladezustand und Geräteinfos werden mit dem letzten Wert gesendet. Zusätzlich gilt „nur geänderte Werte senden“.

Optional: Blind-/Scheinleistung, Phasenzähler und ein Gesamt-JSON unter `smashm2/json`.

**Weiterleitung an den Miniserver:** Welche Topics das MQTT Gateway an den Miniserver schickt, steuert die Einstellung
„Weiterleitung an den Miniserver“. Das Plugin schreibt dazu `mqtt_subscriptions.cfg`:

- **Alle Werte** – `smashm2/#` (Verhalten bis 1.0.9, bleibt bei bestehenden Installationen eingestellt)
- **Nur Kernwerte** – Netz (Leistung, Bezug, Einspeisung, Zählerstände), `today/#`, `pv/#`, `battery/#`, `house/#`, `kpi/#`, `status` (Standard bei Neuinstallation)
- **Keine** – die Werte stehen nur im MQTT-Broker (z. B. für Stats4Lox oder andere Abnehmer)

Jeder weitergeleitete Wert ist ein eigener Aufruf des Gateways beim Miniserver. Laufen über das Gateway noch andere
Plugins oder virtuelle Ausgänge des Miniservers, und kommen deren Daten nicht mehr an, „Nur Kernwerte“ oder „Keine“ wählen.

## PV, Hausverbrauch & Batterie (optional)

Der Home Manager misst nur am Netzanschlusspunkt. Für PV-Erzeugung, Hausverbrauch, Autarkie und Batterie
kann eine Zusatzquelle gewählt werden:

- ein zweiter **SMA Energy Meter** als PV-Erzeugungszähler (wird automatisch mit erkannt) oder
- ein **MQTT-Topic** (z. B. vom Miniserver oder einem Wechselrichter-Plugin), für die Batterie Leistung + SoC.

Hausverbrauch = Netzbezug − Einspeisung + PV + Batterie-Entladung − Batterie-Ladung.

**Werte aus Loxone senden:** In Loxone Config einen virtuellen Ausgang mit der Adresse
`/dev/udp/<LoxBerry-IP>/<UDP-Port des MQTT Gateways>` anlegen und darunter z. B. die Befehle
`loxone/pv/power <v>`, `loxone/battery/power <v>` und `loxone/battery/soc <v>`. Im Plugin dann diese Topics
eintragen. Loxone sendet nur bei Änderung. Darum gilt der letzte Wert so lange, wie unter
„Gültigkeit externer Werte“ eingestellt (Standard 48 h).

## Weboberfläche

- **Energiefluss:** animierte Flüsse PV/Netz/Haus/Batterie, Kennzahlen, Phasen, 24-h-Verlauf
- **kiosk.php:** Vollbild für Tablets
- optional öffentliche Nur-Lese-Ansicht unter `/plugins/smashm2/`, standardmäßig aus
- Messwerte & Topics, Geräte, Einstellungen, Log

## Logdateien

Das Logging folgt der LoxBerry-Vorgabe: Beim Start legt `bin/smashm2_run.sh` über `libs/bashlib/loxberry_log.sh`
eine Logsitzung an (Paket `smashm2`, Name `daemon`). Sie erscheint in der Plugin-Verwaltung unter „Logdateien“.
Das **Loglevel** wird in der Plugin-Verwaltung eingestellt und vom Daemon alle 30 s übernommen. Weil die Logs auf
dem tmpfs liegen, ist eine Logdatei auf 1 MB begrenzt.

## Dateien

- Daemon: `bin/smashm2.py`, Parser: `bin/speedwire.py`, MQTT: `bin/minimqtt.py` (nur Python-Standardbibliothek)
- Steuerung: `bin/smashm2_ctl.sh start|stop|restart|status|check`. Ein Watchdog läuft alle 5 min per Cron.
- Laufzeitdaten: `/dev/shm/smashm2/`
- Alle Pfade setzt der LoxBerry-Installer über die `REPLACELB…`-Platzhalter ein. Es gibt keine fest kodierten Pfade.

### Neue Version veröffentlichen (für den Autor)

1. Versionsnummer in `plugin.cfg` und in `release.cfg` (`VERSION`, `ARCHIVEURL`) erhöhen, `CHANGELOG.md` ergänzen.
   `release.cfg` muss mit der Zeile `[AUTOUPDATE]` beginnen.
2. Dateien ins Repository hochladen.
3. Auf GitHub ein Release mit dem Tag `v<version>` anlegen (z. B. `v1.0.8`).
4. LoxBerry findet das Update über `release.cfg`. Vorabversionen werden über `prerelease.cfg` angeboten.

## Fragen & Fehler

Fehler und Wünsche bitte als [Issue auf GitHub](https://github.com/Hofmanju/LoxBerry-Plugin-smashm2/issues) melden.

## Autor & Lizenz

Jürgen Hofmann · MIT-Lizenz (siehe `LICENSE`) · <https://github.com/Hofmanju/LoxBerry-Plugin-smashm2>
