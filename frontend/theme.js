(function() {
  const THEME_KEY = 'proctorlite_theme';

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

  function updateToggleButtons(theme) {
    const buttons = document.querySelectorAll('.theme-toggle-btn, #themeToggleBtn');
    buttons.forEach(btn => {
      if (theme === 'dark') {
        btn.innerHTML = `<span style="font-size: 15px;">☀️</span> <span>Light Mode</span>`;
        btn.setAttribute('title', 'Switch to Light Mode');
      } else {
        btn.innerHTML = `<span style="font-size: 15px;">🌙</span> <span>Dark Mode</span>`;
        btn.setAttribute('title', 'Switch to Dark Mode');
      }
    });
  }

  function applyWhiteLabelBranding() {
    try {
      const raw = localStorage.getItem('proctor_tenant_branding');
      if (!raw) return;
      const b = JSON.parse(raw);
      if (b.primary_color) {
        document.documentElement.style.setProperty('--accent-indigo', b.primary_color);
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
  });

  window.proctorTheme = {
    getSavedTheme,
    applyTheme,
    toggleTheme,
    applyWhiteLabelBranding
  };
})();
