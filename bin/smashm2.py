#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
smashm2 – LoxBerry-Plugin-Daemon für den SMA Sunny Home Manager 2.0

* empfängt die Speedwire-Telegramme (Multicast 239.12.255.254:9522 und/oder Unicast)
* erkennt Geräte passiv anhand ihrer Telegramme (kein Scan, keine Zugangsdaten)
* veröffentlicht die Messwerte über den LoxBerry-MQTT-Broker unter <topic>/...
* schreibt den aktuellen Zustand für die Weboberfläche nach /dev/shm/smashm2/
"""

import argparse
import fcntl
import json
import logging
import os
import signal
import socket
import struct
import sys
import threading
import time
import traceback
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import speedwire  # noqa: E402
from minimqtt import MiniMQTT  # noqa: E402

VERSION = "1.0.10"
PLUGIN = "smashm2"
# Pfade: Die Platzhalter REPLACELB... ersetzt der LoxBerry-Installer bei der Installation.
LBHOME = os.environ.get("LBHOMEDIR") or "REPLACELBHOMEDIR"
LBPCONFIG = "REPLACELBPCONFIGDIR"
LBPDATA = "REPLACELBPDATADIR"
LBPLOG = "REPLACELBPLOGDIR"

DEFAULT_CONFIG = {
    "enabled": True,
    "detection": "auto",          # auto | serial | ip
    "serial": "",
    "ip": "",
    "multicast_group": "239.12.255.254",
    "port": 9522,
    "interface": "auto",          # auto = alle IPv4-Schnittstellen, sonst IP der Schnittstelle
    "mqtt": {
        "topic": "smashm2",
        "use_loxberry": True,
        "host": "localhost",
        "port": 1883,
        "user": "",
        "pass": "",
        "retain": True,
        # Weiterleitung an den Miniserver über das MQTT Gateway (mqtt_subscriptions.cfg):
        # all = <topic>/# (Verhalten bis 1.0.9), core = nur Kernwerte, none = nichts
        "forward": "all",
    },
    "publish": {
        "throttle": 5,           # Drosselfaktor: nur jedes x-te Telegramm senden (2-10), gemittelt
        "only_changed": True,
        "phases": True,
        "extended": False,
        "json": False,
    },
    "pv": {
        "source": "none",         # none | meter | mqtt
        "meter_serial": "",
        "meter_direction": "export",
        "topic": "",
        "factor": 1.0,
    },
    "battery": {
        "source": "none",         # none | mqtt
        "power_topic": "",
        "power_positive": "discharge",  # discharge | charge
        "soc_topic": "",
    },
    "external": {
        "timeout_h": 48,          # externe PV-/Batteriewerte gelten so lange (Loxone sendet nur bei Änderung)
    },
    "visu": {
        "public": False,
        "max_power": 10000,
    },
}

log = logging.getLogger("smashm2")
OK = 25
logging.addLevelName(OK, "OK")


# --------------------------------------------------------------------- Logging nach LoxBerry-Vorgabe
class LoxBerryLogHandler(logging.Handler):
    """Schreibt im LoxBerry-Logformat: 'HH:MM:SS.mmm <LEVEL> Meldung'.

    Die Logdatei liegt auf dem tmpfs von LoxBerry; sie wird daher auf max_bytes begrenzt.
    """
    TAGS = {logging.DEBUG: "DEBUG", logging.INFO: "INFO", OK: "OK", logging.WARNING: "WARNING",
            logging.ERROR: "ERROR", logging.CRITICAL: "CRITICAL"}

    def __init__(self, path, max_bytes=1024 * 1024):
        super().__init__()
        self.path = path
        self.max_bytes = max_bytes
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            self._write("=" * 80 + "\n<LOGSTART> %s TASK STARTED\n<LOGSTART> smashm2 Daemon\n"
                        % datetime.now().strftime("%d.%m.%Y %H:%M:%S"))

    def _write(self, text):
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(text)

    def emit(self, record):
        try:
            now = datetime.now()
            tag = self.TAGS.get(record.levelno, record.levelname)
            msg = record.getMessage().replace("\n", " ")
            if record.exc_info:
                msg += " | " + "".join(traceback.format_exception(*record.exc_info)).strip().replace("\n", " | ")
            self._write("%s.%03d <%s> %s\n" % (now.strftime("%H:%M:%S"), now.microsecond // 1000, tag, msg))
            if os.path.getsize(self.path) > self.max_bytes:
                with open(self.path, "rb") as f:
                    f.seek(-self.max_bytes // 4, os.SEEK_END)
                    tail = f.read().split(b"\n", 1)[-1]
                with open(self.path, "wb") as f:
                    f.write(b"<WARNING> Logdatei gekuerzt (tmpfs-Schutz)\n" + tail)
        except Exception:  # pragma: no cover
            self.handleError(record)

    def end(self):
        self._write("<LOGEND> %s TASK FINISHED\n" % datetime.now().strftime("%d.%m.%Y %H:%M:%S"))


def loxberry_loglevel(default=6):
    """Liest das vom Benutzer in der Plugin-Verwaltung gesetzte Loglevel (0-7)."""
    path = os.path.join(LBHOME, "data/system/plugindatabase.json")
    try:
        with open(path) as f:
            db = json.load(f)
    except (OSError, ValueError):
        return default
    stack = [db]
    while stack:
        n = stack.pop()
        if isinstance(n, dict):
            if str(n.get("folder", "")).lower() == PLUGIN and "loglevel" in n:
                try:
                    return int(n["loglevel"])
                except (TypeError, ValueError):
                    return default
            stack.extend(v for v in n.values() if isinstance(v, (dict, list)))
        elif isinstance(n, list):
            stack.extend(n)
    return default


def apply_loglevel(lb_level):
    """LoxBerry-Level (Syslog 0-7) -> Python-Logging-Level."""
    m = {7: logging.DEBUG, 6: logging.INFO, 5: OK, 4: logging.WARNING, 3: logging.ERROR}
    logging.getLogger().setLevel(m.get(lb_level, logging.CRITICAL if lb_level < 3 else logging.DEBUG))


# --------------------------------------------------------------------- Helfer
def deep_merge(base, override):
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def atomic_write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, separators=(",", ":"))
    os.replace(tmp, path)


def to_float(v):
    try:
        if isinstance(v, (bytes, bytearray)):
            v = v.decode("utf-8", "replace")
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("{"):
                d = json.loads(v)
                for key in ("value", "val", "power", "state"):
                    if key in d:
                        return float(d[key])
                return None
            v = v.replace(",", ".")
        return float(v)
    except (ValueError, TypeError, json.JSONDecodeError):
        return None


def fmt(v):
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float):
        if v.is_integer():
            return str(int(v))
        return repr(round(v, 4))
    return str(v)


def ipv4_interfaces():
    """Liefert [(name, ip)] aller IPv4-Schnittstellen außer Loopback (Linux)."""
    res = []
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        for _idx, name in socket.if_nameindex():
            try:
                ifreq = struct.pack("256s", name[:15].encode())
                addr = fcntl.ioctl(s.fileno(), 0x8915, ifreq)[20:24]  # SIOCGIFADDR
                ip = socket.inet_ntoa(addr)
                if not ip.startswith("127."):
                    res.append((name, ip))
            except OSError:
                pass
    finally:
        s.close()
    return res


def loxberry_mqtt():
    """MQTT-Zugangsdaten aus der LoxBerry-Systemkonfiguration (LB 3.x / MQTT Gateway 2.x)."""
    lbsconfig = os.environ.get("LBSCONFIG", os.path.join(LBHOME, "config/system"))
    path = os.path.join(lbsconfig, "general.json")
    try:
        with open(path) as f:
            g = json.load(f)
        m = g.get("Mqtt")
        if m:
            return {"host": m.get("Brokerhost") or "localhost",
                    "port": int(m.get("Brokerport") or 1883),
                    "user": m.get("Brokeruser") or "",
                    "pass": m.get("Brokerpass") or ""}
    except (OSError, ValueError) as e:
        log.debug("general.json nicht lesbar: %s", e)
    return None


FORWARD_CORE = ("grid/power", "grid/power_import", "grid/power_export", "grid/energy_import",
                "grid/energy_export", "today/#", "pv/#", "battery/#", "house/#", "kpi/#", "status")


def subscription_lines(cfg):
    """Zeilen für mqtt_subscriptions.cfg (MQTT Gateway → Miniserver) je nach Einstellung."""
    t = str(cfg["mqtt"].get("topic") or "smashm2").strip("/") or "smashm2"
    mode = str(cfg["mqtt"].get("forward") or "all")
    if mode == "none":
        return []
    if mode == "core":
        return ["%s/%s" % (t, x) for x in FORWARD_CORE]
    return ["%s/#" % t]


def sync_subscriptions(cfg, cfg_dir):
    """Schreibt mqtt_subscriptions.cfg nur bei Änderung (das MQTT Gateway liest die Datei dann neu ein)."""
    path = os.path.join(cfg_dir, "mqtt_subscriptions.cfg")
    lines = subscription_lines(cfg)
    content = "".join(l + "\n" for l in lines)
    try:
        with open(path) as f:
            if f.read() == content:
                return
    except OSError:
        pass
    try:
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            f.write(content)
        os.replace(tmp, path)
        log.info("Weiterleitung an den Miniserver: %s", ", ".join(lines) if lines else "keine")
    except OSError as e:
        log.warning("mqtt_subscriptions.cfg: %s", e)


# --------------------------------------------------------------------- Daemon
class Daemon:
    def __init__(self, args):
        self.args = args
        self.cfg_path = args.config
        self.runtime = args.runtime
        self.datadir = args.data
        os.makedirs(self.runtime, exist_ok=True)
        os.makedirs(self.datadir, exist_ok=True)
        self.cfg = dict(DEFAULT_CONFIG)
        self.cfg_mtime = None
        self.stop_ev = threading.Event()
        self.started = time.time()

        self.sock = None
        self.joined = set()
        self.last_join_check = 0
        self.packets = 0
        self.invalid = 0
        self.last_packet = 0

        self.devices = {}   # serial -> info
        self.meas = {}      # serial -> letztes geparstes Telegramm
        self.ext = {}       # externe MQTT-Werte: key -> (wert, zeit)
        self.mqtt = None
        self.mqtt_sig = None
        self.last_pub = 0
        self.acc = []            # gesammelte Telegramme für die Drosselung
        self.acc_serial = None
        self.last_topics = {}
        self.last_full_pub = 0
        self.last_lastupdate = 0
        self.published = {}
        self.ext_topics = {}

        self.daily = self._load_json(os.path.join(self.datadir, "daily.json"), {})
        self.history = self._load_json(os.path.join(self.datadir, "history.json"), [])
        self.history = [h for h in self.history if h and h[0] > time.time() - 86400]
        self.min_acc = None
        self.last_integ = None
        self.last_persist = time.time()
        self.flow = {}
        self.last_loglevel_check = 0

    # ------------------------------------------------------------ Config
    @staticmethod
    def _load_json(path, default):
        try:
            with open(path) as f:
                return json.load(f)
        except (OSError, ValueError):
            return default

    def load_config(self, force=False):
        try:
            mtime = os.path.getmtime(self.cfg_path)
        except OSError:
            mtime = None
        if not force and mtime == self.cfg_mtime:
            return False
        self.cfg_mtime = mtime
        user = self._load_json(self.cfg_path, {}) if mtime else {}
        pub = (user or {}).get("publish", {})
        if "throttle" not in pub and "interval" in pub:   # Übernahme aus Version <= 1.0.1
            pub["throttle"] = pub.get("interval")
        self.cfg = deep_merge(DEFAULT_CONFIG, user)
        self.acc = []
        log.info("Konfiguration geladen (Erkennung: %s)", self.cfg["detection"])
        sync_subscriptions(self.cfg, os.path.dirname(os.path.abspath(self.cfg_path)))
        return True

    @property
    def topic(self):
        t = str(self.cfg["mqtt"].get("topic") or "smashm2").strip("/")
        return t or "smashm2"

    # ------------------------------------------------------------ Socket
    def open_socket(self):
        self.close_socket()
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 18)
        s.bind(("", int(self.cfg["port"])))
        s.settimeout(0.5)
        self.sock = s
        self.joined = set()
        self.join_groups()
        log.info("Lausche auf UDP-Port %s (Multicast %s)", self.cfg["port"], self.cfg["multicast_group"])

    def close_socket(self):
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None

    def join_groups(self):
        self.last_join_check = time.time()
        group = self.cfg["multicast_group"]
        iface = str(self.cfg.get("interface") or "auto")
        targets = [ip for _n, ip in ipv4_interfaces()] if iface == "auto" else [iface]
        if not targets:
            targets = ["0.0.0.0"]
        for ip in targets:
            if ip in self.joined:
                continue
            try:
                mreq = struct.pack("4s4s", socket.inet_aton(group), socket.inet_aton(ip))
                self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
                self.joined.add(ip)
                log.info("Multicast-Gruppe %s auf Schnittstelle %s beigetreten", group, ip)
            except OSError as e:
                if e.errno == 98:  # bereits Mitglied
                    self.joined.add(ip)
                else:
                    log.warning("Beitritt Multicast %s auf %s fehlgeschlagen: %s", group, ip, e)

    # ------------------------------------------------------------ MQTT
    def mqtt_params(self):
        m = self.cfg["mqtt"]
        if m.get("use_loxberry", True):
            lb = loxberry_mqtt()
            if lb:
                return lb
            log.warning("Keine LoxBerry-MQTT-Zugangsdaten gefunden – nutze Plugin-Einstellungen")
        return {"host": m.get("host") or "localhost", "port": int(m.get("port") or 1883),
                "user": m.get("user") or "", "pass": m.get("pass") or ""}

    def ensure_mqtt(self):
        p = self.mqtt_params()
        sig = (p["host"], p["port"], p["user"], p["pass"], self.topic)
        if self.mqtt and sig == self.mqtt_sig:
            self.update_subscriptions()
            return
        if self.mqtt:
            self.mqtt.publish(self.topic_of(self.mqtt_sig[4], "status"), "offline", retain=True)
            self.mqtt.stop()
        self.mqtt_sig = sig
        self.published = {}
        status = "%s/status" % self.topic
        self.mqtt = MiniMQTT("smashm2-%s-%d" % (socket.gethostname(), os.getpid()),
                             host=p["host"], port=p["port"], user=p["user"], password=p["pass"],
                             will_topic=status, will_payload="offline", will_retain=True,
                             on_message=self.on_mqtt_message, on_connect=self.on_mqtt_connect)
        self.ext_topics = {}
        self.update_subscriptions()
        self.mqtt.start()

    @staticmethod
    def topic_of(base, sub):
        return "%s/%s" % (base, sub)

    def update_subscriptions(self):
        want = {}
        if self.cfg["pv"]["source"] == "mqtt" and self.cfg["pv"]["topic"]:
            want[self.cfg["pv"]["topic"]] = "pv"
        if self.cfg["battery"]["source"] == "mqtt":
            if self.cfg["battery"]["power_topic"]:
                want[self.cfg["battery"]["power_topic"]] = "bat_power"
            if self.cfg["battery"]["soc_topic"]:
                want[self.cfg["battery"]["soc_topic"]] = "bat_soc"
        if want != self.ext_topics:
            self.ext_topics = want
            self.mqtt.unsubscribe_all()
            for t in want:
                self.mqtt.subscribe(t)
            self.ext = {}

    def on_mqtt_connect(self, client):
        client.publish("%s/status" % self.topic, "online", retain=True)
        self.published = {}

    def on_mqtt_message(self, topic, payload):
        key = self.ext_topics.get(topic)
        if key:
            v = to_float(payload)
            if v is not None:
                self.ext[key] = (v, time.time())

    def ext_value(self, key, max_age=None):
        if max_age is None:
            try:
                max_age = max(1.0, min(168.0, float(self.cfg["external"].get("timeout_h", 48)))) * 3600
            except (TypeError, ValueError):
                max_age = 48 * 3600
        v = self.ext.get(key)
        if v and time.time() - v[1] <= max_age:
            return v[0]
        return None

    # ------------------------------------------------------------ Empfang
    def handle_packet(self, data, addr):
        res = speedwire.parse(data)
        if not res:
            if data[:4] == speedwire.SMA_MAGIC:
                return  # anderes Speedwire-Telegramm (z. B. Wechselrichter-Kommunikation)
            self.invalid += 1
            return
        now = time.time()
        self.packets += 1
        self.last_packet = now
        sn = str(res["serial"])
        d = self.devices.get(sn)
        if not d:
            d = {"serial": sn, "susyid": res["susyid"], "name": speedwire.device_name(res["susyid"]),
                 "first_seen": now, "packets": 0, "ip": addr[0]}
            self.devices[sn] = d
            log.log(OK, "Neues Gerät erkannt: %s, Seriennummer %s, IP %s", d["name"], sn, addr[0])
        if d["ip"] != addr[0]:
            log.warning("Gerät %s sendet jetzt von %s (vorher %s)", sn, addr[0], d["ip"])
            d["ip_changed"] = now
        d["ip"] = addr[0]
        d["last_seen"] = now
        d["packets"] += 1
        if res.get("firmware"):
            d["firmware"] = res["firmware"]
        res["ts"] = now
        res["ip"] = addr[0]
        self.meas[sn] = res
        if sn == self.selected_serial():
            self.on_selected_telegram(sn, now)

    def selected_serial(self):
        c = self.cfg
        mode = c.get("detection", "auto")
        pv_sn = str(c["pv"].get("meter_serial") or "") if c["pv"]["source"] == "meter" else ""
        if mode == "serial":
            return str(c.get("serial") or "") or None
        if mode == "ip":
            ip = c.get("ip")
            for sn, d in sorted(self.devices.items(), key=lambda x: x[1]["first_seen"]):
                if d["ip"] == ip:
                    return sn
            return None
        # auto
        if c.get("serial") and str(c["serial"]) in self.devices:
            return str(c["serial"])
        cands = [d for sn, d in self.devices.items() if sn != pv_sn and time.time() - d.get("last_seen", 0) < 30]
        if not cands:
            return None
        cands.sort(key=lambda d: (d["susyid"] != speedwire.SUSY_SHM2, d["first_seen"]))
        return cands[0]["serial"]

    # ------------------------------------------------------------ Berechnung
    def compute(self):
        now = time.time()
        flow = self._calc_flow(now)
        m = self.meas.get(flow["serial"]) if flow["valid"] else None
        if m:
            self.update_daily(m, flow, now)
            flow["today"] = self.today_values(m)
            self.update_history(flow, now)
        self.flow = flow
        return flow

    def _calc_flow(self, now):
        """Berechnet den Energiefluss aus den aktuellen Messwerten (ohne Nebenwirkungen)."""
        sn = self.selected_serial()
        m = self.meas.get(sn) if sn else None
        if m and now - m["ts"] > 10:
            m = None  # veraltet
        flow = {"serial": sn, "valid": bool(m), "ts": m["ts"] if m else None}
        if not m:
            return flow
        t = m["total"]
        gi, ge = t.get("p_import", 0.0), t.get("p_export", 0.0)
        flow["grid"] = {"import": gi, "export": ge, "power": round(gi - ge, 1)}

        pv = None
        pvc = self.cfg["pv"]
        if pvc["source"] == "meter" and pvc.get("meter_serial"):
            pm = self.meas.get(str(pvc["meter_serial"]))
            if pm and now - pm["ts"] < 10:
                key = "p_export" if pvc.get("meter_direction", "export") == "export" else "p_import"
                pv = pm["total"].get(key)
        elif pvc["source"] == "mqtt":
            v = self.ext_value("pv")
            if v is not None:
                pv = max(0.0, v * float(pvc.get("factor") or 1.0))
        bat = soc = None
        if self.cfg["battery"]["source"] == "mqtt":
            bat = self.ext_value("bat_power")
            if bat is not None and self.cfg["battery"].get("power_positive") == "charge":
                bat = -bat
            soc = self.ext_value("bat_soc")
        flow["pv"] = round(pv, 1) if pv is not None else None
        flow["battery"] = round(bat, 1) if bat is not None else None   # + Entladen / - Laden
        flow["soc"] = int(round(max(0.0, min(100.0, soc)))) if soc is not None else None

        house = None
        if pv is not None:
            house = gi - ge + pv + (bat or 0.0)
        elif ge < 1.0:
            house = gi + (bat or 0.0)
        if house is not None:
            house = round(max(0.0, house), 1)
        flow["house"] = house

        aut = selfc = None
        if house is not None:
            # ohne Verbrauch gibt es nichts zu decken -> 100 % (verhindert das Springen auf „–“)
            aut = max(0.0, min(100.0, (house - gi) / house * 100)) if house > 1 else 100.0
        if pv and pv > 1:
            selfc = max(0.0, min(100.0, (pv - ge) / pv * 100))
        flow["autarky"] = round(aut, 1) if aut is not None else None
        flow["selfconsumption"] = round(selfc, 1) if selfc is not None else None
        return flow

    def update_daily(self, m, flow, now):
        today = datetime.now().strftime("%Y-%m-%d")
        t = m["total"]
        if self.daily.get("date") != today or "import" not in self.daily:
            if self.daily.get("date"):
                self.daily["yesterday"] = self.today_values(m, final=True)
            self.daily.update({"date": today, "import": t.get("e_import", 0.0),
                               "export": t.get("e_export", 0.0), "pv_kwh": 0.0, "house_kwh": 0.0})
            pvc = self.cfg["pv"]
            if pvc["source"] == "meter":
                pm = self.meas.get(str(pvc.get("meter_serial")))
                if pm:
                    key = "e_export" if pvc.get("meter_direction", "export") == "export" else "e_import"
                    self.daily["pv_counter"] = pm["total"].get(key)
            self.persist(force=True)
        # Integration (PV aus MQTT, Hausverbrauch)
        if self.last_integ:
            dt = now - self.last_integ
            if 0 < dt <= 10:
                if flow.get("pv") is not None:
                    self.daily["pv_kwh"] = self.daily.get("pv_kwh", 0.0) + flow["pv"] * dt / 3600000.0
                if flow.get("house") is not None:
                    self.daily["house_kwh"] = self.daily.get("house_kwh", 0.0) + flow["house"] * dt / 3600000.0
        self.last_integ = now

    def today_values(self, m, final=False):
        t = m["total"]
        out = {
            "energy_import": round(max(0.0, t.get("e_import", 0.0) - self.daily.get("import", 0.0)), 3),
            "energy_export": round(max(0.0, t.get("e_export", 0.0) - self.daily.get("export", 0.0)), 3),
            "house_energy": round(self.daily.get("house_kwh", 0.0), 3),
        }
        pvc = self.cfg["pv"]
        pv_kwh = None
        if pvc["source"] == "meter" and self.daily.get("pv_counter") is not None:
            pm = self.meas.get(str(pvc.get("meter_serial")))
            if pm:
                key = "e_export" if pvc.get("meter_direction", "export") == "export" else "e_import"
                pv_kwh = pm["total"].get(key, 0.0) - self.daily["pv_counter"]
        elif pvc["source"] != "none":
            pv_kwh = self.daily.get("pv_kwh", 0.0)
        out["pv_energy"] = round(max(0.0, pv_kwh), 3) if pv_kwh is not None else None
        # Tageskennzahlen aus Energien – ruhiger als Momentanwerte
        hk = out["house_energy"]
        out["autarky"] = round(max(0.0, min(100.0, (hk - out["energy_import"]) / hk * 100)), 1) if hk > 0.01 else None
        pk = out["pv_energy"]
        out["selfconsumption"] = (round(max(0.0, min(100.0, (pk - out["energy_export"]) / pk * 100)), 1)
                                  if pk is not None and pk > 0.01 else None)
        if final:
            out["date"] = self.daily.get("date")
        return out

    def update_history(self, flow, now):
        minute = int(now // 60) * 60
        acc = self.min_acc
        if acc and acc["t"] != minute:
            n = acc["n"]

            def avg(k):
                return round(acc[k] / acc["c" + k], 1) if acc["c" + k] else None
            if n:
                self.history.append([acc["t"], avg("g"), avg("p"), avg("h"), avg("b")])
                cutoff = now - 86400
                while self.history and self.history[0][0] < cutoff:
                    self.history.pop(0)
                try:
                    atomic_write_json(os.path.join(self.runtime, "history.json"), self.history)
                except OSError as e:
                    log.warning("history.json: %s", e)
            acc = None
        if not acc:
            acc = {"t": minute, "n": 0}
            for k in "gphb":
                acc[k] = 0.0
                acc["c" + k] = 0
        acc["n"] += 1
        for k, v in (("g", flow["grid"]["power"]), ("p", flow.get("pv")),
                     ("h", flow.get("house")), ("b", flow.get("battery"))):
            if v is not None:
                acc[k] += v
                acc["c" + k] += 1
        self.min_acc = acc

    def persist(self, force=False):
        if not force and time.time() - self.last_persist < 600:
            return
        self.last_persist = time.time()
        try:
            atomic_write_json(os.path.join(self.datadir, "daily.json"), self.daily)
            atomic_write_json(os.path.join(self.datadir, "history.json"), self.history)
        except OSError as e:
            log.warning("Persistieren fehlgeschlagen: %s", e)

    # ------------------------------------------------------------ Veröffentlichen
    def build_topics(self, flow=None):
        flow = flow if flow is not None else self.flow
        sn = flow.get("serial")
        m = self.meas.get(sn) if sn else None
        if not flow.get("valid") or not m:
            return {}
        pc = self.cfg["publish"]
        b = self.topic
        d = self.devices.get(sn, {})
        out = {
            b + "/info/serial": sn,
            b + "/info/susyid": m["susyid"],
            b + "/info/device": d.get("name", ""),
            b + "/info/firmware": d.get("firmware") or "",
            b + "/info/ip": m["ip"],
        }
        t = m["total"]
        names = {"power": "power", "p_import": "power_import", "p_export": "power_export",
                 "e_import": "energy_import", "e_export": "energy_export", "cosphi": "cosphi",
                 "frequency": "frequency"}
        ext_names = {"q_import": "reactive_import", "q_export": "reactive_export",
                     "s_import": "apparent_import", "s_export": "apparent_export",
                     "eq_import": "reactive_energy_import", "eq_export": "reactive_energy_export",
                     "es_import": "apparent_energy_import", "es_export": "apparent_energy_export"}
        for k, n in names.items():
            if k in t:
                out["%s/grid/%s" % (b, n)] = t[k]
        if pc.get("extended"):
            for k, n in ext_names.items():
                if k in t:
                    out["%s/grid/%s" % (b, n)] = t[k]
        if pc.get("phases", True):
            ph_names = {"power": "power", "p_import": "power_import", "p_export": "power_export",
                        "current": "current", "voltage": "voltage", "cosphi": "cosphi"}
            for ph in ("L1", "L2", "L3"):
                r = m[ph]
                for k, n in ph_names.items():
                    if k in r:
                        out["%s/%s/%s" % (b, ph, n)] = r[k]
                if pc.get("extended"):
                    for k, n in dict(ext_names, e_import="energy_import", e_export="energy_export").items():
                        if k in r:
                            out["%s/%s/%s" % (b, ph, n)] = r[k]
        td = flow.get("today") or {}
        for k, v in td.items():
            if v is not None and k != "date":
                out["%s/today/%s" % (b, k)] = v
        if flow.get("pv") is not None:
            out[b + "/pv/power"] = flow["pv"]
        if flow.get("battery") is not None:
            out[b + "/battery/power"] = flow["battery"]
            out[b + "/battery/charge"] = round(max(0.0, -flow["battery"]), 1)
            out[b + "/battery/discharge"] = round(max(0.0, flow["battery"]), 1)
        if flow.get("soc") is not None:
            out[b + "/battery/soc"] = flow["soc"]
        if flow.get("house") is not None:
            out[b + "/house/power"] = flow["house"]
        if flow.get("autarky") is not None:
            out[b + "/kpi/autarky"] = flow["autarky"]
        if flow.get("selfconsumption") is not None:
            out[b + "/kpi/selfconsumption"] = flow["selfconsumption"]
        return out

    # Messgrößen, die bei der Drosselung gemittelt werden (alle übrigen: letzter Wert)
    AVG_LEAVES = {"power", "power_import", "power_export", "reactive_import", "reactive_export",
                  "apparent_import", "apparent_export", "current", "voltage", "cosphi", "frequency",
                  "charge", "discharge"}
    AVG_3DEC = {"current", "cosphi", "frequency"}

    @property
    def throttle(self):
        try:
            return max(2, min(10, int(self.cfg["publish"].get("throttle") or 5)))
        except (TypeError, ValueError):
            return 5

    def on_selected_telegram(self, sn, now):
        """Jedes Telegramm des Home Managers wird gesammelt; jedes x-te wird (gemittelt) gesendet."""
        if sn != self.acc_serial:
            self.acc, self.acc_serial = [], sn
        flow = self._calc_flow(now)
        if not flow.get("valid"):
            return
        m = self.meas.get(sn)
        if "import" in self.daily:
            flow["today"] = self.today_values(m)
        topics = self.build_topics(flow)
        if not topics:
            return
        self.acc.append(topics)
        if len(self.acc) >= self.throttle:
            agg = self.aggregate(self.acc)
            self.acc = []
            self.publish_topics(agg, now)

    def aggregate(self, samples):
        out = {}
        keys = []
        for smp in samples:
            for k in smp:
                if k not in out:
                    keys.append(k)
                    out[k] = None
        for k in keys:
            vals = [smp[k] for smp in samples if k in smp]
            leaf = k.rsplit("/", 1)[-1]
            if leaf in self.AVG_LEAVES and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals):
                mean = sum(vals) / len(vals)
                out[k] = round(mean, 3 if leaf in self.AVG_3DEC else 1)
            else:
                out[k] = vals[-1]
        # Kennzahlen aus den gemittelten Leistungen neu berechnen
        b = self.topic
        gi = out.get(b + "/grid/power_import")
        ge = out.get(b + "/grid/power_export")
        house = out.get(b + "/house/power")
        pv = out.get(b + "/pv/power")
        if b + "/kpi/autarky" in out and house and gi is not None:
            out[b + "/kpi/autarky"] = round(max(0.0, min(100.0, (house - gi) / house * 100)), 1)
        if b + "/kpi/selfconsumption" in out and pv and ge is not None:
            out[b + "/kpi/selfconsumption"] = round(max(0.0, min(100.0, (pv - ge) / pv * 100)), 1)
        return out

    def publish_topics(self, topics, now):
        self.last_pub = now
        self.last_topics = topics
        if not self.cfg.get("enabled", True) or not self.mqtt or not self.mqtt.connected:
            return
        retain = bool(self.cfg["mqtt"].get("retain", True))
        full = now - self.last_full_pub > 300 or not self.cfg["publish"].get("only_changed", True)
        if full:
            self.last_full_pub = now
        for tp, v in topics.items():
            s = fmt(v)
            if not full and self.published.get(tp) == s:
                continue
            if self.mqtt.publish(tp, s, retain=retain):
                self.published[tp] = s
        # Zeitstempel höchstens 1x pro Minute (sonst geht er bei jedem Senden an den Miniserver)
        if full or now - self.last_lastupdate >= 60:
            if self.mqtt.publish(self.topic + "/info/lastupdate", str(int(now)), retain=retain):
                self.last_lastupdate = now
        if self.cfg["publish"].get("json"):
            js = {k[len(self.topic) + 1:]: v for k, v in topics.items()}
            self.mqtt.publish(self.topic + "/json", json.dumps(js, separators=(",", ":")), retain=False)

    # ------------------------------------------------------------ Status
    def write_state(self):
        now = time.time()
        sn = self.flow.get("serial")
        m = self.meas.get(sn) if sn else None
        warnings = []
        if not self.devices:
            warnings.append("no_devices")
        elif not self.flow.get("valid"):
            warnings.append("no_selected")
        if sn and self.devices.get(sn, {}).get("ip_changed", 0) > now - 3600:
            warnings.append("ip_changed")
        if self.cfg["pv"]["source"] != "none" and self.flow.get("valid") and self.flow.get("pv") is None:
            warnings.append("pv_missing")
        if self.cfg["battery"]["source"] != "none" and self.flow.get("valid") and self.flow.get("battery") is None:
            warnings.append("battery_missing")
        devs = []
        for d in sorted(self.devices.values(), key=lambda x: x["first_seen"]):
            dd = dict(d)
            dd["age"] = round(now - d.get("last_seen", now), 1)
            dd["selected"] = d["serial"] == sn
            dd["is_pv_meter"] = (self.cfg["pv"]["source"] == "meter"
                                 and d["serial"] == str(self.cfg["pv"].get("meter_serial")))
            devs.append(dd)
        st = {
            "ts": now,
            "version": VERSION,
            "daemon": {"pid": os.getpid(), "started": self.started},
            "listen": {"group": self.cfg["multicast_group"], "port": self.cfg["port"],
                       "interfaces": sorted(self.joined), "packets": self.packets,
                       "invalid": self.invalid, "last_packet": self.last_packet},
            "mqtt": {"connected": bool(self.mqtt and self.mqtt.connected),
                     "host": self.mqtt.host if self.mqtt else None,
                     "port": self.mqtt.port if self.mqtt else None,
                     "error": self.mqtt.last_error if self.mqtt else "",
                     "published": self.mqtt.published if self.mqtt else 0,
                     "topic": self.topic},
            "devices": devs,
            "flow": self.flow,
            "meter": {k: m[k] for k in ("total", "L1", "L2", "L3", "susyid", "ip", "ticker")} if m else None,
            "topics": self.last_topics,
            "publish": {"throttle": self.throttle, "collected": len(self.acc), "last": self.last_pub},
            "warnings": warnings,
            "visu": {"max_power": self.cfg["visu"].get("max_power", 10000)},
            "config": {"pv": self.cfg["pv"]["source"], "battery": self.cfg["battery"]["source"],
                       "detection": self.cfg["detection"]},
        }
        try:
            atomic_write_json(os.path.join(self.runtime, "state.json"), st)
        except OSError as e:
            log.warning("state.json: %s", e)

    # ------------------------------------------------------------ Hauptschleife
    def run(self):
        self.load_config(force=True)
        self.open_socket()
        self.ensure_mqtt()
        last_tick = 0
        last_cfg_check = 0
        while not self.stop_ev.is_set():
            try:
                data, addr = self.sock.recvfrom(2048)
                self.handle_packet(data, addr)
            except socket.timeout:
                pass
            except OSError as e:
                log.error("Socket-Fehler: %s – öffne neu", e)
                time.sleep(2)
                self.open_socket()
            now = time.time()
            if now - last_cfg_check >= 2:
                last_cfg_check = now
                if now - self.last_loglevel_check > 30:
                    self.last_loglevel_check = now
                    apply_loglevel(loxberry_loglevel())
                old = (self.cfg["port"], self.cfg["multicast_group"], self.cfg["interface"])
                if self.load_config():
                    if old != (self.cfg["port"], self.cfg["multicast_group"], self.cfg["interface"]):
                        self.open_socket()
                    self.ensure_mqtt()
            if now - last_tick >= 1:
                last_tick = now
                self.compute()
                self.write_state()
                self.persist()
                # neue Schnittstellen beitreten / bei Funkstille Socket erneuern
                if now - self.last_join_check > 60:
                    if self.last_packet and now - self.last_packet > 120:
                        log.warning("Seit %d s keine Telegramme – Multicast-Beitritt wird erneuert",
                                    now - self.last_packet)
                        self.open_socket()
                        self.last_packet = now
                    else:
                        self.join_groups()
        self.shutdown()

    def shutdown(self):
        log.info("Beende smashm2")
        self.persist(force=True)
        if self.mqtt:
            self.mqtt.publish(self.topic + "/status", "offline", retain=True)
            time.sleep(0.2)
            self.mqtt.stop()
        self.close_socket()


def main():
    ap = argparse.ArgumentParser(description="SMA Sunny Home Manager 2.0 -> MQTT")
    ap.add_argument("--config", default=os.path.join(LBPCONFIG, "smashm2.json"))
    ap.add_argument("--runtime", default="/dev/shm/smashm2")
    ap.add_argument("--data", default=LBPDATA)
    ap.add_argument("--log", default=os.path.join(LBPLOG, "daemon.log"))
    ap.add_argument("--foreground", action="store_true", help="zusätzlich auf stdout loggen")
    args = ap.parse_args()

    os.makedirs(args.runtime, exist_ok=True)
    root = logging.getLogger()
    apply_loglevel(loxberry_loglevel())
    lbh = None
    try:
        os.makedirs(os.path.dirname(os.path.abspath(args.log)), exist_ok=True)
        lbh = LoxBerryLogHandler(args.log)
        root.addHandler(lbh)
        # Pfad der aktuellen Logdatei für die Weboberfläche ablegen
        with open(os.path.join(args.runtime, "logfile"), "w") as f:
            f.write(os.path.abspath(args.log))
    except OSError as e:
        print("Logdatei nicht beschreibbar: %s" % e, file=sys.stderr)
    if args.foreground or not root.handlers:
        sh = logging.StreamHandler(sys.stdout)
        sh.setFormatter(logging.Formatter("%(asctime)s <%(levelname)s> %(message)s", "%H:%M:%S"))
        root.addHandler(sh)

    # Einzelinstanz sicherstellen
    pidfile = os.path.join(args.runtime, "smashm2.pid")
    pf = open(pidfile, "a+")
    try:
        fcntl.flock(pf, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log.error("smashm2 läuft bereits")
        sys.exit(1)
    pf.seek(0)
    pf.truncate()
    pf.write(str(os.getpid()))
    pf.flush()

    d = Daemon(args)

    def _sig(_s, _f):
        d.stop_ev.set()
    signal.signal(signal.SIGTERM, _sig)
    signal.signal(signal.SIGINT, _sig)
    log.log(OK, "smashm2 %s gestartet (PID %d)" % (VERSION, os.getpid()))
    try:
        d.run()
    except Exception:
        log.critical("Unerwarteter Fehler – Daemon beendet", exc_info=True)
        raise
    finally:
        try:
            os.unlink(pidfile)
        except OSError:
            pass
        if lbh:
            lbh.end()


if __name__ == "__main__":
    main()
