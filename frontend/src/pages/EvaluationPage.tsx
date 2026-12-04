import { useEffect, useState } from 'react';
import { api, type Evaluation } from '../api/client';
import { Notice } from '../components/Brand';

const labels: Record<string, string> = { precision: 'Précision', recall: 'Rappel', f1: 'F1', pr_auc: 'PR‑AUC', roc_auc: 'ROC‑AUC' };
const descriptions: Record<string, string> = {
  precision: 'Part des prédictions positives rapportées comme vraies parmi les positifs prédits.',
  recall: 'Part des positifs de référence retrouvés par le modèle.',
  f1: 'Moyenne harmonique de la précision et du rappel.',
  pr_auc: 'Aire sous la courbe précision-rappel.',
  roc_auc: 'Aire sous la courbe ROC; 0,5 correspond à un classement aléatoire.',
};

export function EvaluationPage() {
  const [data, setData] = useState<Evaluation | null>(null);
  const [error, setError] = useState('');
  useEffect(() => { api.evaluation().then(setData).catch((e: Error) => setError(e.message)); }, []);
  return <div>
    <div className="page-heading-row page-heading-row--compact"><div><p className="eyebrow">MODÈLE / VALIDATION</p><h2>Mesurer <em>sans surpromettre.</em></h2><p>Les chiffres ci-dessous sont rapportés par les tickets de projet, non recalculés indépendamment ici.</p></div><span className="status-pill status--provisional_review_required">Revue requise</span></div>
    <Notice title="Résultats provisoires — partitions à réconcilier">BUG‑25 indique <code>HOLD_REVIEW_REQUIRED</code>, tandis que BUG‑26 rapporte une revue humaine approuvée. Les recouvrements documentés sont de <strong>98 contenus identiques</strong> et <strong>5 379 couples dépôt/chemin</strong>. Ces divergences doivent être expliquées avant toute conclusion définitive.</Notice>
    {error && <div className="inline-error" role="alert">{error}</div>}
    {!data && !error && <div className="loading-panel"><span className="loading-mark" /><p>Chargement des métriques…</p></div>}
    {data && <>
      <div className="evaluation-model-line"><div><span className="eyebrow">MODÈLE ENREGISTRÉ</span><h3>{data.model}</h3></div><span className="version-stamp">VERSION {data.model_version}</span></div>
      <section className="metric-list" aria-label="Métriques d’évaluation">
        {Object.entries(data.metrics).map(([key, metric]) => <article className="metric-row" key={key}><div className="metric-label"><b>{labels[key] ?? key}</b><small>{descriptions[key] ?? 'Métrique rapportée dans l’évaluation historique.'}</small></div><div className="metric-value"><div className="metric-track"><span style={{ width: `${Math.max(metric.value * 100, 1)}%` }} /></div><strong>{(metric.value * 100).toFixed(1)}<small>%</small></strong></div><span className="metric-source">{metric.source}</span></article>)}
      </section>
      <div className="evaluation-lower">
        <section className="section-panel confusion-panel"><p className="eyebrow">COMPTES RAPPORTÉS</p><h3>Faux positifs dominants</h3><p>Comptages issus du rapport; sans effectifs complets de la matrice ni protocole réconcilié, ils ne permettent pas de reconstruire l’évaluation.</p><div className="count-pair"><div><span>Faux positifs</span><strong>{data.known_confusion_counts.false_positives.toLocaleString('fr-FR')}</strong></div><div><span>Vrais positifs</span><strong>{data.known_confusion_counts.true_positives.toLocaleString('fr-FR')}</strong></div></div></section>
        <section className="section-panel interpretation-panel"><p className="eyebrow">INTERPRÉTATION</p><h3>Un outil de triage, pas un oracle.</h3><p>{data.interpretation}</p><ul><li>Score non calibré, non présenté comme probabilité.</li><li>Classement au niveau fichier, sans localisation de ligne.</li><li>Performances sensibles au split et aux recouvrements.</li></ul></section>
      </div>
      <p className="table-caption">Sources déclarées dans l’API : chaque métrique conserve son origine. Les résultats ne sont pas indépendamment revalidés dans cette application.</p>
    </>}
  </div>;
}
