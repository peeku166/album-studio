// Shared helpers
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

window.toast = function(msg, err = false) {
  const t = $('#toast');
  t.textContent = msg;
  t.className = 'show' + (err ? ' err' : '');
  clearTimeout(t._t);
  t._t = setTimeout(() => (t.className = ''), 2600);
};

window.api = async function(url, opts = {}) {
  const r = await fetch(url, opts);
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail || msg; } catch (e) {}
    throw new Error(msg);
  }
  return r.status === 204 ? null : r.json();
};

const App = {
  currentView: '',
  albumId: new URLSearchParams(location.search).get('album') || null,

  init() {
    window.addEventListener('hashchange', () => this.handleRoute());
    
    // Intercept navigation clicks
    document.querySelectorAll('nav a').forEach(a => {
      a.addEventListener('click', (e) => {
        const href = a.getAttribute('href');
        if (href.startsWith('#')) {
          // It's already a hash link, let it happen naturally
          return;
        }
      });
    });

    this.handleRoute();
  },

  handleRoute() {
    let hash = window.location.hash.slice(1);
    
    // Extract album id if present: #editor?album=123
    const qIndex = hash.indexOf('?');
    if (qIndex !== -1) {
      const params = new URLSearchParams(hash.slice(qIndex));
      if (params.has('album')) {
        this.albumId = params.get('album');
      }
      hash = hash.slice(0, qIndex);
    }
    
    if (!hash || !['library', 'editor', 'viewer'].includes(hash)) {
      hash = 'library';
      window.location.hash = hash;
      return;
    }

    this.showView(hash);
  },

  showView(viewName) {
    this.currentView = viewName;

    // Every screen now has its own Folio chrome, so the dark global topbar is
    // hidden across the whole app.
    document.body.classList.add('folio-active');

    // Sync the Folio chrome steps (active state + navigation) for this view.
    this.syncChrome(viewName);

    // Hide all views
    document.querySelectorAll('.view-container').forEach(el => el.classList.remove('active'));
    // Show active view
    const viewEl = document.getElementById('view-' + viewName);
    if (viewEl) viewEl.classList.add('active');

    // Update nav active state
    document.querySelectorAll('nav a').forEach(a => {
      a.classList.remove('active');
      if (a.id === 'nav-' + viewName) {
        a.classList.add('active');
      }
    });

    // Update topbar UI depending on view
    const newAlbumBtn = document.getElementById('newAlbumBtn');
    const albumTitle = document.getElementById('albumTitle');
    
    if (viewName === 'library') {
      if(newAlbumBtn) newAlbumBtn.style.display = '';
      if(albumTitle) albumTitle.style.display = 'none';
      if (window.Library) window.Library.init();
    } else {
      if(newAlbumBtn) newAlbumBtn.style.display = 'none';
      if(albumTitle) albumTitle.style.display = '';
      
      if (viewName === 'editor' && window.Editor) {
        window.Editor.init(this.albumId);
      } else if (viewName === 'viewer' && window.Viewer) {
        window.Viewer.init(this.albumId);
      }
    }
  },

  // Wire the Folio chrome steps (present on every screen) for navigation and
  // mark the active one. Editor/Album steps carry the current album id.
  syncChrome(viewName) {
    document.querySelectorAll('.folio [data-step]').forEach(el => {
      if (el.classList.contains('step')) el.classList.toggle('on', el.dataset.step === viewName);
      if (el._stepWired) return;
      el._stepWired = true;
      el.addEventListener('click', () => {
        const step = el.dataset.step;
        if (step === this.currentView) return;
        if ((step === 'editor' || step === 'viewer') && !this.albumId) {
          window.toast && window.toast('Open or create an album first', true);
          window.location.hash = 'library';
          return;
        }
        window.location.hash = this.albumId ? `${step}?album=${this.albumId}` : step;
      });
    });
  },

  setAlbum(id) {
    this.albumId = id;
    // Update hash to include album id, e.g. #editor?album=123
    window.location.hash = `${this.currentView}?album=${id}`;
  }
};

window.App = App;   // exposed so the Folio chrome steps can read the active album

window.addEventListener('DOMContentLoaded', () => {
  // editor.js / flipbook.js write the album name into the (now hidden) global
  // #albumTitle; mirror it into the themed Folio chrome on Editor + Viewer.
  const at = document.getElementById('albumTitle');
  if (at) {
    const sync = () => document.querySelectorAll('.folio .chrome-album')
      .forEach(e => { e.textContent = at.textContent; });
    new MutationObserver(sync).observe(at, { childList: true, characterData: true, subtree: true });
    sync();
  }
  App.init();
});
