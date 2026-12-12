"use strict";
/* Chorus Protocol demo — in-browser simulation.
 * Mirrors chorus/core.py qualitatively (Kuramoto phase coupling, order
 * parameter R, quorum at R >= 0.9, partition = coupling only inside each
 * group). It is NOT the Python core and numbers here are illustrative.
 * Zero external resources. */
(function () {
  var N = 60;
  var TWO_PI = Math.PI * 2;
  var QUORUM_R = 0.9;
  var CLUSTER_GAP = 0.35;      // rad; phase gap that splits a cluster
  var PARTITION_SKEW = 0.55;  // rad/s clock skew on right chorus while split
  var BASE_OMEGA = 2.2;       // rad/s, mean natural frequency
  var OMEGA_SPREAD = 0.4;     // rad/s, std-dev of natural frequencies

  // Deterministic PRNG (mulberry32) so reset reproduces the same chorus.
  function mulberry32(seed) {
    var a = seed >>> 0;
    return function () {
      a |= 0; a = (a + 0x6D2B79F5) | 0;
      var t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function gaussian(rng) {
    var u = Math.max(rng(), 1e-9), v = rng();
    return Math.sqrt(-2 * Math.log(u)) * Math.cos(TWO_PI * v);
  }

  var canvas = document.getElementById("chorus-canvas");
  var ctx = canvas.getContext("2d");
  var els = {
    loading: document.getElementById("loading"),
    rMeter: document.getElementById("r-meter"),
    rValue: document.getElementById("r-value"),
    quorum: document.getElementById("quorum-status"),
    clusters: document.getElementById("cluster-count"),
    tick: document.getElementById("tick-count"),
    coupling: document.getElementById("coupling"),
    couplingValue: document.getElementById("coupling-value"),
    partitionBtn: document.getElementById("partition-btn"),
    healBtn: document.getElementById("heal-btn"),
    churnBtn: document.getElementById("churn-btn"),
    pauseBtn: document.getElementById("pause-btn"),
    resetBtn: document.getElementById("reset-btn"),
    status: document.getElementById("status-line")
  };

  var rng, flies, tick, partitioned, paused, lastQuorumText;
  var reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function reset() {
    rng = mulberry32(42);
    flies = [];
    for (var i = 0; i < N; i++) {
      var x = 0.04 + 0.92 * rng();
      flies.push({
        x: x,
        y: 0.08 + 0.84 * rng(),
        theta: rng() * TWO_PI,
        omega: BASE_OMEGA + OMEGA_SPREAD * gaussian(rng),
        group: x < 0.5 ? 0 : 1,
        flash: 0
      });
    }
    tick = 0;
    partitioned = false;
    els.partitionBtn.setAttribute("aria-pressed", "false");
    els.partitionBtn.textContent = "Partition chorus";
    lastQuorumText = "";
  }

  function orderParameter(list) {
    var sx = 0, sy = 0;
    for (var i = 0; i < list.length; i++) {
      sx += Math.cos(list[i].theta);
      sy += Math.sin(list[i].theta);
    }
    var n = list.length || 1;
    return { r: Math.hypot(sx / n, sy / n), psi: Math.atan2(sy / n, sx / n) };
  }

  function clusterCount() {
    var phases = flies.map(function (f) { return ((f.theta % TWO_PI) + TWO_PI) % TWO_PI; })
                      .sort(function (a, b) { return a - b; });
    if (!phases.length) return 0;
    // Group phases split by gaps wider than CLUSTER_GAP (wrap-aware, so a
    // tight cluster straddling phase 0 stays one group), then count only
    // significant groups (>= 5 fireflies) so lone outliers with extreme
    // natural frequencies do not inflate the count. At least 1.
    var groups = [1];
    for (var i = 1; i < phases.length; i++) {
      if (phases[i] - phases[i - 1] > CLUSTER_GAP) groups.push(1);
      else groups[groups.length - 1]++;
    }
    if (groups.length > 1 && phases[0] + TWO_PI - phases[phases.length - 1] <= CLUSTER_GAP) {
      groups[0] += groups.pop(); // first and last groups are one across phase 0
    }
    var significant = groups.filter(function (size) { return size >= 5; }).length;
    return Math.max(1, significant);
  }

  function step(dt) {
    var K = parseFloat(els.coupling.value);
    var groups = partitioned
      ? [flies.filter(function (f) { return f.group === 0; }),
         flies.filter(function (f) { return f.group === 1; })]
      : [flies];
    var fields = groups.map(orderParameter);
    for (var g = 0; g < groups.length; g++) {
      var field = fields[g];
      for (var i = 0; i < groups[g].length; i++) {
        var f = groups[g][i];
        var skew = (partitioned && f.group === 1) ? PARTITION_SKEW : 0;
        var before = f.theta;
        f.theta += dt * (f.omega + skew + K * field.r * Math.sin(field.psi - f.theta));
        // Flash when the phase wraps past 0.
        if (Math.floor(f.theta / TWO_PI) > Math.floor(before / TWO_PI)) f.flash = 1;
        f.flash = Math.max(0, f.flash - dt * 2.2);
      }
    }
    tick++;
  }

  function draw() {
    var w = canvas.width, h = canvas.height;
    ctx.fillStyle = "#070b09";
    ctx.fillRect(0, 0, w, h);
    if (partitioned) {
      ctx.strokeStyle = "rgba(255,180,84,0.55)";
      ctx.setLineDash([6, 6]);
      ctx.beginPath();
      ctx.moveTo(w / 2, 0);
      ctx.lineTo(w / 2, h);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = "#ffb454";
      ctx.font = "14px system-ui, sans-serif";
      ctx.fillText("chorus A", 14, 24);
      ctx.fillText("chorus B (clock skew)", w / 2 + 14, 24);
    }
    for (var i = 0; i < flies.length; i++) {
      var f = flies[i];
      // Brightness follows phase, peaking at the flash (theta = 0 mod 2pi),
      // plus a decaying flash envelope.
      var phaseGlow = Math.pow((Math.cos(f.theta) + 1) / 2, 5);
      var glow = Math.min(1, phaseGlow * 0.75 + f.flash * 0.7);
      var x = f.x * w, y = f.y * h;
      var radius = 2.2 + glow * 3.2;
      if (glow > 0.04) {
        var grad = ctx.createRadialGradient(x, y, 0, x, y, radius * 4.5);
        grad.addColorStop(0, "rgba(198,238,99," + (0.55 * glow).toFixed(3) + ")");
        grad.addColorStop(1, "rgba(198,238,99,0)");
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.arc(x, y, radius * 4.5, 0, TWO_PI);
        ctx.fill();
      }
      ctx.fillStyle = "rgba(" + Math.round(120 + 135 * glow) + "," +
                      Math.round(140 + 98 * glow) + "," +
                      Math.round(90 + 9 * glow) + ",1)";
      ctx.beginPath();
      ctx.arc(x, y, radius, 0, TWO_PI);
      ctx.fill();
    }
  }

  function updateReadouts() {
    var op = orderParameter(flies);
    var clusters = clusterCount();
    els.rMeter.value = op.r;
    els.rMeter.textContent = op.r.toFixed(3);
    els.rValue.textContent = op.r.toFixed(3);
    els.clusters.textContent = String(clusters);
    els.tick.textContent = String(tick);

    var text, state;
    if (partitioned && clusters >= 2) {
      text = "Quorum: NO — split-brain, two choruses at different phases";
      state = "split";
    } else if (partitioned) {
      text = "Quorum: NO — partitioned, choruses drifting apart";
      state = "split";
    } else if (op.r >= QUORUM_R) {
      text = "Quorum: YES — phases locked (R \u2265 0.90)";
      state = "quorum";
    } else {
      text = "Quorum: NO — chorus still forming";
      state = "forming";
    }
    if (text !== lastQuorumText) {           // aria-live announces changes only
      els.quorum.textContent = text;
      els.quorum.setAttribute("data-state", state);
      lastQuorumText = text;
    }
    return { r: op.r, clusters: clusters, quorum: state === "quorum" };
  }

  var lastTime = null;
  function frame(now) {
    if (lastTime === null) lastTime = now;
    var dt = Math.min(0.05, (now - lastTime) / 1000);
    lastTime = now;
    if (!paused && dt > 0) {
      var sub = 3, h = dt / sub;
      for (var i = 0; i < sub; i++) step(h);
    }
    draw();
    updateReadouts();
    requestAnimationFrame(frame);
  }

  function setPaused(value, announce) {
    paused = value;
    els.pauseBtn.textContent = paused ? "Resume" : "Pause";
    els.pauseBtn.setAttribute("aria-pressed", String(paused));
    if (announce) els.status.textContent = paused ? "Paused." : "Running.";
  }

  els.coupling.addEventListener("input", function () {
    els.couplingValue.textContent = parseFloat(els.coupling.value).toFixed(2);
  });
  els.partitionBtn.addEventListener("click", function () {
    partitioned = !partitioned;
    els.partitionBtn.setAttribute("aria-pressed", String(partitioned));
    els.partitionBtn.textContent = partitioned ? "Partitioned (click to heal)" : "Partition chorus";
    els.status.textContent = partitioned
      ? "Partitioned: coupling cut between halves; right chorus clock-skewed. Watch two clusters form."
      : "Healed: full coupling restored.";
  });
  els.healBtn.addEventListener("click", function () {
    if (!partitioned) { els.status.textContent = "Already healed — no partition to remove."; return; }
    partitioned = false;
    els.partitionBtn.setAttribute("aria-pressed", "false");
    els.partitionBtn.textContent = "Partition chorus";
    els.status.textContent = "Healed: full coupling restored; choruses re-lock.";
  });
  els.churnBtn.addEventListener("click", function () {
    for (var i = 0; i < 10; i++) {
      var f = flies[Math.floor(rng() * flies.length)];
      f.theta = rng() * TWO_PI;
      f.omega = BASE_OMEGA + OMEGA_SPREAD * gaussian(rng);
      f.flash = 0;
    }
    els.status.textContent = "Churn: 10 fireflies restarted at random phases; chorus should re-lock.";
  });
  els.pauseBtn.addEventListener("click", function () { setPaused(!paused, true); });
  els.resetBtn.addEventListener("click", function () {
    reset();
    els.status.textContent = "Reset: scattered phases, same seed.";
  });
  canvas.addEventListener("keydown", function (ev) {
    if (ev.key === " " || ev.key.toLowerCase() === "p") {
      ev.preventDefault();
      setPaused(!paused, true);
    }
  });

  reset();
  setPaused(reducedMotion, false);
  if (reducedMotion) {
    els.status.textContent = "Reduced motion preferred: simulation starts paused. Press Resume to run it.";
  }
  draw();
  updateReadouts();
  els.loading.style.display = "none";

  // Integration / verification hook (read-only state snapshot).
  window.__chorus = {
    getState: function () {
      var op = orderParameter(flies);
      return {
        r: op.r,
        clusters: clusterCount(),
        partitioned: partitioned,
        paused: paused,
        tick: tick,
        n: flies.length,
        quorumText: els.quorum.textContent
      };
    }
  };

  requestAnimationFrame(frame);
})();
