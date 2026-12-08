/* smashm2 – Weboberfläche & Energiefluss-Visualisierung (ohne externe Bibliotheken) */
(function () {
  'use strict';
  var NS = 'http://www.w3.org/2000/svg';
  var C = { pv: '#f7b928', imp: '#f26464', exp: '#2fcf7a', bat: '#35c6e8', house: '#8b93ff' };

  // ------------------------------------------------------------------ Helfer
  function el(tag, attrs, parent) {
    var e = document.createElementNS(NS, tag);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  function h(tag, cls, html) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (html != null) e.innerHTML = html;
    return e;
  }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function num(v, d) {
    if (v == null || isNaN(v)) return '–';
    return Number(v).toLocaleString('de-DE', { minimumFractionDigits: d, maximumFractionDigits: d });
  }
  function fmtW(w) {
    if (w == null || isNaN(w)) return '–';
    return Math.abs(w) >= 1000 ? num(w / 1000, 2) + ' kW' : num(Math.round(w), 0) + ' W';
  }
  // Abweichung Browser-Uhr ↔ LoxBerry-Uhr (s); wird bei jeder Statusabfrage nachgeführt
  var clockSkew = 0;
  function serverNow() { return Date.now() / 1000 - clockSkew; }
  function ago(ts) {
    if (!ts) return 'nie';
    var s = Math.max(0, serverNow() - ts);
    if (s < 2) return 'gerade eben';
    if (s < 90) return 'vor ' + Math.round(s) + ' s';
    if (s < 5400) return 'vor ' + Math.round(s / 60) + ' min';
    return 'vor ' + Math.round(s / 3600) + ' h';
  }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }

  var WARN = {
    no_devices: 'Noch kein Speedwire-Telegramm empfangen. Liegen LoxBerry und Home Manager im selben Netz/VLAN? ' +
      'Blockiert der Switch/Router Multicast (IGMP-Snooping)? Alternativ im Sunny Portal beim Home Manager die IP des LoxBerry als Unicast-Ziel eintragen.',
    no_selected: 'Es wurden Geräte gefunden, aber vom gewählten Gerät kommen keine aktuellen Daten. Bitte unter „Geräte“ bzw. „Einstellungen“ prüfen.',
    ip_changed: 'Der Home Manager sendet seit kurzem von einer anderen IP-Adresse. Falls unerwartet: Netzwerk prüfen.',
    pv_missing: 'PV-Quelle ist konfiguriert, liefert aber keine aktuellen Werte.',
    battery_missing: 'Batterie-Quelle ist konfiguriert, liefert aber keine aktuellen Werte.'
  };

  // ------------------------------------------------------------------ Statusleiste
  function renderStatus(box, st, stale) {
    var dev = null;
    (st.devices || []).forEach(function (d) { if (d.selected) dev = d; });
    var ok = st.flow && st.flow.valid && !stale;
    var parts = [];
    parts.push('<span><span class="shm-dot ' + (ok ? 'ok' : (stale ? 'err' : 'warn')) + '"></span><b>' +
      esc(dev ? dev.name : 'Kein Gerät') + '</b></span>');
    if (dev) {
      if (dev.serial) parts.push('<span>SN <b>' + esc(dev.serial) + '</b></span>');
      if (dev.ip) parts.push('<span>IP <b>' + esc(dev.ip) + '</b></span>');
      if (dev.firmware) parts.push('<span>FW <b>' + esc(dev.firmware) + '</b></span>');
    }
    parts.push('<span class="sp"></span>');
    var mq = st.mqtt || {};
    parts.push('<span><span class="shm-dot ' + (mq.connected ? 'ok' : 'err') + '"></span>MQTT ' +
      (mq.connected ? 'verbunden' : 'getrennt') + (mq.topic ? ' · <b>' + esc(mq.topic) + '/#</b>' : '') + '</span>');
    parts.push('<span>Aktualisiert ' + esc(ago(st.flow && st.flow.ts)) + '</span>');
    box.innerHTML = parts.join('');
  }

  function renderWarnings(box, st, stale) {
    var html = '';
    if (stale) html += '<div class="shm-msg err">Der Hintergrunddienst liefert keine Daten. Läuft er? ' +
      '(Einstellungen → Dienst neu starten, Log prüfen)</div>';
    (st.warnings || []).forEach(function (w) { if (WARN[w]) html += '<div class="shm-msg">' + esc(WARN[w]) + '</div>'; });
    if (st.mqtt && !st.mqtt.connected && st.mqtt.error)
      html += '<div class="shm-msg err">MQTT: ' + esc(st.mqtt.error) + '</div>';
    box.innerHTML = html;
  }

  // ------------------------------------------------------------------ Energiefluss
  function FlowView(container) {
    var W = 640, H = 470, R = 52;
    var N = { pv: [320, 80], grid: [110, 235], house: [530, 235], bat: [320, 390] };
    var svg = el('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': 'Energiefluss' }, container);
    var defs = el('defs', {}, svg);
    var f = el('filter', { id: 'shmGlow', x: '-50%', y: '-50%', width: '200%', height: '200%' }, defs);
    el('feGaussianBlur', { stdDeviation: '3', result: 'b' }, f);
    var m = el('feMerge', {}, f); el('feMergeNode', { in: 'b' }, m); el('feMergeNode', { in: 'SourceGraphic' }, m);

    var P = {
      pv_house: 'M340 ' + (80 + R + 2) + ' Q340 215 ' + (530 - R - 2) + ' 215',
      pv_grid: 'M300 ' + (80 + R + 2) + ' Q300 215 ' + (110 + R + 2) + ' 215',
      pv_bat: 'M320 ' + (80 + R + 2) + ' L320 ' + (390 - R - 2),
      grid_house: 'M' + (110 + R + 2) + ' 235 L' + (530 - R - 2) + ' 235',
      bat_house: 'M340 ' + (390 - R - 2) + ' Q340 255 ' + (530 - R - 2) + ' 255',
      grid_bat: 'M' + (110 + R + 2) + ' 255 Q300 255 300 ' + (390 - R - 2)
    };
    var gLines = el('g', {}, svg), gDots = el('g', { filter: 'url(#shmGlow)' }, svg), gNodes = el('g', {}, svg);
    var flows = {};
    Object.keys(P).forEach(function (k) {
      el('path', { d: P[k], class: 'track' }, gLines);
      var line = el('path', { d: P[k], class: 'line' }, gLines);
      flows[k] = { line: line, len: line.getTotalLength ? line.getTotalLength() : 200, p: 0, dir: 1, color: '#fff', dots: [], t: 0 };
    });

    function icon(g, kind, x, y, color) {
      var ig = el('g', { transform: 'translate(' + x + ',' + y + ')', class: 'icon', stroke: color }, g);
      if (kind === 'pv') {
        el('circle', { cx: 0, cy: 0, r: 5.5 }, ig);
        for (var i = 0; i < 8; i++) {
          var a = i * Math.PI / 4;
          el('line', { x1: Math.cos(a) * 9, y1: Math.sin(a) * 9, x2: Math.cos(a) * 12.5, y2: Math.sin(a) * 12.5 }, ig);
        }
      } else if (kind === 'grid') {
        el('path', { d: 'M-8 12 L-2.5 -11 H2.5 L8 12 M-11 -5 H11 M-7 3 H7 M-4.5 -5 L4.5 3 M4.5 -5 L-4.5 3' }, ig);
      } else if (kind === 'house') {
        el('path', { d: 'M-12 1 L0 -10 L12 1 M-8.5 -2 V11 H8.5 V-2 M-3 11 V4 H3 V11' }, ig);
      } else if (kind === 'bat') {
        el('rect', { x: -7.5, y: -10, width: 15, height: 22, rx: 2.5 }, ig);
        el('path', { d: 'M-3 -13 H3' }, ig);
        ig.fillRect = el('rect', { x: -4.5, y: 9, width: 9, height: 0, rx: 1, fill: color, stroke: 'none' }, ig);
      }
      return ig;
    }

    function node(key, label, color, labelAbove) {
      var x = N[key][0], y = N[key][1];
      var g = el('g', {}, gNodes);
      var circ = 2 * Math.PI * (R + 7);
      el('circle', { cx: x, cy: y, r: R + 7, class: 'ringbg' }, g);
      var rings = [];
      for (var i = 0; i < 3; i++) {
        rings.push(el('circle', {
          cx: x, cy: y, r: R + 7, class: 'ring', stroke: color, 'stroke-dasharray': '0 ' + circ,
          transform: 'rotate(-90 ' + x + ' ' + y + ')'
        }, g));
      }
      el('circle', { cx: x, cy: y, r: R, class: 'nodebg' }, g);
      var ic = icon(g, key, x, y - 20, color);
      var val = el('text', { x: x, y: y + 9, 'text-anchor': 'middle', class: 'val' }, g);
      var sub = el('text', { x: x, y: y + 27, 'text-anchor': 'middle', class: 'sub' }, g);
      var lbl = el('text', { x: x, y: labelAbove ? y - R - 18 : y + R + 26, 'text-anchor': 'middle', class: 'lbl' }, g);
      lbl.textContent = label;
      return { g: g, rings: rings, circ: circ, val: val, sub: sub, icon: ic, color: color };
    }
    var nodes = {
      pv: node('pv', 'PHOTOVOLTAIK', C.pv, true),
      grid: node('grid', 'NETZ', C.imp, false),
      house: node('house', 'HAUS', C.house, false),
      bat: node('bat', 'BATTERIE', C.bat, false)
    };

    function setRing(n, segs) {
      var off = 0;
      n.rings.forEach(function (r, i) {
        var s = segs[i];
        if (!s || s[0] <= 0.003) { r.style.display = 'none'; r.setAttribute('stroke-dasharray', '0 ' + n.circ); return; }
        r.style.display = '';
        var len = clamp(s[0], 0, 1) * n.circ;
        r.setAttribute('stroke', s[1]);
        r.setAttribute('stroke-dasharray', len + ' ' + (n.circ - len));
        r.setAttribute('stroke-dashoffset', String(-off));
        off += len;
      });
    }
    function setFlow(k, p, color, dir) {
      var fl = flows[k];
      fl.p = p > 8 ? p : 0;
      fl.color = color; fl.dir = dir || 1;
      fl.line.setAttribute('stroke', color);
      fl.line.style.opacity = fl.p ? 0.33 : 0;
      var n = fl.p ? clamp(Math.round(1 + Math.log10(fl.p / 40) * 1.4), 1, 6) : 0;
      while (fl.dots.length < n) fl.dots.push(el('circle', { r: 4.2, fill: color }, gDots));
      while (fl.dots.length > n) gDots.removeChild(fl.dots.pop());
      fl.dots.forEach(function (d) { d.setAttribute('fill', color); });
      fl.T = fl.p ? clamp(4.6 - 1.05 * Math.log10(fl.p), 0.9, 4.2) : 0;
    }

    var last = performance.now();
    function frame(now) {
      var dt = Math.min(0.1, (now - last) / 1000); last = now;
      Object.keys(flows).forEach(function (k) {
        var fl = flows[k];
        if (!fl.dots.length) return;
        fl.t = (fl.t + dt / fl.T) % 1;
        var n = fl.dots.length;
        fl.dots.forEach(function (d, i) {
          var t = (fl.t + i / n) % 1;
          var pos = fl.line.getPointAtLength((fl.dir > 0 ? t : 1 - t) * fl.len);
          d.setAttribute('cx', pos.x); d.setAttribute('cy', pos.y);
          d.setAttribute('opacity', String(Math.min(1, Math.sin(t * Math.PI) * 1.6)));
        });
      });
      requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);

    this.update = function (st) {
      var fl = st.flow || {}, max = (st.visu && st.visu.max_power) || 10000;
      var cfg = st.config || {};
      if (!fl.valid) {
        Object.keys(flows).forEach(function (k) { setFlow(k, 0, '#fff'); });
        ['pv', 'grid', 'house', 'bat'].forEach(function (k) {
          nodes[k].val.textContent = '–'; nodes[k].sub.textContent = 'keine Daten'; setRing(nodes[k], []);
        });
        return;
      }
      var gi = fl.grid.import || 0, ge = fl.grid.export || 0;
      var pv = fl.pv, bat = fl.battery, house = fl.house;
      var hasPv = pv != null, hasBat = bat != null;
      var chg = hasBat ? Math.max(0, -bat) : 0, dis = hasBat ? Math.max(0, bat) : 0;

      // Flüsse aufteilen: PV deckt zuerst das Haus, dann die Batterie, Rest geht ins Netz
      var f = { pv_house: 0, pv_bat: 0, pv_grid: 0, grid_house: 0, bat_house: 0, grid_bat: 0, bat_grid: 0, house_grid: 0 };
      if (hasPv && house != null) {
        f.pv_house = Math.min(pv, house);
        var rest = pv - f.pv_house;
        f.pv_bat = Math.min(rest, chg); rest -= f.pv_bat;
        f.pv_grid = Math.min(rest, ge);
        f.bat_house = Math.min(dis, Math.max(0, house - f.pv_house));
        f.grid_house = Math.max(0, house - f.pv_house - f.bat_house);
        f.grid_bat = Math.max(0, chg - f.pv_bat);
        f.bat_grid = Math.max(0, ge - f.pv_grid);
      } else {
        f.bat_house = Math.min(dis, house || 0);
        f.grid_house = gi;
        f.house_grid = ge; // Herkunft unbekannt (keine PV-Quelle konfiguriert)
      }
      setFlow('pv_house', f.pv_house, C.pv);
      setFlow('pv_bat', f.pv_bat, C.pv);
      setFlow('pv_grid', f.pv_grid, C.pv);
      setFlow('bat_house', f.bat_house, C.bat);
      if (f.house_grid > 8) setFlow('grid_house', f.house_grid, C.exp, -1);
      else setFlow('grid_house', f.grid_house, C.imp);
      if (f.bat_grid > 8) setFlow('grid_bat', f.bat_grid, C.bat, -1);
      else setFlow('grid_bat', f.grid_bat, C.imp);

      // Knoten
      var n = nodes.pv;
      n.g.setAttribute('class', hasPv ? '' : 'off');
      n.val.textContent = hasPv ? fmtW(pv) : '–';
      n.sub.textContent = hasPv ? (pv > 8 ? 'Erzeugung' : 'keine Erzeugung') : (cfg.pv === 'none' ? 'nicht konfiguriert' : 'keine Daten');
      setRing(n, hasPv ? [[pv / max, C.pv]] : []);

      n = nodes.grid;
      var gp = gi - ge;
      n.val.textContent = fmtW(Math.abs(gp));
      n.sub.textContent = gp > 8 ? 'Bezug' : (gp < -8 ? 'Einspeisung' : 'ausgeglichen');
      n.icon.setAttribute('stroke', gp < -8 ? C.exp : C.imp);
      setRing(n, [[Math.abs(gp) / max, gp < 0 ? C.exp : C.imp]]);

      n = nodes.house;
      n.val.textContent = house != null ? fmtW(house) : '–';
      n.sub.textContent = house != null ? 'Verbrauch' : 'unbekannt';
      if (house > 1) {
        var src = hasPv ? [[f.pv_house / house, C.pv], [f.bat_house / house, C.bat], [f.grid_house / house, C.imp]]
          : [[f.bat_house / house, C.bat], [f.grid_house / house, C.imp]];
        setRing(n, src);
      } else setRing(n, []);

      n = nodes.bat;
      n.g.setAttribute('class', hasBat ? '' : 'off');
      n.val.textContent = hasBat ? fmtW(Math.abs(bat)) : '–';
      n.sub.textContent = hasBat ? ((fl.soc != null ? num(fl.soc, 0) + ' % · ' : '') +
        (bat > 8 ? 'entlädt' : (bat < -8 ? 'lädt' : 'Standby'))) : (cfg.battery === 'none' ? 'nicht konfiguriert' : 'keine Daten');
      setRing(n, hasBat && fl.soc != null ? [[fl.soc / 100, C.bat]] : []);
      if (n.icon.fillRect) {
        var lvl = hasBat && fl.soc != null ? clamp(fl.soc / 100, 0, 1) * 17 : 0;
        n.icon.fillRect.setAttribute('y', 9.5 - lvl); n.icon.fillRect.setAttribute('height', lvl);
      }
    };
  }

  // ------------------------------------------------------------------ KPIs & Phasen
  function renderKpis(box, st) {
    var fl = st.flow || {}, td = fl.today || {}, t = (st.meter && st.meter.total) || {};
    function kpi(k, v, unit, pct, color, sub) {
      return '<div class="shm-kpi"><div class="k">' + k + '</div><div class="v">' + v + (unit ? '<small>' + unit + '</small>' : '') +
        '</div>' + (color ? '<div class="bar"><i style="width:' + (pct != null ? clamp(pct, 0, 100) : 0) + '%;background:' + color + '"></i></div>' : '') +
        (sub ? '<div style="font-size:11px;color:#5f6b82;margin-top:4px">' + sub + '</div>' : '') + '</div>';
    }
    box.innerHTML =
      kpi('Autarkie heute', num(td.autarky, 0), '%', td.autarky, C.exp, 'aktuell ' + num(fl.autarky, 0) + ' %') +
      kpi('Eigenverbrauch heute', num(td.selfconsumption, 0), '%', td.selfconsumption, C.pv, (fl.selfconsumption != null ? 'aktuell ' + num(fl.selfconsumption, 0) + ' %' : 'aktuell keine PV-Erzeugung')) +
      kpi('Netzbezug heute', num(td.energy_import, 2), 'kWh') +
      kpi('Einspeisung heute', num(td.energy_export, 2), 'kWh') +
      kpi('PV heute', num(td.pv_energy, 2), 'kWh') +
      kpi('Verbrauch heute', num(td.house_energy, 2), 'kWh') +
      kpi('Netzfrequenz', num(t.frequency, 2), 'Hz') +
      kpi('cos φ', num(t.cosphi, 3), '');
  }

  function renderPhases(box, st) {
    var m = st.meter || {}, max = 0, html = '';
    ['L1', 'L2', 'L3'].forEach(function (p) { if (m[p]) max = Math.max(max, Math.abs(m[p].power || 0)); });
    max = Math.max(max, 500);
    ['L1', 'L2', 'L3'].forEach(function (p) {
      var r = m[p] || {}, w = r.power || 0, pct = clamp(Math.abs(w) / max * 50, 0, 50);
      var bar = w >= 0 ? 'left:50%;width:' + pct + '%;background:' + C.imp : 'right:50%;width:' + pct + '%;background:' + C.exp;
      html += '<div class="shm-phase"><span class="n">' + p + '</span><div class="bar"><i style="' + bar + '"></i></div>' +
        '<span class="w">' + fmtW(w) + '</span><span class="d">' + num(r.voltage, 1) + ' V · ' + num(r.current, 2) +
        ' A · cos φ ' + num(r.cosphi, 2) + '</span></div>';
    });
    html += '<div class="shm-legend"><span><i style="background:' + C.exp + '"></i>Einspeisung</span><span><i style="background:' +
      C.imp + '"></i>Bezug</span></div>';
    box.innerHTML = html;
  }

  // ------------------------------------------------------------------ 24h-Verlauf
  function Chart(box) {
    var cv = h('canvas'), tip = h('div', 'shm-tip');
    box.appendChild(cv); box.appendChild(tip);
    var data = [], geo = null;
    function draw() {
      var dpr = window.devicePixelRatio || 1, w = cv.clientWidth, hh = cv.clientHeight;
      if (!w) return;
      cv.width = w * dpr; cv.height = hh * dpr;
      var c = cv.getContext('2d'); c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, w, hh);
      c.font = '11px -apple-system,Segoe UI,Roboto,sans-serif';
      if (data.length < 2) {
        c.fillStyle = '#93a0b8'; c.textAlign = 'center';
        c.fillText('Verlaufsdaten werden minütlich gesammelt …', w / 2, hh / 2); geo = null; return;
      }
      var L = 44, Rr = 10, T = 10, B = 22, pw = w - L - Rr, ph = hh - T - B;
      var t1 = serverNow(), t0 = t1 - 86400;
      var lo = 0, hi = 500;
      data.forEach(function (d) { for (var i = 1; i < 5; i++) if (d[i] != null) { lo = Math.min(lo, d[i]); hi = Math.max(hi, d[i]); } });
      var step = [100, 200, 500, 1000, 2000, 5000, 10000, 20000].find(function (s) { return (hi - lo) / s <= 6; }) || 50000;
      lo = Math.floor(lo / step) * step; hi = Math.ceil(hi / step) * step;
      function X(t) { return L + (t - t0) / 86400 * pw; }
      function Y(v) { return T + (hi - v) / (hi - lo) * ph; }
      c.strokeStyle = 'rgba(255,255,255,.06)'; c.fillStyle = '#5f6b82'; c.lineWidth = 1; c.textAlign = 'right';
      for (var v = lo; v <= hi + 1; v += step) {
        c.beginPath(); c.moveTo(L, Y(v) + .5); c.lineTo(L + pw, Y(v) + .5); c.stroke();
        c.fillText(Math.abs(step) >= 1000 ? num(v / 1000, 0) + ' kW' : num(v / 1000, 1) + ' kW', L - 6, Y(v) + 4);
      }
      c.strokeStyle = 'rgba(255,255,255,.22)'; c.beginPath(); c.moveTo(L, Y(0) + .5); c.lineTo(L + pw, Y(0) + .5); c.stroke();
      c.textAlign = 'center';
      var d0 = new Date(t0 * 1000); d0.setMinutes(0, 0, 0);
      for (var tt = d0.getTime() / 1000 + 3600; tt < t1; tt += 3600) {
        var hr = new Date(tt * 1000).getHours();
        if (hr % (pw < 500 ? 6 : 3)) continue;
        c.fillText(('0' + hr).slice(-2) + ':00', X(tt), hh - 6);
      }
      function series(idx, color, fill, dash) {
        c.save(); c.beginPath(); var started = false, firstX = 0, lastX = 0;
        data.forEach(function (d, i) {
          if (d[idx] == null) { if (started && !fill) { c.stroke(); c.beginPath(); started = false; } return; }
          var x = X(d[0]), y = Y(d[idx]);
          var gap = i > 0 && d[0] - data[i - 1][0] > 300;
          if (!started || gap) { if (started && !fill) { c.stroke(); c.beginPath(); } c.moveTo(x, y); started = true; firstX = firstX || x; }
          else c.lineTo(x, y);
          lastX = x;
        });
        if (fill && started) {
          c.lineTo(lastX, Y(0)); c.lineTo(firstX, Y(0)); c.closePath();
          var g = c.createLinearGradient(0, T, 0, Y(0)); g.addColorStop(0, fill); g.addColorStop(1, 'rgba(0,0,0,0)');
          c.fillStyle = g; c.fill();
        } else if (started) {
          c.strokeStyle = color; c.lineWidth = 1.8; c.setLineDash(dash || []); c.stroke();
        }
        c.restore();
      }
      series(2, C.pv, 'rgba(247,185,40,.28)');
      series(2, C.pv);
      series(4, C.bat, null, [4, 3]);
      series(3, C.house);
      c.save(); c.beginPath(); c.rect(L, T, pw, Y(0) - T); c.clip(); series(1, C.imp); c.restore();
      c.save(); c.beginPath(); c.rect(L, Y(0), pw, T + ph - Y(0)); c.clip(); series(1, C.exp); c.restore();
      geo = { X: X, L: L, pw: pw, t0: t0 };
    }
    cv.addEventListener('mousemove', function (e) {
      if (!geo || !data.length) return;
      var rect = cv.getBoundingClientRect(), x = e.clientX - rect.left;
      var t = geo.t0 + (x - geo.L) / geo.pw * 86400, best = null, bd = 1e12;
      data.forEach(function (d) { var dd = Math.abs(d[0] - t); if (dd < bd) { bd = dd; best = d; } });
      if (!best || bd > 600) { tip.style.display = 'none'; return; }
      var tm = new Date(best[0] * 1000);
      tip.innerHTML = '<b>' + ('0' + tm.getHours()).slice(-2) + ':' + ('0' + tm.getMinutes()).slice(-2) + '</b><br>' +
        '<span style="color:' + (best[1] >= 0 ? C.imp : C.exp) + '">Netz ' + fmtW(best[1]) + '</span>' +
        (best[2] != null ? '<br><span style="color:' + C.pv + '">PV ' + fmtW(best[2]) + '</span>' : '') +
        (best[3] != null ? '<br><span style="color:' + C.house + '">Haus ' + fmtW(best[3]) + '</span>' : '') +
        (best[4] != null ? '<br><span style="color:' + C.bat + '">Batterie ' + fmtW(best[4]) + '</span>' : '');
      tip.style.display = 'block';
      tip.style.left = Math.min(x + 12, rect.width - tip.offsetWidth - 4) + 'px'; tip.style.top = '8px';
    });
    cv.addEventListener('mouseleave', function () { tip.style.display = 'none'; });
    window.addEventListener('resize', draw);
    this.set = function (d) { data = d || []; draw(); };
  }

  // ------------------------------------------------------------------ Messwerte
  var UNITS = {
    power: 'W', power_import: 'W', power_export: 'W', reactive_import: 'var', reactive_export: 'var',
    apparent_import: 'VA', apparent_export: 'VA', energy_import: 'kWh', energy_export: 'kWh', current: 'A', voltage: 'V',
    frequency: 'Hz', pv_energy: 'kWh', house_energy: 'kWh', soc: '%', autarky: '%', selfconsumption: '%', charge: 'W', discharge: 'W',
    reactive_energy_import: 'kvarh', reactive_energy_export: 'kvarh', apparent_energy_import: 'kVAh', apparent_energy_export: 'kVAh',
    lastupdate: 's (Unix)'
  };
  function renderValues(box, st) {
    var m = st.meter;
    if (!m) { box.innerHTML = '<div class="shm-card">Keine Messwerte vorhanden.</div>'; return; }
    var rows = [
      ['Wirkleistung Bezug', 'p_import', 'W', 1], ['Wirkleistung Einspeisung', 'p_export', 'W', 1], ['Wirkleistung Saldo (+Bezug)', 'power', 'W', 1],
      ['Blindleistung Bezug', 'q_import', 'var', 1], ['Blindleistung Einspeisung', 'q_export', 'var', 1],
      ['Scheinleistung Bezug', 's_import', 'VA', 1], ['Scheinleistung Einspeisung', 's_export', 'VA', 1],
      ['Strom', 'current', 'A', 2], ['Spannung', 'voltage', 'V', 1], ['cos φ', 'cosphi', '', 3], ['Netzfrequenz', 'frequency', 'Hz', 3],
      ['Zähler Bezug', 'e_import', 'kWh', 3], ['Zähler Einspeisung', 'e_export', 'kWh', 3],
      ['Zähler Blind Bezug', 'eq_import', 'kvarh', 3], ['Zähler Blind Einsp.', 'eq_export', 'kvarh', 3],
      ['Zähler Schein Bezug', 'es_import', 'kVAh', 3], ['Zähler Schein Einsp.', 'es_export', 'kVAh', 3]
    ];
    var html = '<div class="shm-card"><h3>Messwerte am Netzanschlusspunkt</h3><table class="shm-table"><tr><th>Größe</th><th class="num">Summe</th>' +
      '<th class="num">L1</th><th class="num">L2</th><th class="num">L3</th><th>Einheit</th></tr>';
    rows.forEach(function (r) {
      var any = ['total', 'L1', 'L2', 'L3'].some(function (p) { return m[p] && m[p][r[1]] != null; });
      if (!any) return;
      html += '<tr><td>' + r[0] + '</td>' + ['total', 'L1', 'L2', 'L3'].map(function (p) {
        return '<td class="num">' + num(m[p] && m[p][r[1]], r[3]) + '</td>';
      }).join('') + '<td>' + r[2] + '</td></tr>';
    });
    html += '</table></div>';
    var tp = st.topics || {}, keys = Object.keys(tp).sort();
    html += '<div class="shm-card" style="margin-top:16px"><h3>MQTT-Topics &amp; Loxone-Eingänge</h3>' +
      '<p style="font-size:12px;color:#93a0b8;margin:0 0 8px">Das LoxBerry-MQTT-Gateway leitet die Topics an den Miniserver weiter. ' +
      'Lege in Loxone Config einen <b>virtuellen Eingang</b> (bzw. virtuellen Texteingang) mit der Bezeichnung aus Spalte 2 an. ' +
      'Die Subscription <code>' + esc((st.mqtt && st.mqtt.topic) || 'smashm2') + '/#</code> wird vom Plugin automatisch beim Gateway angemeldet.</p>' +
      '<table class="shm-table"><tr><th>Topic</th><th>Virtueller Eingang</th><th class="num">Wert</th><th>Einheit</th></tr>';
    keys.forEach(function (k) {
      var leaf = k.split('/').pop();
      html += '<tr><td><code>' + esc(k) + '</code></td><td><code>' + esc(k.replace(/[\/% ]/g, '_')) + '</code></td><td class="num">' +
        esc(typeof tp[k] === 'number' && !/serial|susyid|lastupdate/.test(k) ? Number(tp[k]).toLocaleString('de-DE', { maximumFractionDigits: 4 }) : tp[k]) + '</td><td>' +
        esc(UNITS[leaf] || '') + '</td></tr>';
    });
    if (!keys.length) html += '<tr><td colspan="4">Noch nichts veröffentlicht (MQTT getrennt oder keine Daten).</td></tr>';
    html += '</table></div>';
    box.innerHTML = html;
  }

  // ------------------------------------------------------------------ Geräte
  function renderDevices(box, st, opt) {
    var devs = st.devices || [];
    var html = '<div class="shm-card"><h3>Gefundene Speedwire-Zähler</h3>' +
      '<p style="font-size:12px;color:#93a0b8;margin:0 0 8px">Die Erkennung ist rein passiv: Das Plugin lauscht nur auf die Telegramme, die ' +
      'Home Manager und Energy Meter ohnehin im Sekundentakt senden. Es wird nichts gescannt und es werden keine Zugangsdaten benötigt. ' +
      'Mit „Fest zuordnen“ wird nur noch das Gerät mit dieser Seriennummer akzeptiert.</p>' +
      '<table class="shm-table"><tr><th>Gerät</th><th>Seriennummer</th><th>IP</th><th>Firmware</th><th class="num">Telegramme</th><th>Zuletzt</th><th></th></tr>';
    devs.forEach(function (d) {
      html += '<tr><td>' + esc(d.name) + (d.selected ? '<span class="shm-tag">aktiv</span>' : '') +
        (d.is_pv_meter ? '<span class="shm-tag pv">PV-Zähler</span>' : '') + '</td><td>' + esc(d.serial) + '</td><td>' + esc(d.ip) +
        '</td><td>' + esc(d.firmware || '–') + '</td><td class="num">' + num(d.packets, 0) + '</td><td>' + esc(ago(d.last_seen)) + '</td><td>' +
        '<a class="shm-btn" data-act="pin" data-sn="' + esc(d.serial) + '">Fest zuordnen</a>' +
        '<a class="shm-btn" data-act="pvmeter" data-sn="' + esc(d.serial) + '">Als PV-Zähler</a></td></tr>';
    });
    if (!devs.length) html += '<tr><td colspan="7">Noch keine Geräte empfangen.</td></tr>';
    html += '</table></div>';
    var l = st.listen || {};
    html += '<div class="shm-card" style="margin-top:16px"><h3>Empfang</h3><table class="shm-table">' +
      '<tr><td>Multicast-Gruppe / Port</td><td>' + esc(l.group) + ' : ' + esc(l.port) + '</td></tr>' +
      '<tr><td>Beigetretene Schnittstellen</td><td>' + esc((l.interfaces || []).join(', ') || '–') + '</td></tr>' +
      '<tr><td>Gültige Telegramme</td><td>' + num(l.packets, 0) + '</td></tr>' +
      '<tr><td>Ungültige Telegramme</td><td>' + num(l.invalid, 0) + '</td></tr>' +
      '<tr><td>Letztes Telegramm</td><td>' + esc(ago(l.last_packet)) + '</td></tr></table></div>';
    box.innerHTML = html;
    Array.prototype.forEach.call(box.querySelectorAll('[data-act]'), function (a) {
      a.addEventListener('click', function () {
        var body = 'action=' + encodeURIComponent(a.getAttribute('data-act')) + '&serial=' + encodeURIComponent(a.getAttribute('data-sn')) +
          '&token=' + encodeURIComponent(opt.token || '');
        fetch(opt.ajax, { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: body, credentials: 'same-origin' })
          .then(function (r) { return r.json(); }).then(function (j) { a.textContent = j.ok ? '✓ gespeichert' : (j.error || 'Fehler'); });
      });
    });
  }

  // ------------------------------------------------------------------ App
  function init(opt) {
    var root = document.getElementById(opt.root || 'shm-app');
    if (!root) return;
    root.classList.add('shm-root');
    if (opt.kiosk) root.classList.add('kiosk');
    var status = h('div', 'shm-status'), warn = h('div');
    root.appendChild(status); root.appendChild(warn);
    var flowView = null, kpis = null, phases = null, chart = null, content = null;
    if (opt.mode === 'flow') {
      var grid = h('div', 'shm-grid'); root.appendChild(grid);
      var fc = h('div', 'shm-card shm-flow'); fc.appendChild(h('h3', null, 'Energiefluss')); grid.appendChild(fc);
      flowView = new FlowView(fc);
      var side = h('div', 'shm-side'); grid.appendChild(side);
      var kc = h('div', 'shm-card'); kc.appendChild(h('h3', null, 'Kennzahlen')); kpis = h('div', 'shm-kpis'); kc.appendChild(kpis); side.appendChild(kc);
      var pc = h('div', 'shm-card'); pc.appendChild(h('h3', null, 'Phasen')); phases = h('div'); pc.appendChild(phases); side.appendChild(pc);
      var cc = h('div', 'shm-card shm-wide'); cc.appendChild(h('h3', null, 'Verlauf 24 Stunden'));
      var cb = h('div', 'shm-chart'); cc.appendChild(cb);
      cc.appendChild(h('div', 'shm-legend', '<span><i style="background:' + C.pv + '"></i>PV</span><span><i style="background:' + C.house +
        '"></i>Haus</span><span><i style="background:' + C.imp + '"></i>Netzbezug</span><span><i style="background:' + C.exp +
        '"></i>Einspeisung</span><span><i style="background:' + C.bat + '"></i>Batterie (+ Entladen)</span>'));
      grid.appendChild(cc);
      chart = new Chart(cb);
    } else {
      content = h('div'); root.appendChild(content);
    }
    var lastSig = '';
    function poll() {
      fetch(opt.state, { cache: 'no-store', credentials: 'same-origin' }).then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status); return r.json();
      }).then(function (st) {
        // Alter vom Server (1.0.10+); Browser-Uhr nur als Rückfall
        if (typeof st.age === 'number' && st.ts) clockSkew = Date.now() / 1000 - (st.ts + st.age);
        var stale = !st.ts || (typeof st.age === 'number' ? st.age > 15 : Date.now() / 1000 - st.ts > 15);
        renderStatus(status, st, stale); renderWarnings(warn, st, stale);
        if (flowView) { flowView.update(st); renderKpis(kpis, st); renderPhases(phases, st); }
        else if (opt.mode === 'values') renderValues(content, st);
        else if (opt.mode === 'devices') {
          var sig = JSON.stringify((st.devices || []).map(function (d) { return [d.serial, d.selected, d.is_pv_meter, Math.round(d.age / 5)]; }));
          if (sig !== lastSig) { lastSig = sig; renderDevices(content, st, opt); }
        }
      }).catch(function (e) {
        status.innerHTML = '<span><span class="shm-dot err"></span>Keine Verbindung zum Plugin (' + esc(e.message) + ')</span>';
      });
    }
    function pollHistory() {
      if (!chart || !opt.history) return;
      fetch(opt.history, { cache: 'no-store', credentials: 'same-origin' }).then(function (r) { return r.json(); })
        .then(function (d) { chart.set(d); }).catch(function () {});
    }
    poll(); pollHistory();
    setInterval(poll, opt.interval || 1500);
    setInterval(pollHistory, 60000);
  }

  window.SMASHM2 = { init: init };
})();
