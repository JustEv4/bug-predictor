import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, type Analysis } from '../api/client';
import { Icon } from '../components/Icon';

function formatDate(value: string) { return new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value)); }
const statusLabel: Record<string, string> = { queued: 'En file', processing: 'En cours', succeeded: 'Terminée', failed: 'Échec', cancelled: 'Annulée' };

export function HistoryPage() {
  const [items, setItems] = useState<Analysis[]>([]);
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [busyId, setBusyId] = useState('');
  async function refresh() { try { const data = await api.listAnalyses(100); setItems(data.items); setError(''); } catch (e) { setError(e instanceof Error ? e.message : 'Impossible de charger l’historique.'); } finally { setLoading(false); } }
  useEffect(() => { void refresh(); }, []);
  const filtered = useMemo(() => items.filter((item) => `${item.id} ${item.input_type}`.toLowerCase().includes(query.toLowerCase())), [items, query]);
  async function remove(id: string) {
    if (!window.confirm('Supprimer cette analyse de l’historique ?')) return;
    setBusyId(id); try { await api.deleteAnalysis(id); await refresh(); } catch (e) { setError(e instanceof Error ? e.message : 'Suppression impossible.'); } finally { setBusyId(''); }
  }

  return <div>
    <div className="page-heading-row page-heading-row--compact"><div><p className="eyebrow">JOURNAL / PERSISTANCE LOCALE</p><h2>Ce qui a été <em>examiné.</em></h2><p>Les résultats sont conservés dans SQLite; les sources ne le sont pas.</p></div><Link to="/app/analyze" className="button button--primary"><Icon name="upload" size={16} /> Nouvelle analyse</Link></div>
    <div className="history-toolbar"><div className="search-field"><Icon name="search" size={17} /><input aria-label="Rechercher dans l’historique" placeholder="Rechercher par identifiant ou type…" value={query} onChange={(e) => setQuery(e.target.value)} /></div><span>{items.length} analyse{items.length !== 1 ? 's' : ''}</span></div>
    {error && <div className="inline-error" role="alert">{error}</div>}
    <div className="table-wrap"><table className="data-table"><thead><tr><th>ANALYSE</th><th>ENTRÉE</th><th>FICHIERS</th><th>STATUT</th><th>DATE</th><th><span className="visually-hidden">Actions</span></th></tr></thead><tbody>
      {loading ? <tr><td colSpan={6} className="table-empty">Chargement de l’historique…</td></tr> : filtered.length === 0 ? <tr><td colSpan={6} className="table-empty">{query ? 'Aucun résultat pour cette recherche.' : 'Aucune analyse enregistrée.'}</td></tr> : filtered.map((item) => <tr key={item.id}><td><Link to={`/app/analyses/${item.id}`} className="table-link">{item.id.slice(0, 8).toUpperCase()}</Link></td><td>{item.input_type.replaceAll('_', ' ')}</td><td>{item.file_count}</td><td><span className={`status-pill status--${item.status}`}>{statusLabel[item.status] ?? item.status}</span></td><td>{formatDate(item.created_at)}</td><td className="table-action"><Link to={`/app/analyses/${item.id}`} className="icon-button" aria-label="Ouvrir les résultats"><Icon name="arrow" size={15} /></Link><button className="icon-button icon-button--danger" onClick={() => void remove(item.id)} disabled={busyId === item.id} aria-label="Supprimer de l’historique"><Icon name="close" size={15} /></button></td></tr>)}
    </tbody></table></div>
    <p className="table-caption">Historique local à cette instance. Aucune source de code n’est récupérable depuis cette page.</p>
  </div>;
}
