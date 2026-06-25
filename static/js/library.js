window.Library = (function() {

let allPhotos = [];
let _albums = [];
let currentFilter = 'all';

// Client-side state (the backend has no fav/select columns). Persisted so a
// reload keeps your favorites and your in-album selection.
const LS_FAV = 'folio.favs', LS_SEL = 'folio.sel';
const loadSet = (k) => { try { return new Set(JSON.parse(localStorage.getItem(k) || '[]')); } catch (e) { return new Set(); } };
const saveSet = (k, s) => { try { localStorage.setItem(k, JSON.stringify([...s])); } catch (e) {} };
let favPhotos = loadSet(LS_FAV);
let selectedPhotos = loadSet(LS_SEL);

const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' };
const esc = (s) => (s || '').replace(/[&<>"]/g, c => ESC[c]);
const PER_SPREAD = 4;

const isLandscape = (p) => p.width && p.height && p.width > p.height * 1.15;
const isPortrait  = (p) => p.width && p.height && p.height > p.width * 1.15;

const FILTERS = [
  { id: 'all',       label: 'All photos' },
  { id: 'in',        label: 'In album'   },
  { id: 'fav',       label: 'Favorites'  },
  { id: 'landscape', label: 'Landscape'  },
  { id: 'portrait',  label: 'Portrait'   },
];

function filteredPhotos() {
  switch (currentFilter) {
    case 'in':        return allPhotos.filter(p => selectedPhotos.has(p.id));
    case 'fav':       return allPhotos.filter(p => favPhotos.has(p.id));
    case 'landscape': return allPhotos.filter(isLandscape);
    case 'portrait':  return allPhotos.filter(isPortrait);
    default:          return allPhotos;
  }
}

// ── rendering ────────────────────────────────────────────
function renderFilters() {
  const el = $('#libFilters');
  if (!el) return;
  el.innerHTML = FILTERS.map(f => {
    let n = '';
    if (f.id === 'in'  && selectedPhotos.size) n = `<em class="chip-n">${selectedPhotos.size}</em>`;
    if (f.id === 'fav' && favPhotos.size)      n = `<em class="chip-n">${favPhotos.size}</em>`;
    return `<button class="chip${currentFilter === f.id ? ' on' : ''}" data-filter="${f.id}">${f.label}${n}</button>`;
  }).join('');
  el.querySelectorAll('.chip').forEach(c => c.onclick = () => {
    currentFilter = c.dataset.filter;
    renderFilters();
    renderGrid();
  });
}

function renderCounts() {
  const sel = selectedPhotos.size;
  const setText = (id, v) => { const e = $('#' + id); if (e) e.textContent = v; };
  setText('libSelCount', sel);
  setText('footCount', sel);
  const fs = $('#footSpreads');
  if (fs) {
    const nSpreads = Math.max(1, Math.ceil(sel / PER_SPREAD));
    fs.textContent = sel ? `· about ${nSpreads} spread${nSpreads !== 1 ? 's' : ''}` : '';
  }
  const sub = $('#libSub');
  if (sub) sub.textContent = allPhotos.length
    ? `${allPhotos.length} photograph${allPhotos.length !== 1 ? 's' : ''} imported · ${favPhotos.size} favorite${favPhotos.size !== 1 ? 's' : ''}`
    : 'Import your photos, mark favorites, then select the ones for your album.';
  const build = $('#buildBtn');
  if (build) build.disabled = sel === 0;
}

function renderGrid() {
  const grid = $('#libGrid');
  if (!grid) return;

  if (!allPhotos.length) {
    grid.innerHTML = `
      <div class="lib-empty">
        <div class="lib-drop" id="photoDrop">
          <strong>Drop photos here</strong>
          or use <em>Import folder</em> / <em>Import files</em> above<br>
          <small>JPG · PNG · TIFF · WEBP</small>
        </div>
      </div>`;
    wirePhotoDrop();
    return;
  }

  const photos = filteredPhotos();
  if (!photos.length) {
    grid.innerHTML = `<div class="lib-empty"><p>No photos match this filter.</p></div>`;
    return;
  }

  grid.innerHTML = photos.map(p => {
    const inAlbum = selectedPhotos.has(p.id);
    const isFav = favPhotos.has(p.id);
    return `
      <figure class="photo-card${inAlbum ? ' in' : ''}${isLandscape(p) ? ' wide' : ''}" data-id="${p.id}">
        <div class="photo-card-img"><img src="/api/photos/${p.id}/thumb" loading="lazy" alt="${esc(p.filename)}"></div>
        <button class="fav-btn${isFav ? ' on' : ''}" data-fav="${p.id}" aria-label="favorite">${isFav ? '♥' : '♡'}</button>
        <div class="select-tick${inAlbum ? ' on' : ''}">${inAlbum ? '✓' : '+'}</div>
        <button class="photo-del" data-del="${p.id}" title="Remove from library">×</button>
      </figure>`;
  }).join('');

  // toggle in-album selection by clicking the card
  grid.querySelectorAll('.photo-card').forEach(card => {
    card.onclick = () => {
      const id = +card.dataset.id;
      selectedPhotos.has(id) ? selectedPhotos.delete(id) : selectedPhotos.add(id);
      saveSet(LS_SEL, selectedPhotos);
      card.classList.toggle('in');
      const tick = card.querySelector('.select-tick');
      const on = selectedPhotos.has(id);
      tick.classList.toggle('on', on); tick.textContent = on ? '✓' : '+';
      renderCounts(); renderFilters();
    };
  });
  // favorite
  grid.querySelectorAll('.fav-btn').forEach(b => b.onclick = (e) => {
    e.stopPropagation();
    const id = +b.dataset.fav;
    favPhotos.has(id) ? favPhotos.delete(id) : favPhotos.add(id);
    saveSet(LS_FAV, favPhotos);
    const on = favPhotos.has(id);
    b.classList.toggle('on', on); b.textContent = on ? '♥' : '♡';
    renderCounts(); renderFilters();
    if (currentFilter === 'fav') renderGrid();
  });
  // delete from library
  grid.querySelectorAll('.photo-del').forEach(b => b.onclick = async (e) => {
    e.stopPropagation();
    const id = +b.dataset.del;
    if (!confirm('Remove this photo from the library?')) return;
    try {
      await api('/api/photos/' + id, { method: 'DELETE' });
      selectedPhotos.delete(id); favPhotos.delete(id);
      saveSet(LS_SEL, selectedPhotos); saveSet(LS_FAV, favPhotos);
      await loadPhotos();
    } catch (err) { toast(err.message, true); }
  });
}

// ── data ─────────────────────────────────────────────────
async function loadPhotos() {
  allPhotos = await api('/api/photos');
  // prune client state for photos that no longer exist
  const ids = new Set(allPhotos.map(p => p.id));
  [...selectedPhotos].forEach(id => ids.has(id) || selectedPhotos.delete(id));
  [...favPhotos].forEach(id => ids.has(id) || favPhotos.delete(id));
  renderFilters(); renderGrid(); renderCounts();
}

async function uploadPhotos(files) {
  const imgs = files.filter(f => f.type.startsWith('image/') ||
    /\.(jpe?g|png|tiff?|webp|bmp)$/i.test(f.name));
  if (!imgs.length) return toast('No supported images found', true);
  const fd = new FormData();
  imgs.forEach(f => fd.append('files', f));
  toast(`Importing ${imgs.length} photo${imgs.length > 1 ? 's' : ''}…`);
  try {
    const res = await api('/api/photos/import', { method: 'POST', body: fd });
    toast(`Imported ${res.imported_count} photo${res.imported_count !== 1 ? 's' : ''}`);
    loadPhotos();
  } catch (e) { toast('Import failed: ' + e.message, true); }
}

async function loadTemplates() {
  const tpls = await api('/api/templates');
  const list = $('#templateList');
  if (!list) return;
  if (!tpls.length) { list.innerHTML = '<div class="empty">No templates yet. Upload a PSD design above.</div>'; return; }
  list.innerHTML = '';
  tpls.forEach(t => {
    const row = document.createElement('div');
    row.className = 'row';
    const detTag = t.detected > 0
      ? `<span class="tag">${t.detected} slot${t.detected !== 1 ? 's' : ''} detected</span>`
      : `<span class="tag warn">slots need review</span>`;
    row.innerHTML = `
      <div class="meta">
        <div class="name">${esc(t.name)} ${detTag}</div>
        <div class="det">${t.width_px}×${t.height_px}px · ${t.dpi} DPI · ${(t.slots||[]).length} total slots</div>
      </div>
      <button class="btn ghost danger" data-id="${t.id}">Delete</button>`;
    list.appendChild(row);
  });
  $$('#templateList .danger').forEach(b => b.onclick = async () => {
    await api('/api/templates/' + b.dataset.id, { method: 'DELETE' });
    loadTemplates();
  });
}

async function uploadPSD(files) {
  const psd = files.find(f => /\.(psd|psb)$/i.test(f.name));
  if (!psd) return toast('Please choose a .psd file', true);
  const fd = new FormData();
  fd.append('file', psd);
  toast('Converting PSD… this can take a moment for large files');
  try {
    const res = await api('/api/templates/upload', { method: 'POST', body: fd });
    toast(`Template ready — ${res.detected_slots} of ${res.total_slots} slots auto-detected`);
    loadTemplates();
  } catch (e) { toast('PSD conversion failed: ' + e.message, true); }
}

async function loadAlbums() {
  _albums = await api('/api/albums');
  const list = $('#albumList');
  if (!list) return;
  if (!_albums.length) { list.innerHTML = '<div class="empty">No albums yet. Click “New album” to start.</div>'; return; }
  list.innerHTML = '';
  _albums.forEach(a => {
    const row = document.createElement('div');
    row.className = 'row';
    row.innerHTML = `
      <div class="meta">
        <div class="name">${esc(a.name)}</div>
        <div class="det">${a.spread_count} spread${a.spread_count !== 1 ? 's' : ''} · ${a.dpi} DPI</div>
      </div>
      <a class="btn" href="#editor?album=${a.id}">Open editor</a>
      <a class="btn ghost" href="#viewer?album=${a.id}">Digital album</a>
      <button class="btn ghost danger" data-id="${a.id}">Delete</button>`;
    list.appendChild(row);
  });
  $$('#albumList .danger').forEach(b => b.onclick = async () => {
    if (!confirm('Delete this album? Photos and templates are kept.')) return;
    await api('/api/albums/' + b.dataset.id, { method: 'DELETE' });
    loadAlbums();
  });
}

// ── album creation modals (unchanged logic) ──────────────
const modal        = $('#albumModal');
const typeModal    = $('#albumTypeModal');
const manualModal  = $('#manualAlbumModal');
const psdModal     = $('#psdAlbumModal');
let albumSortDesc = true;
let albumSelected = new Set();

function renderAlbumPicker() {
  const container = $('#albumPhotoPicker');
  container.innerHTML = '';
  let sorted = [...allPhotos];
  if (!albumSortDesc) sorted.reverse();
  sorted.forEach(p => {
    const el = document.createElement('div');
    const isSel = albumSelected.has(p.id);
    el.style.backgroundImage = `url('/api/photos/${p.id}/thumb')`;
    el.style.height = '80px';
    el.style.backgroundSize = 'cover';
    el.style.backgroundPosition = 'center';
    el.style.cursor = 'pointer';
    el.style.borderRadius = '4px';
    el.style.boxSizing = 'border-box';
    el.style.border = isSel ? '3px solid var(--accent)' : '1px solid var(--line)';
    el.style.opacity = isSel ? '1.0' : '0.7';
    el.onclick = () => {
      albumSelected.has(p.id) ? albumSelected.delete(p.id) : albumSelected.add(p.id);
      renderAlbumPicker();
    };
    container.appendChild(el);
  });
  $('#albumPhotoCount').textContent = `${albumSelected.size} photos selected`;
}

$('#albumSortDate').onclick = () => {
  albumSortDesc = !albumSortDesc;
  $('#albumSortDate').textContent = albumSortDesc ? 'Sort: Newest' : 'Sort: Oldest';
  renderAlbumPicker();
};
$('#albumSelectAll').onclick = () => {
  if (albumSelected.size === allPhotos.length && allPhotos.length > 0) albumSelected.clear();
  else allPhotos.forEach(p => albumSelected.add(p.id));
  renderAlbumPicker();
};

function openTypeModal() { typeModal.classList.add('show'); }
$('#albumTypeCancel').onclick = () => typeModal.classList.remove('show');

$('#typeSmartBtn').onclick = () => {
  typeModal.classList.remove('show');
  albumSelected = new Set(selectedPhotos);   // seed from library selection
  renderAlbumPicker();
  modal.classList.add('show');
  $('#albumName').focus();
};
$('#typeManualBtn').onclick = () => {
  typeModal.classList.remove('show');
  manualModal.classList.add('show');
  $('#manualAlbumName').focus();
};
$('#manualAlbumCancel').onclick = () => manualModal.classList.remove('show');
$('#manualAlbumCreate').onclick = async () => {
  const name = $('#manualAlbumName').value.trim();
  if (!name) return toast('Give the album a name', true);
  const dpi = parseInt($('#manualAlbumDpi').value, 10);
  try {
    const res = await api('/api/albums', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, dpi }),
    });
    manualModal.classList.remove('show');
    $('#manualAlbumName').value = '';
    toast('Album created — add spreads in the editor');
    loadAlbums();
    window.location.hash = '#editor?album=' + res.id;
  } catch (e) { toast(e.message, true); }
};

$('#typePsdBtn').onclick = async () => {
  typeModal.classList.remove('show');
  try {
    const tpls = await api('/api/templates');
    const psdTpls = tpls.filter(t => t.source !== 'auto' && t.source !== 'smart-auto');
    if (!psdTpls.length) { toast('No PSD templates uploaded yet', true); return; }
    const sel = $('#psdAlbumTemplate');
    sel.innerHTML = '';
    psdTpls.forEach(t => {
      const o = document.createElement('option');
      o.value = t.id;
      o.textContent = `${t.name}  (${t.width_px}×${t.height_px})`;
      sel.appendChild(o);
    });
    psdModal.classList.add('show');
    $('#psdAlbumName').focus();
  } catch (e) { toast(e.message, true); }
};
$('#psdAlbumCancel').onclick = () => psdModal.classList.remove('show');
$('#psdAlbumCreate').onclick = async () => {
  const name = $('#psdAlbumName').value.trim();
  if (!name) return toast('Give the album a name', true);
  const dpi  = parseInt($('#psdAlbumDpi').value, 10);
  const tid  = parseInt($('#psdAlbumTemplate').value, 10);
  try {
    const album = await api('/api/albums', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, dpi }),
    });
    await api(`/api/albums/${album.id}/spreads`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(tid),
    });
    psdModal.classList.remove('show');
    $('#psdAlbumName').value = '';
    toast('Album created with PSD spread');
    loadAlbums();
    window.location.hash = '#editor?album=' + album.id;
  } catch (e) { toast(e.message, true); }
};

$('#albumCancel').onclick = () => modal.classList.remove('show');
$('#albumCreate').onclick = async () => {
  const name = $('#albumName').value.trim();
  if (!name) return toast('Give the album a name', true);
  if (albumSelected.size === 0) return toast('Select at least one photo', true);
  const dpi = parseInt($('#albumDpi').value, 10);
  const size_id = $('#albumSize').value;
  const photos_per_page = parseInt($('#albumPhotosPerPage').value, 10);
  let sorted = [...allPhotos];
  if (!albumSortDesc) sorted.reverse();
  const photo_ids = sorted.map(p => p.id).filter(id => albumSelected.has(id));
  $('#albumCreate').textContent = 'Generating...';
  $('#albumCreate').disabled = true;
  try {
    const res = await api('/api/albums/smart', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, dpi, size_id, photos_per_page, photo_ids, palette_id: 'cloud-white' }),
    });
    modal.classList.remove('show');
    $('#albumName').value = '';
    toast('Smart Album created!');
    loadAlbums();
    window.location.hash = '#editor?album=' + res.id;
  } catch (err) {
    toast(err.message, true);
  } finally {
    $('#albumCreate').textContent = 'Create Smart Album';
    $('#albumCreate').disabled = false;
  }
};

const autoModal = $('#autoTplModal');
$('#openAutoTplBtn').onclick = () => { autoModal.classList.add('show'); $('#autoTplName').focus(); };
$('#autoTplCancel').onclick = () => autoModal.classList.remove('show');
$('#autoTplCreate').onclick = async () => {
  const name = $('#autoTplName').value.trim();
  if (!name) return toast('Give the template a name', true);
  const palette_id = $('#autoTplPalette').value;
  const layout_id = $('#autoTplLayout').value;
  const size_id = $('#autoTplSize').value;
  const effect = $('#autoTplEffect').value || null;
  const dpi = parseInt($('#autoTplDpi').value, 10);
  try {
    await api('/api/templates/auto', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, palette_id, layout_id, size_id, effect, dpi }),
    });
    autoModal.classList.remove('show');
    $('#autoTplName').value = '';
    toast('Auto-Template generated');
    loadTemplates();
  } catch (e) {
    toast('Failed to generate template: ' + e.message, true);
  }
};

// ── drop-zone wiring ─────────────────────────────────────
function wireDrop(dropEl, onFiles) {
  if (!dropEl || dropEl._wired) return;
  dropEl._wired = true;
  dropEl.addEventListener('dragover', e => { e.preventDefault(); dropEl.classList.add('over'); });
  dropEl.addEventListener('dragleave', () => dropEl.classList.remove('over'));
  dropEl.addEventListener('drop', e => {
    e.preventDefault(); dropEl.classList.remove('over');
    onFiles([...e.dataTransfer.files]);
  });
}
function wirePhotoDrop() {
  const dz = $('#photoDrop');
  if (dz) { dz.onclick = () => $('#photoInputFiles').click(); wireDrop(dz, uploadPhotos); }
}

// ── chrome step navigation ───────────────────────────────
function wireSteps() {
  $$('.folio .step').forEach(s => s.onclick = () => {
    const step = s.dataset.step;
    if (step === 'library') return;
    const albumId = (window.App && window.App.albumId) || (_albums[0] && _albums[0].id);
    if (!albumId) return toast('Open or create an album first', true);
    window.location.hash = `#${step}?album=${albumId}`;
  });
}

  let _initialized = false;
  return {
    init: function() {
      if (!_initialized) {
        _initialized = true;

        // import
        $('#pickFolder').onclick = () => $('#photoInput').click();
        $('#pickFiles').onclick  = () => $('#photoInputFiles').click();
        $('#photoInput').onchange      = e => uploadPhotos([...e.target.files]);
        $('#photoInputFiles').onchange = e => uploadPhotos([...e.target.files]);
        wireDrop($('#libGrid'), uploadPhotos);

        // PSD / templates
        $('#psdDrop').onclick = () => $('#psdInput').click();
        $('#psdInput').onchange = e => uploadPSD([...e.target.files]);
        wireDrop($('#psdDrop'), uploadPSD);

        // chrome actions
        $('#folioNewAlbum').onclick = openTypeModal;
        $('#buildBtn').onclick = () => {
          if (!selectedPhotos.size) return toast('Select photos for the album first', true);
          albumSelected = new Set(selectedPhotos);
          renderAlbumPicker();
          modal.classList.add('show');
          $('#albumName').focus();
        };
        $('#openTemplatesBtn').onclick = () => { loadTemplates(); $('#templatesModal').classList.add('show'); };
        $('#templatesClose').onclick   = () => $('#templatesModal').classList.remove('show');
        $('#openAlbumsBtn').onclick    = () => { loadAlbums(); $('#albumsModal').classList.add('show'); };
        $('#albumsClose').onclick      = () => $('#albumsModal').classList.remove('show');

        // backdrop click closes the secondary modals
        ['templatesModal', 'albumsModal'].forEach(id => {
          const m = $('#' + id);
          if (m) m.addEventListener('click', e => { if (e.target === m) m.classList.remove('show'); });
        });

        wireSteps();
      }
      loadPhotos();
      loadAlbums();
    }
  };
})();
