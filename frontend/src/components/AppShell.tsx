import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import { api } from '../api/client';
import { useTheme } from '../context/ThemeContext';
import { Brand } from './Brand';
import { Icon } from './Icon';

type IconName = 'file' | 'clock' | 'chart' | 'settings';
const links: { to: string; label: string; icon: IconName }[] = [
  { to: '/app/analyze', label: 'Analyser', icon: 'file' },
  { to: '/app/history', label: 'Historique', icon: 'clock' },
  { to: '/app/evaluation', label: 'Fiabilité du modèle', icon: 'chart' },
  { to: '/app/settings', label: 'Réglages', icon: 'settings' },
];
const primaryLinks = links.slice(0, 2);
const secondaryLinks = links.slice(2);

export function AppShell() {
  const location = useLocation();
  const { theme, toggleTheme } = useTheme();
  const [modelReady, setModelReady] = useState<boolean | null>(null);
  const page = links.find((item) => item.to === location.pathname)?.label ?? 'Résultat de l’analyse';
  const secondaryPage = secondaryLinks.some((item) => item.to === location.pathname);

  useEffect(() => {
    api.model().then((value) => setModelReady(value.available)).catch(() => setModelReady(false));
  }, []);

  const navLink = (item: (typeof links)[number], className: string) => <NavLink key={item.to} to={item.to} className={({ isActive }) => `${className}${isActive ? ' is-active' : ''}`}>
    <Icon name={item.icon} size={18} /><span>{item.label}</span>
  </NavLink>;

  return <div className="app-frame">
    <aside className="sidebar">
      <Brand />
      <div className="sidebar-label">MENU</div>
      <nav className="side-nav" aria-label="Navigation principale">
        {primaryLinks.map((item) => navLink(item, 'side-link'))}
        <details className="more-nav" open={secondaryPage}>
          <summary><span>Plus</span><span aria-hidden="true">⌄</span></summary>
          <div className="more-nav-links">{secondaryLinks.map((item) => navLink(item, 'side-link secondary-link'))}</div>
        </details>
      </nav>
      <div className="sidebar-bottom">
        <div className={`model-indicator ${modelReady ? 'is-ready' : ''}`}>
          <span className="status-dot" />
          <div><strong>{modelReady === null ? 'Vérification du modèle…' : modelReady ? 'Modèle disponible' : 'Modèle indisponible'}</strong></div>
        </div>
        <div className="sidebar-footnote">Le score aide à trier les fichiers; il ne confirme pas un bug.</div>
      </div>
    </aside>
    <div className="app-main">
      <header className="topbar">
        <div className="mobile-brand"><Brand compact /><span>BugPredictor</span></div>
        <div className="topbar-title"><span className="eyebrow">BUGPREDICTOR</span><h1>{page}</h1></div>
        <div className="topbar-actions">
          <span className="environment-pill"><span className="status-dot" /> Expérimental</span>
          <button className="icon-button" onClick={toggleTheme} aria-label={theme === 'light' ? 'Activer le thème sombre' : 'Activer le thème clair'} title="Changer de thème">
            <Icon name={theme === 'light' ? 'moon' : 'sun'} size={18} />
          </button>
        </div>
      </header>
      <nav className="mobile-nav" aria-label="Navigation principale">
        {primaryLinks.map((item) => navLink(item, 'mobile-nav-link'))}
        <details className="mobile-more" open={secondaryPage}>
          <summary>Plus <span aria-hidden="true">⌄</span></summary>
          <div className="mobile-more-menu">{secondaryLinks.map((item) => navLink(item, 'mobile-nav-link'))}</div>
        </details>
      </nav>
      <main className="page-content"><Outlet /></main>
    </div>
  </div>;
}
