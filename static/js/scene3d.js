/**
 * Lightweight 3D Canvas Backdrop & Interactive Perspective Tilt
 * - Reads colors exclusively from CSS design tokens (--accent, --gold, --border-subtle)
 * - Honors prefers-reduced-motion (renders calm static geometric frame, no loop)
 * - Pauses automatically when browser tab is hidden
 */
(function () {
  var REDUCED_MOTION =
    window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function cssVar(name, fallback) {
    var val = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return val || fallback;
  }

  function hexToRgb(hex) {
    var clean = hex.replace('#', '').trim();
    if (clean.length === 3) {
      clean = clean[0] + clean[0] + clean[1] + clean[1] + clean[2] + clean[2];
    }
    var n = parseInt(clean, 16);
    if (isNaN(n)) return '11, 110, 110';
    return ((n >> 16) & 255) + ', ' + ((n >> 8) & 255) + ', ' + (n & 255);
  }

  function initCanvasScene(canvas) {
    var ctx = canvas.getContext('2d');
    if (!ctx) return;

    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var width = 0;
    var height = 0;
    var mouseX = 0;
    var mouseY = 0;
    var rafId = null;
    var angle = 0;

    var nodes = [];
    for (var i = 0; i < 18; i++) {
      nodes.push({
        theta: (i / 18) * Math.PI * 2,
        phi: (i * 0.618033) * Math.PI,
        radius: 130 + (i % 3) * 58,
        size: 3 + (i % 4) * 1.6,
        isGold: i % 4 === 0,
      });
    }

    function resize() {
      var rect = canvas.parentElement.getBoundingClientRect();
      width = Math.max(rect.width, 300);
      height = Math.max(rect.height, 300);
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    function renderFrame(t) {
      ctx.clearRect(0, 0, width, height);

      var accentRgb = hexToRgb(cssVar('--accent', '#0B6E6E'));
      var goldRgb = hexToRgb(cssVar('--gold', '#8A5A00'));
      var cx = width * 0.5 + mouseX * 18;
      var cy = height * 0.5 + mouseY * 14;

      // Subtle wireframe orbit rings projected in 3D
      ctx.save();
      ctx.translate(cx, cy);
      for (var r = 0; r < 2; r++) {
        ctx.beginPath();
        var rx = Math.min(width, height) * (0.28 + r * 0.13);
        var ry = rx * (0.36 + 0.12 * Math.sin(t * 0.4 + r));
        ctx.ellipse(0, 0, rx, ry, (r === 0 ? 0.25 : -0.32) + mouseX * 0.08, 0, Math.PI * 2);
        ctx.strokeStyle =
          r === 0 ? 'rgba(' + accentRgb + ', 0.14)' : 'rgba(' + goldRgb + ', 0.14)';
        ctx.lineWidth = 1.25;
        ctx.stroke();
      }
      ctx.restore();

      // 3D floating coins/nodes
      var projected = [];
      for (var i = 0; i < nodes.length; i++) {
        var n = nodes[i];
        var a = n.theta + t * 0.28;
        var x3d = Math.cos(a) * n.radius + mouseX * 22;
        var y3d = Math.sin(n.phi + t * 0.22) * (n.radius * 0.46) + mouseY * 18;
        var z3d = Math.sin(a) * n.radius;
        var fov = 420 / (420 + z3d);
        projected.push({
          x: cx + x3d * fov,
          y: cy + y3d * fov,
          r: n.size * fov,
          depth: fov,
          isGold: n.isGold,
        });
      }

      // Connect nearby nodes subtly
      ctx.lineWidth = 0.8;
      for (var p = 0; p < projected.length; p++) {
        var next = projected[(p + 1) % projected.length];
        ctx.beginPath();
        ctx.moveTo(projected[p].x, projected[p].y);
        ctx.lineTo(next.x, next.y);
        ctx.strokeStyle = 'rgba(' + accentRgb + ', 0.10)';
        ctx.stroke();
      }

      for (var j = 0; j < projected.length; j++) {
        var pt = projected[j];
        var rgb = pt.isGold ? goldRgb : accentRgb;
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, Math.max(2, pt.r), 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(' + rgb + ', ' + Math.min(0.45, 0.16 * pt.depth).toFixed(3) + ')';
        ctx.fill();
      }
    }

    function step() {
      if (!document.hidden) {
        angle += 0.012;
        renderFrame(angle);
      }
      rafId = window.requestAnimationFrame(step);
    }

    resize();
    window.addEventListener('resize', resize);
    window.addEventListener('themeChanged', function () {
      renderFrame(angle);
    });

    if (!REDUCED_MOTION) {
      window.addEventListener('pointermove', function (e) {
        mouseX = (e.clientX / Math.max(window.innerWidth, 1) - 0.5) * 2;
        mouseY = (e.clientY / Math.max(window.innerHeight, 1) - 0.5) * 2;
      });
      document.addEventListener('visibilitychange', function () {
        if (document.hidden && rafId) {
          window.cancelAnimationFrame(rafId);
          rafId = null;
        } else if (!document.hidden && !rafId) {
          step();
        }
      });
      step();
    } else {
      renderFrame(0.65);
    }
  }

  function initTiltCards() {
    if (REDUCED_MOTION) return;
    var cards = document.querySelectorAll('.tilt-3d-surface');
    cards.forEach(function (card) {
      card.addEventListener('pointermove', function (e) {
        var rect = card.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        var x = (e.clientX - rect.left) / rect.width - 0.5;
        var y = (e.clientY - rect.top) / rect.height - 0.5;
        var rotateX = (-y * 5).toFixed(2);
        var rotateY = (x * 6).toFixed(2);
        card.style.transform =
          'perspective(900px) rotateX(' + rotateX + 'deg) rotateY(' + rotateY + 'deg) translateY(-2px)';
      });
      card.addEventListener('pointerleave', function () {
        card.style.transform = '';
      });
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('canvas[data-scene3d]').forEach(initCanvasScene);
    initTiltCards();
  });
})();
