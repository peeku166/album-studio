window.Viewer = (function() {
let albumId = null;
let pageFlip = null;

async function loadAlbumList() {
  const albums = await api('/api/albums');
  const picker = $('#albumPicker');
  picker.innerHTML = '';
  albums.forEach(a => {
    const o = document.createElement('option');
    o.value = a.id; o.textContent = `${a.name} (${a.spread_count} spreads)`;
    picker.appendChild(o);
  });
  if (!albumId && albums.length) albumId = albums[0].id;
  if (albumId) picker.value = albumId;
  picker.onchange = () => { albumId = picker.value; window.location.hash = '#viewer?album=' + albumId; };
  return albums;
}

function pageSize(aspect) {
  // fit the book into the stage while keeping correct proportions
  const stage = document.querySelector('.book-stage');
  const maxH = stage.clientHeight - 40;
  const maxW = (stage.clientWidth - 60) / 2;   // a single page is half the spread
  let h = maxH, w = h * aspect;
  if (w > maxW) { w = maxW; h = w / aspect; }
  return { w: Math.floor(w), h: Math.floor(h) };
}

async function initBook() {
  if (!albumId) { $('#centerMsg').textContent = 'No album selected.'; return; }
  $('#nav-editor').href = '#editor?album=' + albumId;

  let data;
  try { data = await api(`/api/export/${albumId}/flipbook`); }
  catch (e) { $('#centerMsg').textContent = 'Could not load album: ' + e.message; return; }

  $('#albumTitle').textContent = data.album;
  if (!data.pages.length) {
    $('#centerMsg').textContent = 'This album has no spreads yet. Build it in the editor first.';
    return;
  }
  $('#centerMsg').style.display = 'none';
  $('#controls').style.display = 'flex';

  if (pageFlip) { try { pageFlip.destroy(); } catch(e) {} pageFlip = null; }

  const { w, h } = pageSize(data.page_aspect || 0.72);
  // page-flip's destroy() removes the #flip node from the DOM, so on a repeat
  // visit (or after a resize re-init) it's gone. Recreate a fresh one inside
  // the stage rather than assuming it persists.
  let el = document.getElementById('flip');
  if (!el) {
    el = document.createElement('div');
    el.id = 'flip';
    const stage = document.querySelector('.book-stage');
    stage.insertBefore(el, $('#centerMsg'));
  }
  el.innerHTML = '';

  pageFlip = new St.PageFlip(el, {
    width: w, height: h,
    size: 'fixed',
    minWidth: 280, minHeight: 380,
    drawShadow: true,
    maxShadowOpacity: 0.5,
    showCover: false,
    flippingTime: 700,
    usePortrait: true,
    mobileScrollSupport: false,
  });

  pageFlip.loadFromImages(data.pages);

  const total = pageFlip.getPageCount();
  const updateNo = () => {
    const cur = pageFlip.getCurrentPageIndex() + 1;
    $('#pageno').textContent = `Page ${cur} – ${Math.min(cur + 1, total)} of ${total}`;
  };
  pageFlip.on('flip', updateNo);
  updateNo();

  $('#prev').onclick = () => pageFlip.flipPrev();
  $('#next').onclick = () => pageFlip.flipNext();
  document.addEventListener('keydown', e => {
    if (e.key === 'ArrowLeft') pageFlip.flipPrev();
    if (e.key === 'ArrowRight') pageFlip.flipNext();
  });
}

$('#fsBtn').onclick = () => {
  const shell = document.querySelector('.viewer-shell');
  if (!document.fullscreenElement) shell.requestFullscreen?.();
  else document.exitFullscreen?.();
};

let resizeT;
window.addEventListener('resize', () => {
  clearTimeout(resizeT);
  resizeT = setTimeout(() => { if (pageFlip) { pageFlip.destroy?.(); initBook(); } }, 300);
});

  return {
    init: function(albumIdArg) {
      if (albumIdArg) albumId = albumIdArg;
      (async () => { await loadAlbumList(); initBook(); })();
    }
  };
})();
