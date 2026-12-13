(function() {
  const THEME_KEY = 'proctorlite_theme';
  let toastTimer = null;

  function getSavedTheme() {
    return localStorage.getItem(THEME_KEY) || 'dark';
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute('data-theme', theme);
    document.body?.setAttribute('data-theme', theme);
    localStorage.setItem(THEME_KEY, theme);
    updateToggleButtons(theme);
  }

  function toggleTheme() {
    const current = getSavedTheme();
    const nextTheme = current === 'dark' ? 'light' : 'dark';
    applyTheme(nextTheme);
  }

  const SUN_SVG = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/></svg>';
  const MOON_SVG = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>';

  function updateToggleButtons(theme) {
    const buttons = document.querySelectorAll('.theme-toggle-btn, #themeToggleBtn');
    buttons.forEach(btn => {
      if (theme === 'dark') {
        btn.innerHTML = `${SUN_SVG}<span>Light</span>`;
        btn.setAttribute('title', 'Switch to Light Mode');
      } else {
        btn.innerHTML = `${MOON_SVG}<span>Dark</span>`;
        btn.setAttribute('title', 'Switch to Dark Mode');
      }
    });
  }

  function applyWhiteLabelBranding() {
    if (document.documentElement.getAttribute('data-console') === 'owner') return;
    try {
      const raw = localStorage.getItem('proctor_tenant_branding');
      if (!raw) return;
      const b = JSON.parse(raw);
      if (b.primary_color) {
        document.documentElement.style.setProperty('--accent-indigo', b.primary_color);
        document.documentElement.style.setProperty('--accent-primary', b.primary_color);
        document.documentElement.style.setProperty('--sidebar-accent', b.primary_color);
        document.documentElement.style.setProperty('--border-focus', b.primary_color);
      }
      if (b.institution_name) {
        document.querySelectorAll('[data-brand-name]').forEach(el => {
          el.textContent = b.institution_name;
        });
      }
      if (b.tagline) {
        document.querySelectorAll('[data-brand-tagline]').forEach(el => {
          el.textContent = b.tagline;
        });
      }
    } catch (e) {}
  }

  function showToast(message, variant = 'success') {
    let toast = document.getElementById('proctorGlobalToast');
    if (!toast) {
      toast = document.createElement('div');
      toast.id = 'proctorGlobalToast';
      toast.className = 'proctor-toast';
      toast.setAttribute('role', 'status');
      toast.addEventListener('click', () => toast.classList.remove('show'));
      document.body.appendChild(toast);
    }
    const checkIcon = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="var(--accent-emerald)" stroke-width="2.4"><polyline points="20 6 9 17 4 12"/></svg>';
    const errIcon = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="var(--accent-rose)" stroke-width="2.4"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>';
    const infoIcon = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="var(--accent-primary)" stroke-width="2.4"><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>';
    const icon = variant === 'error' ? errIcon : (variant === 'info' ? infoIcon : checkIcon);

    toast.className = `proctor-toast show ${variant}`;
    toast.innerHTML = '';
    const iconSpan = document.createElement('span');
    iconSpan.style.display = 'inline-flex';
    iconSpan.innerHTML = icon;
    const textSpan = document.createElement('span');
    textSpan.textContent = String(message || '');
    toast.appendChild(iconSpan);
    toast.appendChild(textSpan);

    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove('show'), 4000);
  }

  function initActiveUX() {
    // Responsive mobile sidebar drawer
    const sidebar = document.querySelector('.admin-sidebar');
    const toggleBtn = document.getElementById('mobileSidebarToggleBtn');
    const backdrop = document.getElementById('sidebarBackdrop');

    const closeDrawer = () => {
      sidebar?.classList.remove('mobile-open');
      backdrop?.classList.remove('active');
    };

    toggleBtn?.addEventListener('click', () => {
      sidebar?.classList.toggle('mobile-open');
      backdrop?.classList.toggle('active');
    });
    backdrop?.addEventListener('click', closeDrawer);
    sidebar?.querySelectorAll('.nav-item').forEach(item => {
      item.addEventListener('click', () => {
        if (window.innerWidth <= 1024) closeDrawer();
      });
    });

    // Global Cmd/Ctrl + K search shortcut & Escape to dismiss active UI layers
    document.addEventListener('keydown', (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        const searchInput = document.getElementById('globalSearchInput') || document.getElementById('topSearchInput');
        if (searchInput) {
          e.preventDefault();
          searchInput.focus();
          searchInput.select();
        }
      }
      if (e.key === 'Escape') {
        closeDrawer();
        document.querySelectorAll('.profile-dropdown-menu.open').forEach(m => m.classList.remove('open'));
        const adminMenu = document.getElementById('adminProfileMenu');
        if (adminMenu) adminMenu.style.display = 'none';
        document.body.classList.remove('global-search-active');
        document.querySelectorAll('.global-search-panel.open').forEach(p => p.classList.remove('open'));
        document.querySelectorAll('.modal-overlay.active').forEach(m => {
          // Keep mandatory auth gates locked until signed in
          if (m.id === 'ownerLoginModal' || m.id === 'adminLoginModal') return;
          m.classList.remove('active');
        });
      }
    });

    // Backdrop click closes dismissible modals
    document.querySelectorAll('.modal-overlay').forEach(overlay => {
      if (overlay.id === 'ownerLoginModal' || overlay.id === 'adminLoginModal' || overlay.id === 'verificationWaitingModal') return;
      overlay.addEventListener('click', (e) => {
        if (e.target === overlay) overlay.classList.remove('active');
      });
    });
  }

  // Initial immediate application
  const initial = getSavedTheme();
  document.documentElement.setAttribute('data-theme', initial);
  applyWhiteLabelBranding();

  window.addEventListener('DOMContentLoaded', () => {
    applyTheme(getSavedTheme());
    applyWhiteLabelBranding();
    document.querySelectorAll('.theme-toggle-btn, #themeToggleBtn').forEach(btn => {
      btn.addEventListener('click', toggleTheme);
    });
    initActiveUX();
  });

  window.proctorTheme = {
    getSavedTheme,
    applyTheme,
    toggleTheme,
    applyWhiteLabelBranding
  };
  function bindGlobalSearch(config) {
    const { input, panel, backdrop, getResults, onSelect } = config || {};
    if (!input || !panel) return null;

    let activeIndex = -1;
    let flattenedItems = [];

    const escapeTxt = (val) => String(val ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');

    const close = () => {
      panel.classList.remove('open');
      document.body.classList.remove('global-search-active');
      activeIndex = -1;
    };

    const highlightItem = (idx) => {
      const nodes = panel.querySelectorAll('.gs-item');
      nodes.forEach((n, i) => n.classList.toggle('active', i === idx));
      if (nodes[idx]) nodes[idx].scrollIntoView({ block: 'nearest' });
    };

    const render = () => {
      const q = (input.value || '').trim();
      const groups = (typeof getResults === 'function' ? getResults(q) : []) || [];
      flattenedItems = [];
      groups.forEach(g => {
        (g.items || []).forEach(it => flattenedItems.push(it));
      });

      const headerTitle = q
        ? `Search results for "${escapeTxt(q)}" (${flattenedItems.length})`
        : `Quick Jump & Recent Items (${flattenedItems.length})`;

      let bodyHtml = '';
      if (flattenedItems.length === 0) {
        bodyHtml = `<div class="gs-empty">No matching records found for <strong>"${escapeTxt(q)}"</strong>.</div>`;
      } else {
        let itemCursor = 0;
        bodyHtml = groups.map(g => {
          if (!g.items || g.items.length === 0) return '';
          const rows = g.items.map(it => {
            const idx = itemCursor++;
            const badgeTag = it.statusText
              ? `<span class="badge ${escapeTxt(it.badgeClass || 'badge-completed')}">${escapeTxt(it.statusText)}</span>`
              : '';
            return `
              <button type="button" class="gs-item" data-gs-index="${idx}">
                <div class="gs-item-left">
                  <div class="gs-item-badge">${escapeTxt(it.iconText || '•')}</div>
                  <div class="gs-item-main">
                    <div class="gs-item-title">${escapeTxt(it.title)}</div>
                    <div class="gs-item-sub">${escapeTxt(it.subtitle || '')}</div>
                  </div>
                </div>
                <div class="gs-item-right">
                  ${badgeTag}
                  <span style="font-size: 11px; color: var(--text-muted); font-family: var(--font-mono);">Open</span>
                </div>
              </button>
            `;
          }).join('');
          return `<div class="gs-group-title">${escapeTxt(g.group)}</div>${rows}`;
        }).join('');
      }

      panel.innerHTML = `
        <div class="gs-header">
          <span>${headerTitle}</span>
          <div style="display:flex; align-items:center; gap:8px;">
            ${q ? '<button type="button" id="gsClearBtn" style="background:none; border:none; color:var(--accent-primary-text); font-size:11.5px; font-weight:600; cursor:pointer;">Clear</button>' : ''}
            <span style="color:var(--text-muted); font-family:var(--font-mono); font-size:10.5px;">Esc to close</span>
          </div>
        </div>
        <div class="gs-results-scroll">${bodyHtml}</div>
      `;

      panel.querySelector('#gsClearBtn')?.addEventListener('click', (e) => {
        e.stopPropagation();
        input.value = '';
        input.focus();
        render();
      });

      panel.querySelectorAll('.gs-item').forEach(btn => {
        btn.addEventListener('click', () => {
          const idx = parseInt(btn.getAttribute('data-gs-index'), 10);
          const item = flattenedItems[idx];
          if (item && typeof onSelect === 'function') onSelect(item);
          close();
        });
      });

      activeIndex = flattenedItems.length > 0 ? 0 : -1;
      highlightItem(activeIndex);
    };

    const open = () => {
      document.body.classList.add('global-search-active');
      panel.classList.add('open');
      render();
    };

    input.addEventListener('focus', open);
    input.addEventListener('input', () => {
      if (!panel.classList.contains('open')) open();
      else render();
    });

    input.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        close();
        input.blur();
        return;
      }
      if (!panel.classList.contains('open') || flattenedItems.length === 0) return;
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        activeIndex = (activeIndex + 1) % flattenedItems.length;
        highlightItem(activeIndex);
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        activeIndex = (activeIndex - 1 + flattenedItems.length) % flattenedItems.length;
        highlightItem(activeIndex);
      } else if (e.key === 'Enter') {
        e.preventDefault();
        const chosen = flattenedItems[activeIndex >= 0 ? activeIndex : 0];
        if (chosen && typeof onSelect === 'function') onSelect(chosen);
        close();
        input.blur();
      }
    });

    backdrop?.addEventListener('click', close);
    document.addEventListener('click', (e) => {
      if (!panel.classList.contains('open')) return;
      if (!panel.contains(e.target) && e.target !== input && !e.target.closest('.global-search-wrapper')) {
        close();
      }
    });

    return { open, close, refresh: render };
  }

  window.proctorUI = {
    toast: showToast,
    bindGlobalSearch
  };
})();
