import React, { useEffect, useMemo, useState } from 'react';
import { Menu, Moon, Search, Sun, LogOut, ShieldCheck } from 'lucide-react';
import { useAppContext } from '../lib/authContext';

export interface NavItemSpec {
  id: string;
  label: string;
  icon: React.ReactNode;
  badge?: number | string;
  badgeTone?: 'danger' | 'warn' | 'accent';
}

export interface SearchHit {
  id: string;
  group: string;
  title: string;
  subtitle?: string;
  statusText?: string;
  onSelect: () => void;
}

interface ConsoleShellProps {
  consoleKind: 'owner' | 'admin';
  brandTitle: string;
  brandSubtitle: string;
  navItems: NavItemSpec[];
  activeTab: string;
  onTabChange: (tabId: string) => void;
  roleLabel: string;
  userName: string;
  userEmail: string;
  sidebarFooterTitle: string;
  sidebarFooterDesc: string;
  searchPlaceholder: string;
  searchHits: SearchHit[];
  topRightExtra?: React.ReactNode;
  onSignOut: () => void;
  children: React.ReactNode;
}

export const ConsoleShell: React.FC<ConsoleShellProps> = ({
  consoleKind,
  brandTitle,
  brandSubtitle,
  navItems,
  activeTab,
  onTabChange,
  roleLabel,
  userName,
  userEmail,
  sidebarFooterTitle,
  sidebarFooterDesc,
  searchPlaceholder,
  searchHits,
  topRightExtra,
  onSignOut,
  children,
}) => {
  const { theme, toggleTheme } = useAppContext();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [profileOpen, setProfileOpen] = useState(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setSearchOpen(true);
      } else if (e.key === 'Escape') {
        setSearchOpen(false);
        setProfileOpen(false);
        setDrawerOpen(false);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const filteredHits = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const list = q
      ? searchHits.filter(
          h =>
            h.title.toLowerCase().includes(q) ||
            (h.subtitle || '').toLowerCase().includes(q) ||
            h.group.toLowerCase().includes(q)
        )
      : searchHits.slice(0, 12);
    return list.slice(0, 20);
  }, [searchHits, searchQuery]);

  const initials = (userName || 'U')
    .split(/\s+/)
    .map(w => w[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();

  return (
    <div className="admin-layout" data-console={consoleKind}>
      <aside className={`admin-sidebar ${drawerOpen ? 'mobile-open' : ''}`}>
        <div className="sidebar-brand">
          <div
            style={{
              width: 34,
              height: 34,
              borderRadius: 'var(--radius-sm)',
              background: 'var(--accent-primary)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: '#fff',
              fontWeight: 700,
              flexShrink: 0,
            }}
          >
            <ShieldCheck size={18} />
          </div>
          <div>
            <div style={{ fontWeight: 700, fontSize: 15, color: 'var(--sidebar-text-active)', fontFamily: 'var(--font-display)' }}>
              {brandTitle}
            </div>
            <div style={{ fontSize: 10.5, color: 'var(--sidebar-text)', letterSpacing: '0.06em', textTransform: 'uppercase' }}>
              {brandSubtitle}
            </div>
          </div>
        </div>

        <nav className="sidebar-nav" style={{ flex: 1 }}>
          {navItems.map(item => (
            <button
              key={item.id}
              type="button"
              className={`nav-item ${activeTab === item.id ? 'active' : ''}`}
              onClick={() => {
                onTabChange(item.id);
                setDrawerOpen(false);
              }}
              style={{ width: '100%', textAlign: 'left', background: 'none', border: 'none', cursor: 'pointer' }}
            >
              {item.icon}
              <span style={{ flex: 1 }}>{item.label}</span>
              {item.badge !== undefined && Number(item.badge) > 0 && (
                <span
                  className="nav-badge"
                  style={
                    item.badgeTone === 'danger'
                      ? { background: 'var(--accent-rose-bg)', color: 'var(--accent-rose)', borderColor: 'var(--accent-rose-border)' }
                      : item.badgeTone === 'warn'
                      ? { background: 'var(--accent-amber-bg)', color: 'var(--accent-amber)', borderColor: 'var(--accent-amber-border)' }
                      : undefined
                  }
                >
                  {item.badge}
                </span>
              )}
            </button>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="sidebar-status-card">
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4 }}>
              <span className="badge badge-active" style={{ fontSize: 10 }}>
                {roleLabel}
              </span>
            </div>
            <div style={{ fontWeight: 600, fontSize: 12.5, color: 'var(--sidebar-text-active)' }}>{sidebarFooterTitle}</div>
            <div style={{ fontSize: 11, color: 'var(--sidebar-text)', marginTop: 2, lineHeight: 1.4 }}>
              {sidebarFooterDesc}
            </div>
          </div>
        </div>
      </aside>

      {drawerOpen && (
        <div
          className="sidebar-backdrop active"
          onClick={() => setDrawerOpen(false)}
          style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.55)', zIndex: 45 }}
        />
      )}

      {searchOpen && <div className="gs-react-backdrop" onClick={() => setSearchOpen(false)} />}

      <div className="admin-main-wrapper">
        <header className="admin-topbar">
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, flex: 1 }}>
            <button
              type="button"
              className="mobile-nav-toggle"
              onClick={() => setDrawerOpen(v => !v)}
              aria-label="Toggle Navigation"
            >
              <Menu size={18} />
            </button>

            <div className="global-search-wrapper" style={{ position: 'relative', zIndex: searchOpen ? 70 : 10, maxWidth: 420, width: '100%' }}>
              <div className="search-box-container">
                <Search size={15} style={{ color: 'var(--text-muted)', flexShrink: 0 }} />
                <input
                  type="text"
                  value={searchQuery}
                  onFocus={() => setSearchOpen(true)}
                  onChange={e => {
                    setSearchQuery(e.target.value);
                    if (!searchOpen) setSearchOpen(true);
                  }}
                  placeholder={searchPlaceholder}
                  style={{ width: '100%', background: 'transparent', border: 'none', color: 'var(--text-primary)', outline: 'none', fontSize: 13 }}
                />
                <span className="search-kbd">Ctrl K</span>
              </div>

              {searchOpen && (
                <div className="global-search-panel open" style={{ display: 'block' }}>
                  <div className="gs-header">
                    <span>
                      {searchQuery.trim()
                        ? `Results for "${searchQuery}" (${filteredHits.length})`
                        : `Quick Jump (${filteredHits.length})`}
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        setSearchOpen(false);
                        setSearchQuery('');
                      }}
                      style={{ background: 'none', border: 'none', color: 'var(--text-muted)', cursor: 'pointer', fontSize: 11.5 }}
                    >
                      Esc to close
                    </button>
                  </div>
                  <div className="gs-results-scroll">
                    {filteredHits.length === 0 ? (
                      <div className="gs-empty">No matches for &ldquo;{searchQuery}&rdquo;.</div>
                    ) : (
                      filteredHits.map(hit => (
                        <button
                          key={hit.id}
                          type="button"
                          className="gs-item"
                          onClick={() => {
                            hit.onSelect();
                            setSearchOpen(false);
                          }}
                        >
                          <div className="gs-item-left">
                            <div className="gs-item-badge">{hit.group.slice(0, 2).toUpperCase()}</div>
                            <div className="gs-item-main">
                              <div className="gs-item-title">{hit.title}</div>
                              {hit.subtitle && <div className="gs-item-sub">{hit.subtitle}</div>}
                            </div>
                          </div>
                          {hit.statusText && <span className="badge badge-completed">{hit.statusText}</span>}
                        </button>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>

          <div className="topbar-right-controls" style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            {topRightExtra}

            <button type="button" className="theme-toggle-btn" onClick={toggleTheme} title="Toggle Light/Dark Theme">
              {theme === 'dark' ? <Sun size={14} /> : <Moon size={14} />}
              <span>{theme === 'dark' ? 'Light' : 'Dark'}</span>
            </button>

            <div style={{ position: 'relative' }}>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => setProfileOpen(v => !v)}
                style={{ padding: '5px 10px', gap: 8 }}
              >
                <span
                  style={{
                    width: 24,
                    height: 24,
                    borderRadius: 4,
                    background: 'var(--accent-primary)',
                    color: '#fff',
                    fontSize: 11,
                    fontWeight: 700,
                    display: 'inline-flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                  }}
                >
                  {initials}
                </span>
                <span style={{ fontSize: 12.5, fontWeight: 600 }}>{userName}</span>
              </button>

              {profileOpen && (
                <div
                  className="profile-dropdown-menu open"
                  style={{
                    position: 'absolute',
                    right: 0,
                    top: 'calc(100% + 6px)',
                    minWidth: 230,
                    background: 'var(--bg-card)',
                    border: '1px solid var(--border-medium)',
                    borderRadius: 'var(--radius-md)',
                    boxShadow: 'var(--shadow-lg)',
                    padding: 12,
                    zIndex: 80,
                  }}
                >
                  <div style={{ paddingBottom: 10, borderBottom: '1px solid var(--border-subtle)', marginBottom: 8 }}>
                    <div style={{ fontWeight: 700, fontSize: 13 }}>{userName}</div>
                    <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{userEmail}</div>
                    <span className="badge badge-active" style={{ marginTop: 6, fontSize: 10 }}>
                      {roleLabel}
                    </span>
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    style={{ width: '100%', justifyContent: 'flex-start', color: 'var(--accent-rose)' }}
                    onClick={() => {
                      setProfileOpen(false);
                      onSignOut();
                    }}
                  >
                    <LogOut size={14} />
                    <span>Sign Out</span>
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        <main className="admin-content">{children}</main>
      </div>
    </div>
  );
};
