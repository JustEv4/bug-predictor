import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';

export function Brand({ compact = false }: { compact?: boolean }) {
  return <Link className={`brand ${compact ? 'brand--compact' : ''}`} to="/" aria-label="BugPredictor, accueil">
    <span className="brand-mark" aria-hidden="true"><i /><i /><b /></span>
    {!compact && <span className="brand-word">bug<span>predictor</span></span>}
  </Link>;
}

export function Notice({ children, tone = 'warning', title }: { children: ReactNode; tone?: 'warning' | 'neutral' | 'success'; title?: string }) {
  return <aside className={`notice notice--${tone}`} role={tone === 'warning' ? 'note' : 'status'}>
    <span className="notice-mark" aria-hidden="true">{tone === 'warning' ? '!' : tone === 'success' ? '✓' : 'i'}</span>
    <div>{title && <strong>{title}</strong>}<div>{children}</div></div>
  </aside>;
}
