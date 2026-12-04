import { useEffect, useState, type FormEvent } from 'react';
import { api, type AppSettings } from '../api/client';
import { Icon } from '../components/Icon';
import { useTheme } from '../context/ThemeContext';

export function SettingsPage() {
  const { theme, toggleTheme } = useTheme();
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [days, setDays] = useState(30);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  useEffect(() => { api.getSettings().then((value) => { setSettings(value); setDays(value.history_retention_days); }).catch((e: Error) => setError(e.message)); }, []);
  async function save(event: FormEvent) {
    event.preventDefault(); setBusy(true); setMessage(''); setError('');
    try { const result = await api.saveRetention(days); setDays(result.history_retention_days); setMessage('Durée de conservation mise à jour.'); }
    catch (e) { setError(e instanceof Error ? e.message : 'Enregistrement impossible.'); }
    finally { setBusy(false); }
  }
  const limits = settings?.limits;
  return <div className="settings-page">
    <div className="page-heading-row page-heading-row--compact"><div><p className="eyebrow">ESPACE DE TRAVAIL / PRÉFÉRENCES</p><h2>Vos réglages,<br /><em>en clair.</em></h2><p>Les préférences de thème restent dans ce navigateur; la rétention est enregistrée par l’API.</p></div></div>
    <section className="settings-section"><div className="settings-section-heading"><span className="settings-number">01</span><div><h3>Apparence</h3><p>Choisissez une surface adaptée à votre environnement.</p></div></div><div className="setting-control theme-choice"><div><b>Thème {theme === 'light' ? 'clair' : 'sombre'}</b><small>Enregistré localement dans ce navigateur</small></div><button className="button button--quiet" onClick={toggleTheme} type="button"><Icon name={theme === 'light' ? 'moon' : 'sun'} size={16} /> Passer au thème {theme === 'light' ? 'sombre' : 'clair'}</button></div></section>
    <section className="settings-section"><div className="settings-section-heading"><span className="settings-number">02</span><div><h3>Historique</h3><p>Les sources importées ne sont pas conservées après le traitement; seuls les résultats et métadonnées sont persistés.</p></div></div><form className="setting-control retention-form" onSubmit={save}><div><label htmlFor="retention"><b>Durée de conservation</b></label><small>Les analyses plus anciennes sont supprimées selon la politique de nettoyage du serveur.</small></div><div className="retention-input"><input id="retention" type="number" min={1} max={365} value={days} onChange={(e) => setDays(Number(e.target.value))} required /><span>jours</span><button className="button button--primary button--small" disabled={busy || !settings}>{busy ? 'Enregistrement…' : 'Enregistrer'}</button></div></form>{message && <p className="success-message" role="status">{message}</p>}{error && <p className="inline-error" role="alert">{error}</p>}</section>
    <section className="settings-section"><div className="settings-section-heading"><span className="settings-number">03</span><div><h3>Limites de traitement</h3><p>Paramètres serveur appliqués aux imports; affichés ici en lecture seule.</p></div></div><div className="limits-grid">{[
      ['Source individuelle', limits ? `${(limits.source_bytes / 1_000_000).toFixed(0)} Mo` : '—'],
      ['Archive ZIP', limits ? `${(limits.archive_bytes / 1_000_000).toFixed(0)} Mo` : '—'],
      ['Fichiers Python', limits ? limits.python_files.toLocaleString('fr-FR') : '—'],
      ['Entrées ZIP', limits ? limits.zip_entries.toLocaleString('fr-FR') : '—'],
      ['Décompression totale', limits ? `${(limits.expanded_bytes / 1_000_000).toFixed(0)} Mo` : '—'],
    ].map(([label, value]) => <div className="limit-item" key={label}><span>{label}</span><b>{value}</b></div>)}</div></section>
    <p className="settings-footnote">Les paramètres sont propres à l’instance locale. Il n’y a pas encore de comptes ou de profils multi-utilisateurs.</p>
  </div>;
}
