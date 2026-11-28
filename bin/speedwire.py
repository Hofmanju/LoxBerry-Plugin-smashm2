# -*- coding: utf-8 -*-
"""
SMA Speedwire / EMETER-Protokoll (SMA-EM Protocol 2, Protokoll-ID 0x6069)

Der Sunny Home Manager 2.0 (HM-20) und der SMA Energy Meter senden ihre
Messwerte ca. 1x pro Sekunde als UDP-Multicast an 239.12.255.254:9522
(optional zusätzlich per Unicast an bis zu 4 im Sunny Portal eingetragene IPs).

Telegrammaufbau (Big Endian):
  0   4  "SMA\\0"
  4   2  Länge (4)        6  2  Tag 0x02A0      8  4  Gruppe (1)
  12  2  Datenlänge       14 2  Tag 0x0010 (SMA Net 2)
  16  2  Protokoll-ID 0x6069
  18  2  SUSy-ID          20 4  Seriennummer    24 4  Ticker (ms)
  28  ... OBIS-Datensätze: 4 Byte Kennung (B, C, D, E) + Wert
          D=4 -> Momentanwert, 4 Byte | D=8 -> Zählerstand, 8 Byte
          B=0x90 -> Softwareversion (4 Byte)
  Ende: Tag 0x0000, Länge 0

Einheiten: Leistung 0,1 W/var/VA, Zähler Ws, Strom mA, Spannung mV,
cos phi 0,001, Frequenz 0,001 Hz.
"""

import struct

SMA_MAGIC = b"SMA\x00"
TAG_NET2 = 0x0010
PROTO_EMETER = 0x6069

SUSY_NAMES = {
    270: "SMA Energy Meter 1.0",
    349: "SMA Energy Meter 2.0",
    372: "Sunny Home Manager 2.0",
}
SUSY_SHM2 = 372

# Messgrößen-Index C (bezogen auf Summe; Phasen: +20 / +40 / +60)
MEAS = {
    1: "p_import",      # Wirkleistung Bezug
    2: "p_export",      # Wirkleistung Einspeisung
    3: "q_import",      # Blindleistung Bezug
    4: "q_export",      # Blindleistung Einspeisung
    9: "s_import",      # Scheinleistung Bezug
    10: "s_export",     # Scheinleistung Einspeisung
    11: "current",      # Strom (nur Phasen)
    12: "voltage",      # Spannung (nur Phasen)
    13: "cosphi",       # Leistungsfaktor
    14: "frequency",    # Netzfrequenz (nur Summe, nur SHM 2.0)
}
COUNTER_NAMES = {
    1: "e_import", 2: "e_export", 3: "eq_import", 4: "eq_export",
    9: "es_import", 10: "es_export",
}
PHASES = {0: "total", 20: "L1", 40: "L2", 60: "L3"}


def _scale_actual(meas, raw):
    if meas in (1, 2, 3, 4, 9, 10):
        return round(raw / 10.0, 1)          # W / var / VA
    if meas == 11:
        return round(raw / 1000.0, 3)        # A
    if meas == 12:
        return round(raw / 1000.0, 1)        # V
    if meas == 13:
        return round(raw / 1000.0, 3)        # cos phi
    if meas == 14:
        return round(raw / 1000.0, 3)        # Hz
    return raw


def parse(packet):
    """Parst ein Speedwire-Telegramm.

    Rückgabe: dict mit susyid, serial, ticker, firmware, total, L1, L2, L3
    oder None, wenn es kein gültiges Energiezähler-Telegramm ist.
    """
    if len(packet) < 28 or packet[:4] != SMA_MAGIC:
        return None
    pos = 4
    data = None
    n = len(packet)
    # Tag-Kette durchlaufen und den SMA-Net-2-Block suchen
    while pos + 4 <= n:
        length, tag = struct.unpack_from(">HH", packet, pos)
        if length == 0 and tag == 0:
            break
        if tag == TAG_NET2:
            data = packet[pos + 4: pos + 4 + length]
            break
        pos += 4 + length
    if data is None or len(data) < 12:
        return None
    proto, susy, serial, ticker = struct.unpack_from(">HHII", data, 0)
    if proto != PROTO_EMETER:
        return None
    if serial == 0 or serial == 0xFFFFFFFF:
        return None

    out = {"susyid": susy, "serial": serial, "ticker": ticker,
           "firmware": None, "total": {}, "L1": {}, "L2": {}, "L3": {}}
    i = 12
    dl = len(data)
    records = 0
    while i + 4 <= dl:
        b, c, d, e = data[i], data[i + 1], data[i + 2], data[i + 3]
        i += 4
        if b == 0 and c == 0 and d == 0 and e == 0:
            break
        if b == 0x90:  # Softwareversion
            if i + 4 > dl:
                break
            v = data[i:i + 4]
            rev = chr(v[3]) if 32 <= v[3] < 127 else str(v[3])
            out["firmware"] = "%d.%d.%d.%s" % (v[0], v[1], v[2], rev)
            i += 4
            continue
        if d == 4:
            if i + 4 > dl:
                break
            raw = struct.unpack_from(">I", data, i)[0]
            i += 4
            counter = False
        elif d == 8:
            if i + 8 > dl:
                break
            raw = struct.unpack_from(">Q", data, i)[0]
            i += 8
            counter = True
        else:
            break  # unbekannter Typ -> Rest nicht interpretierbar
        base = (c // 20) * 20 if c > 20 else 0
        meas = c - base
        phase = PHASES.get(base)
        if phase is None:
            continue
        if counter:
            name = COUNTER_NAMES.get(meas)
            if name:
                out[phase][name] = round(raw / 3600000.0, 4)  # Ws -> kWh
        else:
            name = MEAS.get(meas)
            if name:
                out[phase][name] = _scale_actual(meas, raw)
        records += 1
    if records == 0:
        return None
    # abgeleitete Werte
    for ph in ("total", "L1", "L2", "L3"):
        r = out[ph]
        if "p_import" in r and "p_export" in r:
            r["power"] = round(r["p_import"] - r["p_export"], 1)
    return out


def device_name(susy):
    return SUSY_NAMES.get(susy, "Speedwire-Zähler (SUSy %d)" % susy)


# ---------------------------------------------------------------------------
# Telegramm-Erzeugung (nur für Tests / Simulator)
# ---------------------------------------------------------------------------
def build(serial, susy=SUSY_SHM2, ticker=0, values=None, firmware=(2, 13, 6, ord("R"))):
    """Erzeugt ein Telegramm im Format des SHM 2.0. values: {phase: {name: wert}}"""
    values = values or {}
    inv_meas = {v: k for k, v in MEAS.items()}
    inv_cnt = {v: k for k, v in COUNTER_NAMES.items()}
    base_of = {"total": 0, "L1": 20, "L2": 40, "L3": 60}
    body = struct.pack(">HHII", PROTO_EMETER, susy, serial, ticker & 0xFFFFFFFF)
    for ph in ("total", "L1", "L2", "L3"):
        vals = values.get(ph, {})
        for name, val in vals.items():
            if name in inv_meas:
                m = inv_meas[name]
                if m in (1, 2, 3, 4, 9, 10):
                    raw = int(round(val * 10))
                else:
                    raw = int(round(val * 1000))
                body += bytes([0, base_of[ph] + m, 4, 0]) + struct.pack(">I", max(0, raw))
            elif name in inv_cnt:
                m = inv_cnt[name]
                body += bytes([0, base_of[ph] + m, 8, 0]) + struct.pack(">Q", int(val * 3600000))
    body += bytes([0x90, 0, 0, 0]) + bytes(firmware)
    body += b"\x00\x00\x00\x00"
    pkt = SMA_MAGIC + struct.pack(">HHI", 4, 0x02A0, 1)
    pkt += struct.pack(">HH", len(body), TAG_NET2) + body
    pkt += struct.pack(">HH", 0, 0)
    return pkt
