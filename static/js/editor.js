window.Editor = (function() {

let albumId = null;

const j = (o) => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(o) });

let state = { album: null, spreads: [], templates: {}, photos: [], current: null };

function checkAlbum() {
  if (!albumId) { document.getElementById('spreadWrap').innerHTML = '<div class="empty">No album selected.</div>'; return false; }
  $('#nav-viewer').href = '#viewer?album=' + albumId;
  return true;
}

async function loadAll() {
  if (!checkAlbum()) return;
  const [album, tpls, photos] = await Promise.all([
    api('/api/albums/' + albumId), api('/api/templates'), api('/api/photos'),
  ]);
  state.album = album;
  state.spreads = album.spreads;
  state.photos = photos;
  state.templates = {};
  tpls.forEach(t => (state.templates[t.id] = t));
  $('#albumTitle').textContent = album.name;
  $('#spreadLabel').textContent = 'No spread selected';
  renderTray(); 
  renderStrip();
  if (state.spreads.length > 0) {
    selectSpread(state.spreads[0].id);
  } else {
    $('#spreadWrap').innerHTML = '<div class="empty" id="stageEmpty">Add a spread below to begin laying out your album.</div>';
  }
}

function renderTray() {
  const t = $('#tray'); 
  if(!t) return;
  t.innerHTML = '';
  state.photos.forEach(p => {
    const el = document.createElement('div');
    el.className = 'photo';
    el.style.backgroundImage = `url('/api/photos/${p.id}/thumb')`;
    el.draggable = true;
    el.ondragstart = e => e.dataTransfer.setData('text/plain', p.id);
    el.onclick = () => placeActivePhoto(p.id);
    t.appendChild(el);
  });
}

function renderStrip() {
  const strip = $('#strip'); 
  if(!strip) return;
  strip.innerHTML = '';
  state.spreads.forEach(s => {
    const el = document.createElement('div');
    el.className = 'thumb' + (state.current === s.id ? ' active' : '');
    el.innerHTML = `<div style="padding:4px; font-size:12px; color:var(--ink-soft); text-align:center;">Spread ${s.id}</div><button class="x" style="position:absolute;top:2px;right:2px;">×</button>`;
    
    const xBtn = el.querySelector('.x');
    xBtn.onclick = (e) => {
      e.stopPropagation();
      deleteSpread(s.id);
    };
    
    el.onclick = () => selectSpread(s.id);
    strip.appendChild(el);
  });
  
  const add = document.createElement('div');
  add.className = 'thumb add';
  add.textContent = '+ Add Spread';
  add.style.display = 'flex';
  add.style.alignItems = 'center';
  add.style.justifyContent = 'center';
  add.style.cursor = 'pointer';
  add.style.border = '2px dashed var(--line)';
  add.onclick = () => {
    fillTemplateSelect(Object.values(state.templates));
    $('#tplModal').classList.add('show');
  };
  strip.appendChild(add);
}

function selectSpread(id) {
  if (selected && selected.spreadId !== id) closeAdjustPanel();
  state.current = id;
  const s = state.spreads.find(x => x.id === id);
  if (!s) return;
  const t = state.templates[s.template_id];
  
  // Highlight active thumb
  document.querySelectorAll('#strip .thumb').forEach(el => el.classList.remove('active'));
  const activeThumb = document.querySelectorAll('#strip .thumb')[state.spreads.indexOf(s)];
  if(activeThumb) activeThumb.classList.add('active');

  if (!t) {
    $('#spreadLabel').textContent = 'Missing Template';
    return;
  }
  
  $('#spreadLabel').textContent = `${t.name} (${t.width_px}x${t.height_px})`;

  renderSpread(s, t);
}

let activeSlot = null;
let selected = null;       // { spreadId, slotId, el, inner, adj } for the adjust panel
let _adjTimer = null;      // debounce handle for committing slider edits
let _spreadSignal = null;  // AbortController for per-render window listeners

function placeActivePhoto(pid) {
  if (!state.current) return toast('Select a spread first', true);
  const s = state.spreads.find(x => x.id === state.current);
  if (!s) return;
  const t = state.templates[s.template_id];
  if (!t) return;
  
  let targetSlot = null;
  const placements = s.placements || {};
  for (const slot of t.slots) {
    if (!placements[slot.id] || !placements[slot.id].photo_id) {
      targetSlot = slot;
      break;
    }
  }
  
  if (targetSlot) {
    updatePlacement(s.id, targetSlot.id, { photo_id: pid });
  } else {
    toast('No empty slots in this spread', true);
  }
}

function renderSpread(s, t) {
  // Cancel all window-level mousemove/mouseup listeners from the previous render
  if (_spreadSignal) _spreadSignal.abort();
  _spreadSignal = new AbortController();
  const signal = _spreadSignal.signal;

  const wrap = $('#spreadWrap');
  if(!wrap) return;
  wrap.innerHTML = '';
  
  const img = document.createElement('img');
  img.src = `/api/albums/spreads/${s.id}/render?t=${Date.now()}`;
  img.className = 'render';
  wrap.appendChild(img);
  
  t.slots.forEach(slot => {
    const el = document.createElement('div');
    el.className = 'slot';
    el.style.left   = (slot.x / t.width_px  * 100) + '%';
    el.style.top    = (slot.y / t.height_px * 100) + '%';
    el.style.width  = (slot.w / t.width_px  * 100) + '%';
    el.style.height = (slot.h / t.height_px * 100) + '%';

    el.ondragover = e => { e.preventDefault(); el.classList.add('over'); };
    el.ondragleave = () => el.classList.remove('over');
    el.ondrop = e => {
      e.preventDefault(); el.classList.remove('over');
      const pid = e.dataTransfer.getData('text/plain');
      if (pid) updatePlacement(s.id, slot.id, { photo_id: parseInt(pid, 10) }, { replace: true });
    };

    const placement = (s.placements || {})[slot.id];
    let didDrag = false;
    let inner = null;

    if (placement && placement.photo_id) {
      el.classList.add('filled');

      // shown only while dragging, for instant pan feedback; otherwise we let
      // the server render (which layers photos under the artwork) show through
      inner = document.createElement('img');
      inner.src = `/api/photos/${placement.photo_id}/thumb`;
      inner.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;object-fit:cover;pointer-events:none;display:block;visibility:hidden;';
      inner.draggable = false;

      let zoom = placement.zoom || 1.0;
      let offX  = placement.offset_x || 0.0;
      let offY  = placement.offset_y || 0.0;

      const updateVisuals = () => {
        const px = 50 + offX * 50;
        const py = 50 + offY * 50;
        inner.style.objectPosition = `${px}% ${py}%`;
        inner.style.transform       = zoom > 1 ? `scale(${zoom})` : '';
        inner.style.transformOrigin = `${px}% ${py}%`;
      };
      updateVisuals();
      el.appendChild(inner);

      // Pan by dragging on the slot
      let isDown = false, startX, startY, startOffX, startOffY;
      el.onmousedown = e => {
        e.stopPropagation();
        isDown = true; didDrag = false;
        startX = e.clientX; startY = e.clientY;
        startOffX = offX; startOffY = offY;
        inner.style.visibility = 'visible'; // show live overlay during drag
      };
      window.addEventListener('mousemove', e => {
        if (!isDown) return;
        const dx = (e.clientX - startX) / el.clientWidth * 2;
        const dy = (e.clientY - startY) / el.clientHeight * 2;
        if (Math.abs(dx) > 0.01 || Math.abs(dy) > 0.01) didDrag = true;
        offX = Math.max(-1, Math.min(1, startOffX - dx / zoom));
        offY = Math.max(-1, Math.min(1, startOffY - dy / zoom));
        updateVisuals();
      }, { signal });
      window.addEventListener('mouseup', () => {
        if (isDown) {
          isDown = false;
          inner.style.visibility = 'hidden'; // hide; server render will reload with new position
          if (didDrag) updatePlacement(s.id, slot.id, { photo_id: placement.photo_id, zoom, offset_x: offX, offset_y: offY });
        }
      }, { signal });

      // Scroll to zoom
      el.onwheel = e => {
        e.preventDefault();
        zoom = Math.max(1.0, zoom - e.deltaY * 0.01);
        updateVisuals();
        clearTimeout(el._wt);
        el._wt = setTimeout(() => {
          updatePlacement(s.id, slot.id, { photo_id: placement.photo_id, zoom, offset_x: offX, offset_y: offY });
        }, 500);
      };
    } else {
      el.style.background = 'rgba(0,0,0,0.05)';
      el.style.border = '1px dashed var(--line)';
    }

    // Click a filled slot -> open the adjust panel; an empty slot -> photo picker.
    // Skip if the mousedown+move was a pan drag.
    el.onclick = () => {
      if (didDrag) { didDrag = false; return; }
      if (placement && placement.photo_id) {
        selectSlotForAdjust(s, slot, el, inner);
      } else {
        activeSlot = { spreadId: s.id, slotId: slot.id };
        openPlacer();
      }
    };

    if (selected && selected.spreadId === s.id && selected.slotId === slot.id
        && placement && placement.photo_id) {
      // re-bind refs after a re-render so the panel keeps controlling this slot
      el.classList.add('sel');
      selected.el = el; selected.inner = inner; selected.placement = placement;
    }

    wrap.appendChild(el);
  });
}

async function updatePlacement(spreadId, slotId, data, opts = {}) {
  const s = state.spreads.find(x => x.id === spreadId);
  if (!s) return;
  const placements = Object.assign({}, s.placements);
  // Merge into the existing placement so a pan/zoom keeps the photo's edits and
  // an edit keeps the crop. `replace` wipes it (used when a new photo is dropped
  // into the slot, which should start from a clean slate).
  const existing = opts.replace ? {} : (placements[slotId] || {});
  placements[slotId] = Object.assign({}, existing, data);
  try {
    await api(`/api/albums/spreads/${spreadId}/placements`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ placements })
    });
    const fresh = await api('/api/albums/' + albumId);
    state.album = fresh;
    state.spreads = fresh.spreads;
    selectSpread(spreadId); // re-render
  } catch (err) {
    toast(err.message, true);
  }
}

async function deleteSpread(spreadId) {
  if (!confirm('Delete this spread?')) return;
  try {
    await api(`/api/albums/spreads/${spreadId}`, { method: 'DELETE' });
    const fresh = await api('/api/albums/' + albumId);
    state.album = fresh;
    state.spreads = fresh.spreads;
    renderStrip();
    if (state.spreads.length > 0) {
      selectSpread(state.spreads[0].id);
    } else {
      $('#spreadWrap').innerHTML = '<div class="empty">Add a spread below to begin laying out your album.</div>';
      $('#spreadLabel').textContent = 'No spread selected';
      state.current = null;
    }
  } catch(err) {
    toast(err.message, true);
  }
}

function openPlacer() {
  const pgrid = $('#placerGrid');
  pgrid.innerHTML = '';
  state.photos.forEach(p => {
    const el = document.createElement('img');
    el.src = `/api/photos/${p.id}/thumb`;
    el.onclick = () => {
      if (activeSlot) {
        updatePlacement(activeSlot.spreadId, activeSlot.slotId, { photo_id: p.id }, { replace: true });
        closePlacer();
      }
    };
    pgrid.appendChild(el);
  });
  $('#placer').classList.add('show');
}

function closePlacer() {
  $('#placer').classList.remove('show');
  activeSlot = null;
}

$('#placer').onclick = e => { if (e.target.id === 'placer') closePlacer(); };
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && $('#placer').classList.contains('show')) closePlacer();
});

// ---- add spread ----
function fillTemplateSelect(tpls) {
  const sel = $('#tplSelect'); sel.innerHTML = '';
  if (!tpls.length) { sel.innerHTML = '<option value="">No templates — upload a PSD first</option>'; return; }
  tpls.forEach(t => {
    const o = document.createElement('option');
    o.value = t.id; o.textContent = `${t.name} (${t.slots.length} slots)`;
    sel.appendChild(o);
  });
}
$('#tplCancel').onclick = () => $('#tplModal').classList.remove('show');
$('#tplAdd').onclick = async () => {
  const tid = parseInt($('#tplSelect').value, 10);
  if (!tid) return toast('Upload a template first', true);
  await api(`/api/albums/${albumId}/spreads`, j(tid));
  $('#tplModal').classList.remove('show');
  const fresh = await api('/api/albums/' + albumId);
  state.spreads = fresh.spreads;
  renderStrip();
  selectSpread(state.spreads[state.spreads.length - 1].id);
  toast('Spread added');
};

// ---- auto-fill ----
$('#autofillBtn').onclick = async () => {
  if (!state.photos.length) return toast('Import photos first', true);
  if (!state.spreads.length) return toast('Add at least one spread first', true);
  const ids = state.photos.map(p => p.id).reverse(); // import order
  const res = await api(`/api/albums/${albumId}/autofill`, j({ photo_ids: ids }));
  toast(`Placed ${res.placed} photos${res.remaining ? `, ${res.remaining} left over` : ''}`);
  await loadAll();
};

// --- photo adjustments panel ---
// keep ADJ_DEFAULTS / ADJ_PRESETS in sync with app/adjustments.py
const ADJ_DEFAULTS = {
  exposure:0, contrast:0, brightness:0, highlights:0, shadows:0, whites:0, blacks:0,
  temp:0, tint:0, saturation:0, vibrance:0, bw:false,
  clarity:0, sharpen:0, vignette:0,
  gradeShadowHue:215, gradeShadowSat:0, gradeHighlightHue:45, gradeHighlightSat:0,
  rotate:0, flipH:false, flipV:false,
};
const ADJ_PRESETS = {
  none:{}, vivid:{contrast:18,saturation:22,clarity:18,vibrance:14},
  soft:{contrast:-14,highlights:-18,shadows:20,clarity:-10},
  warmfilm:{temp:26,contrast:10,blacks:14,gradeShadowHue:35,gradeShadowSat:16,gradeHighlightHue:50,gradeHighlightSat:12,saturation:-6},
  cool:{temp:-28,tint:-6,contrast:8,saturation:6},
  mono:{bw:true,contrast:16,clarity:12},
  matte:{blacks:26,contrast:-10,highlights:-10,gradeShadowHue:60,gradeShadowSat:10},
  punch:{exposure:6,contrast:24,vibrance:26,clarity:22,sharpen:30},
};
const ADJ_GROUPS = [
  { title:'Light', sliders:[
    ['exposure','Exposure',-100,100],['contrast','Contrast',-100,100],['brightness','Brightness',-100,100],
    ['highlights','Highlights',-100,100],['shadows','Shadows',-100,100],['whites','Whites',-100,100],['blacks','Blacks',-100,100]]},
  { title:'Color', sliders:[
    ['temp','Temperature',-100,100],['tint','Tint',-100,100],['saturation','Saturation',-100,100],['vibrance','Vibrance',-100,100]]},
  { title:'Effects', sliders:[
    ['clarity','Clarity',-100,100],['sharpen','Sharpen',0,100],['vignette','Vignette',-100,100]]},
  { title:'Color grading', sliders:[
    ['gradeShadowHue','Shadow hue',0,360],['gradeShadowSat','Shadow strength',0,100],
    ['gradeHighlightHue','Highlight hue',0,360],['gradeHighlightSat','Highlight strength',0,100]]},
];

function selectSlotForAdjust(s, slot, el, inner) {
  document.querySelectorAll('#spreadWrap .slot.sel').forEach(x => x.classList.remove('sel'));
  el.classList.add('sel');
  const placement = (s.placements || {})[slot.id] || {};
  selected = {
    spreadId: s.id, slotId: slot.id, el, inner,
    adj: Object.assign({}, ADJ_DEFAULTS, placement.adj || {}),
  };
  buildAdjustPanel(slot);
}

function closeAdjustPanel() {
  selected = null;
  clearTimeout(_adjTimer);
  const grid = document.getElementById('editorGrid');
  if (grid) grid.classList.remove('has-panel');
  document.querySelectorAll('#spreadWrap .slot.sel').forEach(x => x.classList.remove('sel'));
}

function scheduleAdjCommit() {
  clearTimeout(_adjTimer);
  _adjTimer = setTimeout(commitAdj, 180);
}

async function commitAdj() {
  if (!selected) return;
  const { spreadId, slotId } = selected;
  const s = state.spreads.find(x => x.id === spreadId);
  if (!s) return;
  // strip default-valued keys so the stored adj stays small / identity-clean
  const adj = {};
  for (const k in selected.adj) if (selected.adj[k] !== ADJ_DEFAULTS[k]) adj[k] = selected.adj[k];
  const placements = Object.assign({}, s.placements);
  placements[slotId] = Object.assign({}, placements[slotId], { adj });
  s.placements = placements; // optimistic local update
  try {
    await api(`/api/albums/spreads/${spreadId}/placements`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ placements }),
    });
    // Reload only the composited render (keeps the panel + selection intact).
    const img = document.querySelector('#spreadWrap img.render');
    if (img) img.src = `/api/albums/spreads/${spreadId}/render?t=${Date.now()}`;
  } catch (err) { toast(err.message, true); }
}

function setAdj(key, val, { commit = true } = {}) {
  if (!selected) return;
  selected.adj[key] = val;
  if (commit) scheduleAdjCommit();
}

function buildAdjustPanel(slot) {
  const panel = document.getElementById('adjustPanel');
  const grid = document.getElementById('editorGrid');
  if (!panel || !grid) return;
  grid.classList.add('has-panel');
  const a = selected.adj;
  panel.innerHTML = '';

  const head = document.createElement('div');
  head.className = 'ap-head';
  head.innerHTML = `<span>Adjust · ${slot.name || slot.id}</span>`;
  const close = document.createElement('button');
  close.className = 'ap-x'; close.textContent = '×'; close.title = 'Close';
  close.onclick = closeAdjustPanel;
  head.appendChild(close);
  panel.appendChild(head);

  // preset row
  const pr = document.createElement('div');
  pr.className = 'ap-presets';
  Object.keys(ADJ_PRESETS).forEach(name => {
    const b = document.createElement('button');
    b.className = 'ap-preset'; b.textContent = name === 'none' ? 'Original' : name;
    b.onclick = () => {
      selected.adj = Object.assign({}, ADJ_DEFAULTS, ADJ_PRESETS[name]);
      buildAdjustPanel(slot); scheduleAdjCommit();
    };
    pr.appendChild(b);
  });
  panel.appendChild(pr);

  // geometry + B&W toggles
  const geo = document.createElement('div');
  geo.className = 'ap-geo';
  const mk = (label, fn, on) => {
    const b = document.createElement('button');
    b.className = 'ap-geo-btn' + (on ? ' on' : ''); b.innerHTML = label; b.onclick = fn; return b;
  };
  geo.appendChild(mk('⟲', () => { setAdj('rotate', ((a.rotate||0) + 270) % 360); }, false));
  geo.appendChild(mk('⟳', () => { setAdj('rotate', ((a.rotate||0) + 90) % 360); }, false));
  geo.appendChild(mk('⇋', () => { setAdj('flipH', !a.flipH); buildAdjustPanel(slot); }, a.flipH));
  geo.appendChild(mk('⥮', () => { setAdj('flipV', !a.flipV); buildAdjustPanel(slot); }, a.flipV));
  geo.appendChild(mk('B&amp;W', () => { setAdj('bw', !a.bw); buildAdjustPanel(slot); }, a.bw));
  panel.appendChild(geo);

  // slider groups
  ADJ_GROUPS.forEach(group => {
    const g = document.createElement('div'); g.className = 'ap-group';
    const t = document.createElement('div'); t.className = 'ap-group-t'; t.textContent = group.title;
    g.appendChild(t);
    group.sliders.forEach(([key, label, min, max]) => {
      const row = document.createElement('div'); row.className = 'ap-row';
      const lab = document.createElement('label'); lab.textContent = label;
      const val = document.createElement('span'); val.className = 'ap-val'; val.textContent = Math.round(a[key]);
      const rng = document.createElement('input');
      rng.type = 'range'; rng.min = min; rng.max = max; rng.value = a[key];
      if (key.endsWith('Hue')) rng.className = 'ap-hue';
      rng.oninput = () => { val.textContent = Math.round(+rng.value); setAdj(key, +rng.value, { commit:false }); };
      rng.onchange = () => { setAdj(key, +rng.value); };
      rng.ondblclick = () => { rng.value = ADJ_DEFAULTS[key]; val.textContent = Math.round(ADJ_DEFAULTS[key]); setAdj(key, ADJ_DEFAULTS[key]); };
      row.append(lab, val, rng);
      g.appendChild(row);
    });
    panel.appendChild(g);
  });

  // footer actions
  const foot = document.createElement('div'); foot.className = 'ap-foot';
  const reset = document.createElement('button');
  reset.className = 'ap-reset'; reset.textContent = 'Reset all';
  reset.onclick = () => { selected.adj = Object.assign({}, ADJ_DEFAULTS); buildAdjustPanel(slot); scheduleAdjCommit(); };
  const repl = document.createElement('button');
  repl.className = 'ap-replace'; repl.textContent = 'Replace photo';
  repl.onclick = () => { activeSlot = { spreadId: selected.spreadId, slotId: selected.slotId }; openPlacer(); };
  foot.append(reset, repl);
  panel.appendChild(foot);
}

// ---- export ----
$('#exportBtn').onclick = () => {
  toast('Rendering print files… download will start shortly');
  window.open(`/api/export/${albumId}/print`, '_blank');
};

  let _initialized = false;
  return {
    init: function(albumIdArg) {
      if (!_initialized) {
        _initialized = true;
        if (typeof albumId !== 'undefined' && albumIdArg) {
          albumId = albumIdArg;
        }
        loadAll();
      } else if (typeof albumId !== 'undefined' && albumIdArg && albumId !== albumIdArg) {
        albumId = albumIdArg;
        loadAll();
      }
    }
  };
})();
