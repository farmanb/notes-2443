/*
 * Ink layer for the Math 2443 notes pages.
 *
 * Usage: load ink.css and this file, and mark up the page with
 *   .box        a boxed definition, theorem or proposition
 *   .statement  the statement of an example
 *   .remark     a remark
 *   .para       a loose paragraph
 *   .sol        a <details> element holding a worked solution
 *   .cell       a wrapper around one Sage cell
 *   .fig        a figure
 *   .pad        an empty <div>: blank writing space, shown only while the pen is on
 * Each of these is an "anchor".  A stroke belongs to the anchor it starts in and
 * is stored in that anchor's coordinates, so it moves with the anchor when a
 * Sage cell above it is evaluated and the page gets longer.
 *
 * The Apple Pencil draws; a finger scrolls and operates the page as usual.
 * "Finger" in the toolbar lets a finger or the mouse draw instead.
 * Open the page with ?ink to start with the pen on.
 */
(function () {
  'use strict';

  var SVGNS = 'http://www.w3.org/2000/svg';
  var ANCHORS = '.box, .statement, .remark, .para, .sol, .cell, .fig, .pad';
  // Controls that the pen operates instead of drawing on.
  var CONTROLS = '.ink-bar, button, a, input, select, label, summary, .ui-slider, .sagecell_evalButton';
  var KEY = 'ink:' + location.pathname;
  var PAD_STEP = 280;

  var COLORS = [
    { name: 'Black', value: '#111111' },
    { name: 'Blue', value: '#1549b8' },
    { name: 'Red', value: '#c4161c' },
    { name: 'Green', value: '#0b7a3b' }
  ];

  var state = { on: false, tool: 'pen', color: COLORS[0].value, touch: false, locked: false };
  var anchors = [];        // { id, el, svg, g, base, strokes: [] }
  var byEl = new Map();
  var undo = [];
  var cur = null;          // the stroke being drawn
  var erasing = null;      // pointerId while the eraser is down
  var saveTimer = null;
  var bar, buttons = {};

  /* ---------- storage ---------- */

  function load() {
    try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { return {}; }
  }
  function save() {
    clearTimeout(saveTimer);
    saveTimer = setTimeout(function () {
      var out = { v: 1, anchors: {}, pads: {} };
      anchors.forEach(function (a) {
        if (a.strokes.length) {
          out.anchors[a.id] = {
            base: a.base,
            strokes: a.strokes.map(function (s) { return { c: s.c, w: s.w, o: s.o, p: s.p }; })
          };
        }
        if (a.el.classList.contains('pad') && a.el.style.minHeight) {
          out.pads[a.id] = parseInt(a.el.style.minHeight, 10);
        }
      });
      try { localStorage.setItem(KEY, JSON.stringify(out)); } catch (e) { /* storage unavailable */ }
    }, 300);
  }
  function pref(name, value) {
    try {
      if (value === undefined) return localStorage.getItem('ink-pref:' + name);
      localStorage.setItem('ink-pref:' + name, value);
    } catch (e) { /* storage unavailable */ }
    return null;
  }

  /* ---------- anchors ---------- */

  function setupAnchors() {
    var saved = load();
    var els = document.querySelectorAll(ANCHORS);
    for (var i = 0; i < els.length; i++) {
      var el = els[i];
      var svg = document.createElementNS(SVGNS, 'svg');
      var g = document.createElementNS(SVGNS, 'g');
      svg.setAttribute('class', 'ink-layer');
      svg.setAttribute('aria-hidden', 'true');
      svg.appendChild(g);
      el.classList.add('ink-anchor');
      el.appendChild(svg);
      var a = { id: el.id || 'a' + i, el: el, svg: svg, g: g, base: 0, strokes: [] };
      anchors.push(a);
      byEl.set(el, a);

      if (el.classList.contains('pad')) {
        var more = document.createElement('button');
        more.type = 'button';
        more.className = 'pad-more';
        more.textContent = '+ space';
        more.addEventListener('click', growPad.bind(null, a));
        el.appendChild(more);
        if (saved.pads && saved.pads[a.id]) el.style.minHeight = saved.pads[a.id] + 'px';
      }
      var rec = saved.anchors && saved.anchors[a.id];
      if (rec) {
        a.base = rec.base;
        rec.strokes.forEach(function (s) { addStroke(a, s); });
      }
    }
    if (window.ResizeObserver) {
      var ro = new ResizeObserver(function (entries) {
        entries.forEach(function (en) { var a = byEl.get(en.target); if (a) rescale(a); });
      });
      anchors.forEach(function (a) { ro.observe(a.el); });
    } else {
      window.addEventListener('resize', function () { anchors.forEach(rescale); });
    }
  }

  function growPad(a) {
    var h = a.el.getBoundingClientRect().height;
    a.el.style.minHeight = Math.round(h + PAD_STEP) + 'px';
    save();
  }

  // Strokes are stored at the width the anchor had when it was first written on.
  function scaleOf(a) {
    var w = a.el.clientWidth;
    return a.base && w ? w / a.base : 1;
  }
  function rescale(a) {
    if (a.base) a.g.setAttribute('transform', 'scale(' + scaleOf(a) + ')');
  }

  function anchorAt(e) {
    var el = e.target.closest ? e.target.closest('.ink-anchor') : null;
    if (el) return byEl.get(el);
    // Outside every anchor (a heading, a margin): take the nearest one vertically.
    var best = null, bestD = Infinity;
    anchors.forEach(function (a) {
      var r = a.el.getBoundingClientRect();
      if (!r.height) return;
      var d = e.clientY < r.top ? r.top - e.clientY : e.clientY > r.bottom ? e.clientY - r.bottom : 0;
      if (d < bestD) { bestD = d; best = a; }
    });
    return best;
  }

  function local(a, e) {
    var r = a.el.getBoundingClientRect();
    var s = scaleOf(a);
    return [
      Math.round((e.clientX - r.left - a.el.clientLeft) / s * 10) / 10,
      Math.round((e.clientY - r.top - a.el.clientTop) / s * 10) / 10
    ];
  }

  /* ---------- strokes ---------- */

  function pathD(p) {
    var n = p.length / 2;
    if (n === 1) return 'M' + p[0] + ' ' + p[1] + 'l0.01 0';
    var d = 'M' + p[0] + ' ' + p[1];
    for (var i = 1; i < n - 1; i++) {
      var mx = (p[2 * i] + p[2 * i + 2]) / 2, my = (p[2 * i + 1] + p[2 * i + 3]) / 2;
      d += 'Q' + p[2 * i] + ' ' + p[2 * i + 1] + ' ' + mx.toFixed(1) + ' ' + my.toFixed(1);
    }
    return d + 'L' + p[2 * n - 2] + ' ' + p[2 * n - 1];
  }

  function addStroke(a, s, index) {
    var path = document.createElementNS(SVGNS, 'path');
    path.setAttribute('stroke', s.c);
    path.setAttribute('stroke-width', s.w);
    if (s.o && s.o < 1) path.setAttribute('stroke-opacity', s.o);
    path.setAttribute('d', pathD(s.p));
    s.el = path;
    if (index === undefined || index >= a.strokes.length) {
      a.g.appendChild(path);
      a.strokes.push(s);
    } else {
      a.g.insertBefore(path, a.strokes[index].el);
      a.strokes.splice(index, 0, s);
    }
    rescale(a);
    return s;
  }

  function removeStroke(a, s) {
    var i = a.strokes.indexOf(s);
    if (i < 0) return -1;
    a.strokes.splice(i, 1);
    if (s.el.parentNode) s.el.parentNode.removeChild(s.el);
    return i;
  }

  function eraseAt(e) {
    var hit = false;
    anchors.forEach(function (a) {
      if (!a.strokes.length) return;
      var r = a.el.getBoundingClientRect();
      // Strokes may run past the edge of their anchor, so search generously.
      if (e.clientY < r.top - 400 || e.clientY > r.bottom + 400) return;
      var q = local(a, e), rad = 12 / scaleOf(a);
      for (var k = a.strokes.length - 1; k >= 0; k--) {
        var s = a.strokes[k], p = s.p, lim = rad + s.w / 2;
        for (var i = 0; i < p.length; i += 2) {
          var dx = p[i] - q[0], dy = p[i + 1] - q[1];
          if (dx * dx + dy * dy <= lim * lim) {
            undo.push({ type: 'del', a: a, s: s, index: removeStroke(a, s) });
            hit = true;
            break;
          }
        }
      }
    });
    if (hit) save();
  }

  /* ---------- input ---------- */

  function draws(pointerType) {
    return state.on && (pointerType === 'pen' || state.touch);
  }
  function onControl(target) {
    return !!(target.closest && target.closest(CONTROLS));
  }

  function down(e) {
    if (!draws(e.pointerType) || onControl(e.target)) return;
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    if (cur || erasing !== null) return;
    e.preventDefault();
    if (state.tool === 'erase') {
      erasing = e.pointerId;
      eraseAt(e);
      return;
    }
    var a = anchorAt(e);
    if (!a) return;
    if (!a.base) a.base = a.el.clientWidth || 1;
    var hl = state.tool === 'hl';
    var s = {
      c: hl ? '#ffd400' : state.color,
      w: hl ? 18 : 2.6,
      o: hl ? 0.4 : 1,
      p: local(a, e)
    };
    addStroke(a, s);
    cur = { id: e.pointerId, a: a, s: s, dirty: false };
    try { e.target.setPointerCapture(e.pointerId); } catch (err) { /* not capturable */ }
  }

  function move(e) {
    if (erasing === e.pointerId) { e.preventDefault(); eraseAt(e); return; }
    if (!cur || cur.id !== e.pointerId) return;
    e.preventDefault();
    var evs = e.getCoalescedEvents ? e.getCoalescedEvents() : null;
    if (!evs || !evs.length) evs = [e];
    var p = cur.s.p;
    for (var i = 0; i < evs.length; i++) {
      var q = local(cur.a, evs[i]);
      var dx = q[0] - p[p.length - 2], dy = q[1] - p[p.length - 1];
      if (dx * dx + dy * dy < 0.6) continue;
      p.push(q[0], q[1]);
    }
    if (!cur.dirty) {
      cur.dirty = true;
      var c = cur;
      requestAnimationFrame(function () {
        c.dirty = false;
        c.s.el.setAttribute('d', pathD(c.s.p));
      });
    }
  }

  function up(e) {
    if (erasing === e.pointerId) { erasing = null; return; }
    if (!cur || cur.id !== e.pointerId) return;
    cur.s.el.setAttribute('d', pathD(cur.s.p));
    undo.push({ type: 'add', a: cur.a, s: cur.s });
    cur = null;
    save();
  }

  // On an iPad the Pencil scrolls the page unless its touchstart is cancelled.
  function touchGuard(e) {
    if (!state.on || onControl(e.target)) return;
    var t = e.changedTouches && e.changedTouches[0];
    var pen = t && t.touchType === 'stylus';
    if ((pen || state.touch) && e.cancelable) e.preventDefault();
  }
  // With "Finger" on, the mouse draws: keep it from selecting text or pressing things.
  function mouseGuard(e) {
    if (state.on && state.touch && !onControl(e.target)) e.preventDefault();
  }

  /* ---------- commands ---------- */

  function undoLast() {
    var u = undo.pop();
    if (!u) return;
    if (u.type === 'add') removeStroke(u.a, u.s);
    else if (u.type === 'del') addStroke(u.a, u.s, u.index);
    else if (u.type === 'clear') u.items.forEach(function (it) {
      it.strokes.forEach(function (s) { addStroke(it.a, s); });
    });
    save();
  }

  function clearAll() {
    var items = [];
    anchors.forEach(function (a) {
      if (!a.strokes.length) return;
      var strokes = a.strokes.slice();
      strokes.forEach(function (s) { removeStroke(a, s); });
      items.push({ a: a, strokes: strokes });
    });
    if (!items.length) return;
    undo.push({ type: 'clear', items: items });
    save();
  }

  function setOn(on) {
    state.on = on;
    document.body.classList.toggle('ink-on', on);
    pref('on', on ? '1' : '0');
    refresh();
  }
  function setTool(tool, color) {
    state.tool = tool;
    if (color) state.color = color;
    refresh();
  }
  function refresh() {
    document.body.classList.toggle('ink-touch', state.on && state.touch);
    document.body.classList.toggle('plots-locked', state.on && state.locked);
    buttons.on.setAttribute('aria-pressed', state.on);
    buttons.colors.forEach(function (b) {
      b.setAttribute('aria-pressed', state.tool === 'pen' && b.dataset.color === state.color);
    });
    buttons.hl.setAttribute('aria-pressed', state.tool === 'hl');
    buttons.erase.setAttribute('aria-pressed', state.tool === 'erase');
    buttons.touch.setAttribute('aria-pressed', state.touch);
    buttons.lock.setAttribute('aria-pressed', state.locked);
  }

  function button(label, title, onClick, cls) {
    var b = document.createElement('button');
    b.type = 'button';
    b.textContent = label;
    b.title = title;
    b.setAttribute('aria-label', title);
    if (cls) b.className = cls;
    b.addEventListener('click', onClick);
    bar.appendChild(b);
    return b;
  }
  function sep() {
    var s = document.createElement('span');
    s.className = 'sep when-on';
    bar.appendChild(s);
  }

  function buildBar() {
    bar = document.createElement('div');
    bar.className = 'ink-bar';
    bar.setAttribute('role', 'toolbar');
    bar.setAttribute('aria-label', 'Pen tools');

    buttons.on = button('Pen', 'Turn the pen and the writing space on or off', function () { setOn(!state.on); });
    sep();
    buttons.colors = COLORS.map(function (c) {
      var b = button('', c.name + ' pen', function () { setTool('pen', c.value); }, 'swatch when-on');
      b.dataset.color = c.value;
      var dot = document.createElement('span');
      dot.style.background = c.value;
      b.appendChild(dot);
      return b;
    });
    buttons.hl = button('Highlight', 'Highlighter', function () { setTool('hl'); }, 'when-on');
    buttons.erase = button('Erase', 'Eraser: removes whole strokes', function () { setTool('erase'); }, 'when-on');
    buttons.undo = button('Undo', 'Undo', undoLast, 'when-on');
    sep();
    buttons.touch = button('Finger', 'Let a finger or the mouse draw', function () {
      state.touch = !state.touch; refresh();
    }, 'when-on');
    buttons.lock = button('Lock plots', 'Freeze the 3D plots so the pen can write over them', function () {
      state.locked = !state.locked; refresh();
    }, 'when-on');
    sep();
    buttons.print = button('Print', 'Print or save the page as a PDF', function () { window.print(); }, 'when-on');
    buttons.clear = button('Clear', 'Erase all writing on this page', function () {
      if (window.confirm('Erase all writing on this page?')) clearAll();
    }, 'when-on');

    document.body.appendChild(bar);
  }

  function init() {
    setupAnchors();
    buildBar();

    document.addEventListener('pointerdown', down, true);
    document.addEventListener('pointermove', move, true);
    document.addEventListener('pointerup', up, true);
    document.addEventListener('pointercancel', up, true);
    document.addEventListener('touchstart', touchGuard, { capture: true, passive: false });
    document.addEventListener('touchmove', touchGuard, { capture: true, passive: false });
    document.addEventListener('mousedown', mouseGuard, true);
    document.addEventListener('click', mouseGuard, true);

    var q = new URLSearchParams(location.search);
    setOn(q.has('ink') || pref('on') === '1');
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
