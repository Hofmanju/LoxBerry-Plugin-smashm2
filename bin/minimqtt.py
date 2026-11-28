# -*- coding: utf-8 -*-
"""
Schlanker MQTT-3.1.1-Client (nur Python-Standardbibliothek).

Unterstützt: CONNECT (User/Passwort, Last Will), PUBLISH QoS 0 (+retain),
SUBSCRIBE QoS 0, PINGREQ, automatisches Wiederverbinden.
Bewusst ohne externe Abhängigkeit (kein paho-mqtt nötig).
"""

import socket
import struct
import threading
import time
import logging

log = logging.getLogger("smashm2.mqtt")


def _enc_str(s):
    b = s.encode("utf-8") if isinstance(s, str) else s
    return struct.pack(">H", len(b)) + b


def _enc_len(n):
    out = bytearray()
    while True:
        byte = n % 128
        n //= 128
        if n > 0:
            byte |= 0x80
        out.append(byte)
        if n == 0:
            return bytes(out)


class MiniMQTT:
    def __init__(self, client_id, host="localhost", port=1883, user=None, password=None,
                 keepalive=30, will_topic=None, will_payload=None, will_retain=True,
                 on_message=None, on_connect=None):
        self.client_id = client_id
        self.host, self.port = host, int(port)
        self.user, self.password = user or None, password or None
        self.keepalive = keepalive
        self.will = (will_topic, will_payload, will_retain) if will_topic else None
        self.on_message = on_message
        self.on_connect = on_connect
        self.subscriptions = set()
        self.sock = None
        self.connected = False
        self.last_error = ""
        self.published = 0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._last_tx = 0
        self._pkt_id = 0

    # ------------------------------------------------------------ public
    def start(self):
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="mqtt", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        with self._lock:
            if self.sock and self.connected:
                try:
                    self.sock.sendall(b"\xe0\x00")  # DISCONNECT
                except OSError:
                    pass
            self._close()
        if self._thread:
            self._thread.join(timeout=3)

    def publish(self, topic, payload, retain=False):
        if not self.connected:
            return False
        if not isinstance(payload, (bytes, bytearray)):
            payload = str(payload).encode("utf-8")
        var = _enc_str(topic)
        hdr = 0x30 | (0x01 if retain else 0)
        pkt = bytes([hdr]) + _enc_len(len(var) + len(payload)) + var + payload
        return self._send(pkt, count=True)

    def subscribe(self, topic):
        if not topic:
            return
        self.subscriptions.add(topic)
        if self.connected:
            self._send_subscribe([topic])

    def unsubscribe_all(self):
        self.subscriptions = set()

    # ------------------------------------------------------------ intern
    def _next_id(self):
        self._pkt_id = (self._pkt_id % 65535) + 1
        return self._pkt_id

    def _send(self, pkt, count=False):
        with self._lock:
            if not self.sock:
                return False
            try:
                self.sock.sendall(pkt)
                self._last_tx = time.time()
                if count:
                    self.published += 1
                return True
            except OSError as e:
                self.last_error = "Senden fehlgeschlagen: %s" % e
                self._close()
                return False

    def _send_subscribe(self, topics):
        payload = b"".join(_enc_str(t) + b"\x00" for t in topics)
        var = struct.pack(">H", self._next_id())
        pkt = b"\x82" + _enc_len(len(var) + len(payload)) + var + payload
        self._send(pkt)

    def _close(self):
        self.connected = False
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None

    def _recv_exact(self, n, allow_timeout=False):
        buf = b""
        waited = 0
        while len(buf) < n:
            try:
                chunk = self.sock.recv(n - len(buf))
            except socket.timeout:
                if allow_timeout and not buf:
                    raise
                waited += 1
                if waited > 15:
                    raise ConnectionError("Zeitüberschreitung beim Lesen")
                continue
            if not chunk:
                raise ConnectionError("Verbindung vom Broker geschlossen")
            buf += chunk
        return buf

    def _read_packet(self):
        h = self._recv_exact(1, allow_timeout=True)[0]
        mult, length = 1, 0
        for _ in range(4):
            b = self._recv_exact(1)[0]
            length += (b & 0x7F) * mult
            if not b & 0x80:
                break
            mult *= 128
        body = self._recv_exact(length) if length else b""
        return h, body

    def _connect(self):
        s = socket.create_connection((self.host, self.port), timeout=10)
        flags = 0x02  # clean session
        payload = _enc_str(self.client_id)
        if self.will:
            t, p, r = self.will
            flags |= 0x04 | (0x20 if r else 0)
            payload += _enc_str(t) + _enc_str(p)
        if self.user:
            flags |= 0x80
            payload += _enc_str(self.user)
            if self.password:
                flags |= 0x40
                payload += _enc_str(self.password)
        var = _enc_str("MQTT") + bytes([4, flags]) + struct.pack(">H", self.keepalive)
        s.sendall(b"\x10" + _enc_len(len(var) + len(payload)) + var + payload)
        self.sock = s
        h, body = self._read_packet()
        if h >> 4 != 2 or len(body) < 2:
            raise ConnectionError("Ungültige CONNACK-Antwort")
        rc = body[1]
        if rc != 0:
            reasons = {1: "Protokollversion abgelehnt", 2: "Client-ID abgelehnt",
                       3: "Broker nicht verfügbar", 4: "Benutzername/Passwort falsch",
                       5: "nicht autorisiert"}
            raise ConnectionError("Broker lehnt ab: %s" % reasons.get(rc, rc))
        s.settimeout(1.0)
        self.connected = True
        self._last_tx = time.time()
        self.last_error = ""
        log.log(25, "MQTT verbunden mit %s:%s", self.host, self.port)
        if self.subscriptions:
            self._send_subscribe(sorted(self.subscriptions))
        if self.on_connect:
            try:
                self.on_connect(self)
            except Exception as e:  # pragma: no cover
                log.warning("on_connect-Fehler: %s", e)

    def _run(self):
        backoff = 2
        while not self._stop.is_set():
            if not self.connected:
                try:
                    self._connect()
                    backoff = 2
                except Exception as e:
                    self.last_error = str(e)
                    log.warning("MQTT-Verbindung zu %s:%s fehlgeschlagen: %s", self.host, self.port, e)
                    with self._lock:
                        self._close()
                    self._stop.wait(backoff)
                    backoff = min(backoff * 2, 60)
                    continue
            try:
                if time.time() - self._last_tx > self.keepalive / 2:
                    self._send(b"\xc0\x00")  # PINGREQ
                try:
                    h, body = self._read_packet()
                except socket.timeout:
                    continue
                ptype = h >> 4
                if ptype == 3 and self.on_message:  # PUBLISH
                    tl = struct.unpack_from(">H", body, 0)[0]
                    topic = body[2:2 + tl].decode("utf-8", "replace")
                    off = 2 + tl
                    if (h >> 1) & 0x03:  # QoS>0 -> Packet-ID überspringen
                        off += 2
                    try:
                        self.on_message(topic, body[off:])
                    except Exception as e:  # pragma: no cover
                        log.warning("on_message-Fehler: %s", e)
            except Exception as e:
                if not self._stop.is_set():
                    self.last_error = str(e)
                    log.warning("MQTT-Verbindung unterbrochen: %s", e)
                with self._lock:
                    self._close()
