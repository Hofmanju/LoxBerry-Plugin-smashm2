# Änderungen

## 1.0.10 – 08.12.2026
- Neue Einstellung „Weiterleitung an den Miniserver (MQTT Gateway)“: alle Werte, nur Kernwerte oder keine. Das Plugin schreibt `mqtt_subscriptions.cfg` passend dazu; das MQTT Gateway übernimmt die Änderung selbst. Hintergrund: Viele weitergeleitete Werte können das Gateway so auslasten, dass andere Daten (virtuelle Ausgänge des Miniservers, andere Plugins) nicht mehr durchkommen.
- Bestehende Installationen behalten ihre Einstellungen und leiten weiter alle Werte weiter. Neuinstallationen: nur Kernwerte, Phasenwerte aus.
- `smashm2/info/lastupdate` wird höchstens einmal pro Minute gesendet statt bei jedem Senden.
- Die Meldung „Der Hintergrunddienst liefert keine Daten“ erscheint nicht mehr fälschlich, wenn die Uhr von Browser und LoxBerry voneinander abweichen. Das Alter der Daten wird jetzt auf dem LoxBerry berechnet; auch „Aktualisiert vor …“ und die 24-h-Grafik gleichen die Abweichung aus.

## 1.0.9 – 29.11.2026
- Öffentliche Ansicht: Die leeren Felder „SN“ und „IP“ in der Kopfzeile werden nicht mehr angezeigt (Seriennummer und IP bleiben dort absichtlich verborgen).
- Nach einem Update lädt der Browser die neue Oberfläche sofort statt einer zwischengespeicherten alten Version.

## 1.0.8 – 28.11.2026
- Kennzahlen ruhiger: „Autarkie heute“ und „Eigenverbrauch heute“ werden aus den Tagesenergien berechnet; der Momentanwert steht klein darunter. Die momentane Autarkie springt ohne Verbrauch nicht mehr auf „–“, sondern zeigt 100 %.
- Neue MQTT-Topics `smashm2/today/autarky` und `smashm2/today/selfconsumption`.
- Batterie-Ladezustand ohne Nachkommastellen.
- Neue Einstellung „Gültigkeit externer Werte“ (Standard 48 h): So lange gelten PV- und Batteriewerte aus MQTT/Loxone, bevor gewarnt wird.

## 1.0.7 – 28.11.2026
- Automatische Updates über GitHub (`release.cfg` / `prerelease.cfg`).
- MIT-Lizenz hinzugefügt.

## 1.0.6 – 26.11.2026
- Adressen der öffentlichen Ansicht und der Vollbild-Ansicht als Feld mit „Kopieren“- und „Öffnen“-Knopf (auch auf iPad/iPhone und ohne HTTPS).

## 1.0.5 – 26.11.2026
- Öffentliche Ansicht: vollständiger, klickbarer Link (`/plugins/smashm2/index.php`) in Einstellungen und Energiefluss-Seite; `index.html` leitet weiter.
- Anleitung „PV- und Batteriewerte aus Loxone senden“ mit dem UDP-Port des MQTT Gateways aus der LoxBerry-Konfiguration.
- Externe PV-/Batteriewerte gelten 15 Minuten (Loxone sendet nur bei Änderung).

## 1.0.4 – 26.11.2026
- Behoben: „Cannot use object of type stdClass as array“ auf der Einstellungsseite. Der LoxBerry-Seitenkopf belegt globale Variablen wie `$cfg`; alle Variablen des Plugins tragen jetzt das Präfix `shm_`.

## 1.0.3 – 26.11.2026
- Einstellungsseite ohne Fieldsets/jQuery-Mobile-Elemente neu aufgebaut: Unter LoxBerry 4 war nur der erste Abschnitt sichtbar.
- PHP-Fehler werden auf der Seite angezeigt statt die Seite abzuschneiden.

## 1.0.2 – 26.11.2026
- Neu: Drosselfaktor x (2–10) statt Sendeintervall. Nur jedes x-te Telegramm wird übertragen; Leistungen, Ströme, Spannungen, cos φ und Frequenz werden über die x Telegramme gemittelt, Autarkie und Eigenverbrauch aus den Mittelwerten berechnet. Ein bisheriges Sendeintervall wird übernommen.
- E-Mail-Adresse des Autors korrigiert.

## 1.0.1 – 26.11.2026
- Keine fest kodierten Pfade mehr: Daemon-, Cron-, Install- und Deinstallationsskripte nutzen die LoxBerry-Platzhalter (`REPLACELB…`). Behebt die Installer-Warnung zu hardkodierten Pfaden.
- Logging nach LoxBerry-Vorgabe: Logsitzung über `loxberry_log.sh`, LoxBerry-Zeilenformat, Loglevel aus der Plugin-Verwaltung (`CUSTOM_LOGLEVELS=true`), Größenbegrenzung wegen tmpfs.
- Eigene Loglevel-Einstellung im Plugin entfernt.
- Titel auf höchstens 25 Zeichen gekürzt („SMA Home Manager 2.0“).
- Autor eingetragen: Jürgen Hofmann.

## 1.0.0 – 26.11.2026
- Erste Version: Speedwire-Empfang (Multicast/Unicast), passive Geräteerkennung, MQTT-Veröffentlichung unter `smashm2/…`, Energiefluss-Visualisierung.
