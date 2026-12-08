/* PRISM 天气粒子引擎（Canvas）——晴/阴/雾/雨/雪/雷 + 风叠加
 * 设计目标：60fps 丝滑、层次分明、每种天气一眼可辨
 * 用法：FX.set('rain', {windy:true, wind:0.6});  FX.stop();
 */
(function () {
  var cv = document.getElementById('fxCanvas');
  if (!cv) return;
  var ctx = cv.getContext('2d', { alpha: true });

  var W = 0, H = 0, DPR = 1;
  var kind = '', windy = false, wind = 0.5;
  var raf = 0, lastT = 0, tGlobal = 0;
  var rain = [], snow = [], clouds = [], fogs = [], motes = [], streams = [];
  var flash = 0, bolts = [], nextBolt = 1200, sunRot = 0;

  function rnd(a, b) { return a + Math.random() * (b - a); }
  function scale() { return Math.min(1.35, Math.max(0.78, W / 1400)); }

  function resize() {
    DPR = Math.min(1.75, window.devicePixelRatio || 1);
    W = window.innerWidth;
    H = window.innerHeight;
    cv.width = Math.max(1, Math.floor(W * DPR));
    cv.height = Math.max(1, Math.floor(H * DPR));
    cv.style.width = W + 'px';
    cv.style.height = H + 'px';
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    build();
  }

  /* ---------- 粒子工厂 ---------- */
  function newDrop(init) {
    var p = Math.random();
    return {
      x: rnd(-W * 0.12, W * 1.12),
      y: init ? rnd(-H, H) : rnd(-H * 0.35, -12),
      len: rnd(6, 14) + p * 46,
      w: 0.55 + p * 1.5,
      sp: rnd(620, 920) + p * 620,
      p: p
    };
  }
  function newFlake(init) {
    var p = Math.random();
    return {
      x: rnd(-20, W + 20),
      y: init ? rnd(-H, H) : rnd(-60, -8),
      r: 1.15 + Math.pow(p, 1.7) * 3.6,
      sp: 18 + p * 40,
      drift: 9 + p * 26,
      ph: rnd(0, Math.PI * 2),
      rot: rnd(0, 6.283),
      vr: rnd(-0.5, 0.5),
      p: p,
      star: p > 0.66
    };
  }
  function newCloud(init) {
    var p = Math.random();
    return {
      x: init ? rnd(-W * 0.2, W * 1.15) : rnd(-W * 0.3, -W * 0.12),
      y: rnd(-H * 0.06, H * 0.56),
      r: 140 + p * 300,
      sp: 2.0 + p * 6.0,
      a: 0.09 + p * 0.15,
      p: p
    };
  }
  function newFog(init) {
    return {
      x: init ? rnd(-W * 0.25, W * 0.95) : rnd(-W * 0.45, -W * 0.25),
      y: rnd(H * 0.2, H * 0.88),
      rx: 240 + rnd(0, 340),
      ry: 70 + rnd(0, 100),
      sp: 3 + rnd(0, 8),
      a: 0.06 + rnd(0, 0.09)
    };
  }
  function newMote(init) {
    return {
      x: rnd(0, W),
      y: init ? rnd(0, H) : rnd(H * 0.15, H),
      r: 0.7 + rnd(0, 2.3),
      sp: 0.3 + rnd(0, 0.95),
      ph: rnd(0, 6.283),
      a: 0.22 + rnd(0, 0.6)
    };
  }
  function newStream(init) {
    return {
      x: init ? rnd(-W * 0.1, W) : rnd(-W * 0.4, -W * 0.06),
      y: rnd(0, H),
      len: 90 + rnd(0, 240),
      sp: 360 + wind * 620 + rnd(0, 260),
      a: 0.24 + rnd(0, 0.3),
      curve: rnd(-40, 40),
      tilt: rnd(-7, 11)
    };
  }

  function build() {
    rain = []; snow = []; clouds = []; fogs = []; motes = []; streams = [];
    var k = scale(), i, n;
    if (kind === 'rain' || kind === 'thunder') {
      n = Math.round(320 * k);
      for (i = 0; i < n; i++) rain.push(newDrop(true));
    }
    if (kind === 'snow') {
      n = Math.round(170 * k);
      for (i = 0; i < n; i++) snow.push(newFlake(true));
    }
    if (kind === 'cloud') {
      n = Math.round(10 * k);
      for (i = 0; i < n; i++) clouds.push(newCloud(true));
    }
    if (kind === 'fog') {
      n = Math.round(8 * k);
      for (i = 0; i < n; i++) fogs.push(newFog(true));
    }
    if (kind === 'sun') {
      n = Math.round(48 * k);
      for (i = 0; i < n; i++) motes.push(newMote(true));
    }
    if (windy) {
      n = Math.round(46 * k);
      for (i = 0; i < n; i++) streams.push(newStream(true));
    }
  }

  /* ---------- 色调（整屏，保留壁纸可辨） ---------- */
  function tone() {
    var g = null;
    if (kind === 'sun') {
      g = ctx.createLinearGradient(0, 0, W * 0.7, H);
      g.addColorStop(0, 'rgba(255,198,112,0.24)');
      g.addColorStop(0.48, 'rgba(255,224,172,0.10)');
      g.addColorStop(1, 'rgba(255,204,144,0)');
    } else if (kind === 'cloud') {
      g = ctx.createLinearGradient(0, 0, 0, H);
      g.addColorStop(0, 'rgba(118,134,158,0.42)');
      g.addColorStop(0.62, 'rgba(90,106,130,0.26)');
      g.addColorStop(1, 'rgba(68,82,104,0.16)');
    } else if (kind === 'fog') {
      g = ctx.createLinearGradient(0, 0, 0, H);
      g.addColorStop(0, 'rgba(238,242,250,0.52)');
      g.addColorStop(0.5, 'rgba(238,242,250,0.34)');
      g.addColorStop(1, 'rgba(232,238,248,0.46)');
    } else if (kind === 'rain') {
      g = ctx.createLinearGradient(0, 0, 0, H);
      g.addColorStop(0, 'rgba(14,23,40,0.60)');
      g.addColorStop(0.55, 'rgba(30,44,68,0.44)');
      g.addColorStop(1, 'rgba(8,13,26,0.54)');
    } else if (kind === 'thunder') {
      g = ctx.createLinearGradient(0, 0, 0, H);
      g.addColorStop(0, 'rgba(6,11,24,0.62)');
      g.addColorStop(0.6, 'rgba(16,25,42,0.50)');
      g.addColorStop(1, 'rgba(28,40,60,0.44)');
    } else if (kind === 'snow') {
      g = ctx.createLinearGradient(0, 0, 0, H);
      g.addColorStop(0, 'rgba(118,168,232,0.30)');
      g.addColorStop(0.55, 'rgba(168,204,246,0.24)');
      g.addColorStop(1, 'rgba(200,224,255,0.42)');
    }
    if (g) { ctx.fillStyle = g; ctx.fillRect(0, 0, W, H); }
  }

  /* ---------- 晴天 ---------- */
  function drawSun(dt) {
    var cx = W * 0.79, cy = H * 0.07;
    sunRot += dt * 0.00006;
    var halo = ctx.createRadialGradient(cx, cy, 0, cx, cy, Math.max(W, H) * 0.55);
    halo.addColorStop(0, 'rgba(255,255,255,0.92)');
    halo.addColorStop(0.05, 'rgba(255,241,200,0.80)');
    halo.addColorStop(0.13, 'rgba(255,214,132,0.48)');
    halo.addColorStop(0.26, 'rgba(255,192,96,0.20)');
    halo.addColorStop(0.48, 'rgba(255,186,88,0.07)');
    halo.addColorStop(1, 'rgba(255,186,88,0)');
    ctx.fillStyle = halo;
    ctx.fillRect(0, 0, W, H);

    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(sunRot);
    ctx.globalCompositeOperation = 'screen';
    for (var i = 0; i < 14; i++) {
      var a0 = (i / 14) * Math.PI * 2;
      var spread = 0.012 + (i % 3) * 0.004;
      var len = Math.max(W, H) * (i % 2 ? 0.72 : 0.52);
      var grad = ctx.createLinearGradient(0, 0, Math.cos(a0) * len, Math.sin(a0) * len);
      grad.addColorStop(0, 'rgba(255,244,206,0.16)');
      grad.addColorStop(0.35, 'rgba(255,232,168,0.075)');
      grad.addColorStop(1, 'rgba(255,232,168,0)');
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.arc(0, 0, len, a0 - spread, a0 + spread);
      ctx.closePath();
      ctx.fill();
    }
    ctx.restore();

    ctx.globalCompositeOperation = 'screen';
    for (var m = 0; m < motes.length; m++) {
      var mo = motes[m];
      mo.y -= (mo.sp * dt) / 1000 * 6;
      mo.x += Math.sin(tGlobal * 0.0004 + mo.ph) * 0.18;
      if (mo.y < -12) { mo.y = H + 10; mo.x = rnd(0, W); }
      var tw = 0.55 + 0.45 * Math.sin(tGlobal * 0.0016 + mo.ph);
      var mg = ctx.createRadialGradient(mo.x, mo.y, 0, mo.x, mo.y, mo.r * 4);
      mg.addColorStop(0, 'rgba(255,246,214,' + (mo.a * tw).toFixed(3) + ')');
      mg.addColorStop(1, 'rgba(255,246,214,0)');
      ctx.fillStyle = mg;
      ctx.beginPath();
      ctx.arc(mo.x, mo.y, mo.r * 4, 0, 6.283);
      ctx.fill();
    }
    ctx.globalCompositeOperation = 'source-over';
  }

  /* ---------- 阴天 ---------- */
  function drawClouds(dt) {
    ctx.globalCompositeOperation = 'soft-light';
    for (var i = 0; i < clouds.length; i++) {
      var c = clouds[i];
      c.x += (c.sp * dt) / 1000 * 3;
      if (c.x - c.r > W + 40) {
        c.x = -c.r - 40;
        c.y = rnd(-H * 0.06, H * 0.56);
      }
      for (var layer = 0; layer < 3; layer++) {
        var lr = c.r * (1 - layer * 0.22);
        var lg = ctx.createRadialGradient(c.x, c.y, lr * 0.12, c.x, c.y, lr);
        lg.addColorStop(0, 'rgba(255,255,255,' + (c.a * (0.9 - layer * 0.22)).toFixed(3) + ')');
        lg.addColorStop(0.55, 'rgba(226,232,240,' + (c.a * (0.45 - layer * 0.1)).toFixed(3) + ')');
        lg.addColorStop(1, 'rgba(203,213,225,0)');
        ctx.fillStyle = lg;
        ctx.beginPath();
        ctx.arc(c.x + layer * 12, c.y + layer * 6, lr, 0, 6.283);
        ctx.fill();
      }
    }
    ctx.globalCompositeOperation = 'source-over';
  }

  /* ---------- 雾 ---------- */
  function drawFog(dt) {
    ctx.globalCompositeOperation = 'screen';
    for (var i = 0; i < fogs.length; i++) {
      var f = fogs[i];
      f.x += (f.sp * dt) / 1000 * 3;
      if (f.x - f.rx > W + 60) { f.x = -f.rx - 60; f.y = rnd(H * 0.2, H * 0.88); }
      ctx.save();
      ctx.translate(f.x, f.y);
      ctx.scale(f.rx / f.ry, 1);
      var g = ctx.createRadialGradient(0, 0, f.ry * 0.1, 0, 0, f.ry);
      g.addColorStop(0, 'rgba(255,255,255,' + f.a.toFixed(3) + ')');
      g.addColorStop(0.55, 'rgba(248,250,255,' + (f.a * 0.6).toFixed(3) + ')');
      g.addColorStop(1, 'rgba(248,250,255,0)');
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(0, 0, f.ry, 0, 6.283);
      ctx.fill();
      ctx.restore();
    }
    ctx.globalCompositeOperation = 'source-over';
  }

  /* ---------- 雨 ---------- */
  function drawRain(dt) {
    var tilt = 0.17 + wind * 0.1;
    ctx.lineCap = 'round';
    for (var pass = 0; pass < 2; pass++) {
      var near = pass === 1;
      ctx.beginPath();
      for (var i = 0; i < rain.length; i++) {
        var d = rain[i];
        if ((d.p > 0.62) !== near) continue;
        ctx.moveTo(d.x, d.y);
        ctx.lineTo(d.x - d.len * tilt, d.y + d.len);
      }
      ctx.lineWidth = near ? 1.35 : 0.7;
      ctx.strokeStyle = near ? 'rgba(234,244,255,0.62)' : 'rgba(188,210,248,0.28)';
      ctx.stroke();
      for (var j = 0; j < rain.length; j++) {
        var r = rain[j];
        if ((r.p > 0.62) !== near) continue;
        var step = (r.sp * dt) / 1000;
        r.y += step;
        r.x -= step * tilt;
        if (r.y > H + r.len) { r.y = rnd(-H * 0.25, -10); r.x = rnd(-W * 0.1, W * 1.1); }
      }
    }
    var mist = ctx.createLinearGradient(0, H * 0.72, 0, H);
    mist.addColorStop(0, 'rgba(214,228,255,0)');
    mist.addColorStop(1, 'rgba(214,228,255,0.16)');
    ctx.fillStyle = mist;
    ctx.fillRect(0, H * 0.72, W, H * 0.28);
  }

  /* ---------- 闪电 ---------- */
  function makeBolt() {
    var x = rnd(W * 0.15, W * 0.85), y = -10, segs = [];
    var steps = 10 + Math.floor(Math.random() * 8);
    for (var i = 0; i < steps; i++) {
      var nx = x + rnd(-W * 0.035, W * 0.035);
      var ny = y + (H * 0.75) / steps;
      segs.push([x, y, nx, ny]);
      if (Math.random() < 0.16) {
        segs.push([nx, ny, nx + rnd(-W * 0.05, W * 0.05), ny + rnd(10, 40)]);
      }
      x = nx; y = ny;
    }
    return segs;
  }
  function drawBolts(dt) {
    nextBolt -= dt;
    if (nextBolt <= 0) {
      bolts = [makeBolt()];
      if (Math.random() < 0.45) bolts.push(makeBolt());
      flash = 1;
      nextBolt = rnd(2800, 6200);
    }
    if (flash > 0) {
      ctx.fillStyle = 'rgba(232,240,255,' + (flash * 0.42).toFixed(3) + ')';
      ctx.fillRect(0, 0, W, H);
      ctx.save();
      ctx.shadowColor = 'rgba(180,205,255,0.95)';
      ctx.shadowBlur = 26;
      ctx.strokeStyle = 'rgba(255,255,255,' + (0.35 + flash * 0.6).toFixed(3) + ')';
      ctx.lineWidth = 1.6;
      for (var b = 0; b < bolts.length; b++) {
        var segs = bolts[b];
        ctx.beginPath();
        for (var i = 0; i < segs.length; i++) {
          ctx.moveTo(segs[i][0], segs[i][1]);
          ctx.lineTo(segs[i][2], segs[i][3]);
        }
        ctx.stroke();
      }
      ctx.restore();
      flash -= dt * 0.0055;
      if (flash <= 0) { flash = 0; bolts = []; }
    }
  }

  /* ---------- 雪 ---------- */
  function drawSnow(dt) {
    ctx.globalCompositeOperation = 'screen';
    var tt = tGlobal / 1000;
    for (var i = 0; i < snow.length; i++) {
      var s = snow[i];
      s.y += (s.sp * dt) / 1000;
      s.x += Math.sin(tt * (0.5 + s.p) + s.ph) * s.drift * dt / 1000;
      s.rot += s.vr * dt / 1000;
      if (s.y > H + 10) { s.y = -10; s.x = rnd(-20, W + 20); s.ph = rnd(0, 6.283); }
      if (s.x < -26) s.x = W + 20;
      if (s.x > W + 26) s.x = -20;

      var a = 0.5 + s.p * 0.45;
      ctx.beginPath();
      ctx.fillStyle = 'rgba(255,255,255,' + (a * 0.26).toFixed(3) + ')';
      ctx.arc(s.x, s.y, s.r * 2.6, 0, 6.283);
      ctx.fill();
      ctx.beginPath();
      ctx.fillStyle = 'rgba(255,255,255,' + a.toFixed(3) + ')';
      ctx.arc(s.x, s.y, s.r, 0, 6.283);
      ctx.fill();

      if (s.star && s.r > 2.1) {
        ctx.save();
        ctx.translate(s.x, s.y);
        ctx.rotate(s.rot);
        ctx.strokeStyle = 'rgba(255,255,255,' + (a * 0.8).toFixed(3) + ')';
        ctx.lineWidth = Math.max(0.6, s.r * 0.3);
        ctx.lineCap = 'round';
        ctx.beginPath();
        for (var k = 0; k < 3; k++) {
          var ang = (k / 3) * Math.PI;
          ctx.moveTo(-Math.cos(ang) * s.r * 2.6, -Math.sin(ang) * s.r * 2.6);
          ctx.lineTo(Math.cos(ang) * s.r * 2.6, Math.sin(ang) * s.r * 2.6);
        }
        ctx.stroke();
        ctx.restore();
      }
    }
    ctx.globalCompositeOperation = 'source-over';
  }

  /* ---------- 风 ---------- */
  function drawStreams(dt) {
    ctx.globalCompositeOperation = 'screen';
    ctx.lineCap = 'round';
    for (var i = 0; i < streams.length; i++) {
      var s = streams[i];
      s.x += (s.sp * dt) / 1000;
      if (s.x - s.len > W + 60) {
        s.x = -s.len - rnd(20, 180);
        s.y = rnd(0, H);
        s.len = 90 + rnd(0, 240);
        s.curve = rnd(-26, 26);
      }
      var g = ctx.createLinearGradient(s.x, s.y, s.x + s.len, s.y + s.tilt);
      g.addColorStop(0, 'rgba(255,255,255,0)');
      g.addColorStop(0.35, 'rgba(255,255,255,' + s.a.toFixed(3) + ')');
      g.addColorStop(1, 'rgba(255,255,255,0)');
      ctx.strokeStyle = g;
      ctx.lineWidth = 1.5 + s.a * 4.2;
      ctx.beginPath();
      ctx.moveTo(s.x, s.y);
      ctx.quadraticCurveTo(s.x + s.len * 0.5, s.y + s.curve, s.x + s.len, s.y + s.tilt);
      ctx.stroke();
    }
    ctx.globalCompositeOperation = 'source-over';
  }

  /* ---------- 主循环 ---------- */
  function frame(t) {
    if (!lastT) lastT = t;
    var dt = Math.min(42, Math.max(8, t - lastT));
    lastT = t;
    tGlobal = t;

    ctx.clearRect(0, 0, W, H);
    tone();

    if (kind === 'sun') drawSun(dt);
    if (kind === 'cloud') drawClouds(dt);
    if (kind === 'fog') drawFog(dt);
    if (kind === 'snow') drawSnow(dt);
    if (kind === 'rain' || kind === 'thunder') drawRain(dt);
    if (kind === 'thunder') drawBolts(dt);
    if (windy) drawStreams(dt);

    raf = requestAnimationFrame(frame);
  }

  function start() {
    if (raf) return;
    lastT = 0;
    raf = requestAnimationFrame(frame);
  }
  function stop() {
    if (raf) cancelAnimationFrame(raf);
    raf = 0;
    ctx.clearRect(0, 0, W, H);
  }

  window.FX = {
    set: function (fx, opt) {
      opt = opt || {};
      var next = fx || '';
      var nextWindy = !!opt.windy;
      var nextWind = typeof opt.wind === 'number' ? Math.min(1, Math.max(0, opt.wind)) : wind;
      if (next === kind && nextWindy === windy && Math.abs(nextWind - wind) < 0.05 && raf) return;
      kind = next;
      windy = nextWindy;
      wind = nextWind;
      cv.style.opacity = (kind || windy) ? '1' : '0';
      build();
      if (kind || windy) start(); else stop();
    },
    stop: function () {
      kind = ''; windy = false;
      cv.style.opacity = '0';
      stop();
    }
  };

  window.addEventListener('resize', resize, { passive: true });
  document.addEventListener('visibilitychange', function () {
    if (document.hidden) { if (raf) { cancelAnimationFrame(raf); raf = 0; } }
    else if ((kind || windy) && !raf) start();
  });

  resize();
})();