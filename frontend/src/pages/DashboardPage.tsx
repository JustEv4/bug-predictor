import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, type Analysis } from '../api/client';
import { Icon } from '../components/Icon';
import { Notice } from '../components/Brand';

function formatDate(value: string) {
  return new Intl.DateTimeFormat('fr-FR', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }).format(new Date(value));
}

export function DashboardPage() {
  const [items, setItems] = useState<Analysis[]>([]);
  const [total, setTotal] = useState<number | null>(null);
  const [modelReady, setModelReady] = useState<boolean | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    api.listAnalyses(5).then((data) => { setItems(data.items); setTotal(data.total); }).catch((e: Error) => setError(e.message));
    api.model().then((data) => setModelReady(data.available)).catch(() => setModelReady(false));
  }, []);

  return <div className="dashboard-page">
    <section className="page-heading-row"><div><p className="eyebrow">VOTRE ESPACE / SYNTHÈSE</p><h2>Lire les signaux.<br /><em>Garder le contexte.</em></h2><p>Analyses locales, résultats persistés uniquement dans cette instance.</p></div><Link className="button button--primary" to="/app/analyze"><Icon name="upload" size={17} /> Nouvelle analyse</Link></section>
    <Notice title="Évaluation provisoire">Le split reste à réconcilier entre <strong>BUG‑25</strong> et <strong>BUG‑26</strong>. Les métriques affichées ne sont pas définitives.</Notice>
    <section className="dashboard-stats" aria-label="Indicateurs de l’espace">
      <div className="stat-block"><span className="stat-label">ANALYSES ENREGISTRÉES</span><strong>{total === null ? '—' : total.toString().padStart(2, '0')}</strong><small>Historique SQLite de cette instance</small></div>
      <div className="stat-block"><span className="stat-label">MODÈLE</span><strong className="stat-word">{modelReady === null ? 'Vérification' : modelReady ? 'Disponible' : 'Indisponible'}</strong><small>TF‑IDF · Logistic Regression · v0.1.0</small></div>
      <div className="stat-block"><span className="stat-label">INTERPRÉTATION</span><strong className="stat-word">Score continu</strong><small>Non calibré · association historique</small></div>
    </section>
    <section className="dashboard-lower">
      <div className="section-panel recent-panel"><div className="panel-heading"><div><p className="eyebrow">JOURNAL RÉCENT</p><h3>Analyses</h3></div><Link to="/app/history" className="text-link">Tout voir <Icon name="arrow" size={15} /></Link></div>
        {error ? <div className="inline-error">{error}</div> : items.length === 0 ? <div className="empty-state"><span className="empty-icon"><Icon name="file" size={22} /></span><h4>Rien à examiner pour l’instant</h4><p>Les analyses terminées apparaîtront ici; leur code source ne sera pas conservé dans l’historique.</p><Link to="/app/analyze" className="text-link">Importer du code <Icon name="arrow" size={15} /></Link></div> : <div className="recent-list">{items.map((item) => <Link className="recent-row" to={`/app/analyses/${item.id}`} key={item.id}><span className="file-glyph">.py</span><span className="recent-name"><b>{item.file_count} fichier{item.file_count > 1 ? 's' : ''}</b><small>{item.input_type.replace('_', ' ')} · {formatDate(item.created_at)}</small></span><span className={`status-pill status--${item.status}`}>{item.status}</span><Icon name="arrow" size={15} /></Link>)}</div>}
      </div>
      <div className="section-panel method-panel"><div className="panel-heading"><div><p className="eyebrow">REPÈRES</p><h3>Avant d’agir</h3></div><span className="panel-serial">BP / 02</span></div>
        <div className="method-steps"><div><span>01</span><p><b>Un score n’est pas une probabilité.</b><br />La calibration n’est pas établie.</p></div><div><span>02</span><p><b>Aucune ligne n’est localisée.</b><br />Le modèle classe des fichiers.</p></div><div><span>03</span><p><b>Le contexte humain reste nécessaire.</b><br />Inspectez les sources et la revue.</p></div></div>
        <Link to="/app/evaluation" className="text-link">Voir l’évaluation <Icon name="arrow" size={15} /></Link>
      </div>
    </section>
  </div>;
}
