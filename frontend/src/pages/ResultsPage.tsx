import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ApiError, api, type Analysis } from '../api/client';
import { Icon } from '../components/Icon';

function formatDate(value: string) {
  return new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value));
}

function formatScore(value: number) {
  return value.toLocaleString('fr-FR', { minimumFractionDigits: 3, maximumFractionDigits: 3 });
}

export function ResultsPage() {
  const { analysisId = '' } = useParams();
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [error, setError] = useState('');
  const [retryToken, setRetryToken] = useState(0);

  useEffect(() => {
    let alive = true;
    let timer: number | undefined;
    let delay = 1300;
    let networkFailures = 0;

    async function poll() {
      try {
        const value = await api.getAnalysis(analysisId);
        if (!alive) return;
        networkFailures = 0;
        setAnalysis(value);
        setError('');
        if (value.status === 'queued' || value.status === 'processing') {
          timer = window.setTimeout(poll, delay);
          delay = Math.min(delay * 1.4, 5000);
        }
      } catch (e) {
        if (!alive) return;
        if (e instanceof ApiError && e.code === 'NETWORK_ERROR') {
          networkFailures += 1;
          if (networkFailures <= 5) {
            setError(`Connexion interrompue — nouvelle tentative ${networkFailures}/5…`);
            timer = window.setTimeout(poll, Math.min(1500 * 2 ** (networkFailures - 1), 12_000));
          } else {
            setError('Connexion toujours indisponible. Relancez le suivi quand le serveur sera de nouveau accessible.');
          }
        } else {
          setError(e instanceof Error ? e.message : 'Analyse introuvable.');
        }
      }
    }

    void poll();
    return () => {
      alive = false;
      if (timer) window.clearTimeout(timer);
    };
  }, [analysisId, retryToken]);

  // Sort at the presentation boundary so the promised ranking does not depend
  // on backend insertion order. Modern JS sorting is stable for tied scores.
  const results = [...(analysis?.results ?? [])].sort((left, right) => right.risk_score - left.risk_score);
  const percent = analysis?.file_count ? Math.round((analysis.processed_count / analysis.file_count) * 100) : 0;

  return <div className="results-simple">
    <div className="page-heading-row page-heading-row--compact">
      <div>
        <p className="eyebrow">RÉSULTATS</p>
        <h2>{analysis?.status === 'succeeded' ? 'Votre classement.' : 'Votre analyse.'}</h2>
        <p>{analysis?.created_at ? `Créée le ${formatDate(analysis.created_at)}` : 'Récupération de l’analyse…'}</p>
      </div>
      <Link to="/app/analyze" className="button button--quiet"><Icon name="upload" size={15} /> Nouvelle analyse</Link>
    </div>

    {error && <div className="inline-error" role="alert">{error} {error.includes('Relancez le suivi') && <button className="button button--quiet button--small" onClick={() => setRetryToken((value) => value + 1)} type="button">Relancer</button>}</div>}
    {!analysis && !error && <div className="loading-panel"><span className="loading-mark" /><p>Chargement de l’analyse…</p></div>}

    {analysis && (analysis.status === 'queued' || analysis.status === 'processing') && <div className="progress-panel">
      <div className="progress-heading"><div><span className="eyebrow">{analysis.status === 'queued' ? 'EN ATTENTE' : 'EN COURS'}</span><h3>{analysis.status === 'queued' ? 'Votre analyse attend son tour.' : 'Lecture des fichiers…'}</h3></div><span className="status-pill">{analysis.status === 'queued' ? 'En file' : 'En cours'}</span></div>
      <div className="progress-track"><span style={{ width: `${percent}%` }} /></div>
      <div className="progress-meta"><span>{analysis.processed_count} / {analysis.file_count} fichiers traités</span><span>Mise à jour automatique</span></div>
    </div>}

    {analysis?.status === 'failed' && <div className="failure-panel"><span className="failure-mark">!</span><div><h3>L’analyse n’a pas abouti.</h3><p>{analysis.error_message ?? 'Vérifiez les fichiers et leurs limites, puis réessayez.'}</p><small>Référence : {analysis.error_code}</small></div><Link className="button button--quiet" to="/app/analyze">Réessayer</Link></div>}

    {analysis?.status === 'cancelled' && <div className="failure-panel" role="status"><span className="failure-mark">×</span><div><h3>L’analyse a été annulée.</h3><p>{analysis.error_message ?? 'Aucun résultat ne sera produit pour cette analyse.'}</p>{analysis.error_code && <small>Référence : {analysis.error_code}</small>}</div><Link className="button button--quiet" to="/app/analyze">Lancer une nouvelle analyse</Link></div>}

    {analysis?.status === 'succeeded' && <>
      <aside className="results-quick-guide" role="note">
        <strong>Comment lire ce classement</strong>
        <p>Le premier fichier a obtenu le score le plus élevé parmi ceux analysés. Ce score est un signal expérimental, <b>pas un pourcentage de chances d’avoir un bug</b>. Relisez le code et lancez vos tests.</p>
        <details><summary>Pourquoi ne pas conclure « bug » ou « sans bug » ?</summary><p>Le modèle apprend des associations historiques au niveau fichier. Ses performances ne sont pas confirmées comme fiables et il ne localise aucune ligne. Un score élevé ne prouve pas un défaut; un score faible ne l’exclut pas.</p></details>
      </aside>

      <div className="results-list-heading"><h3>{results.length} fichier{results.length === 1 ? '' : 's'} classé{results.length === 1 ? '' : 's'}</h3><span>Du score le plus élevé au plus faible</span></div>
      {results.length === 0 ? <div className="table-empty">Aucun fichier Python n’a été analysé.</div> : <ol className="simple-result-list">
        {results.map((result, index) => <li className="simple-result-row" key={`${result.file_id}-${index}`}>
          <span className="result-rank" aria-label={`Rang ${index + 1}`}>{index + 1}</span>
          <div className="simple-result-file"><code>{result.file_id}</code><small>{index === 0 ? 'À relire en premier selon ce classement' : 'À considérer après les fichiers précédents'}</small></div>
          <div className="simple-result-score"><small>Score du modèle</small><strong>{formatScore(result.risk_score)}</strong></div>
        </li>)}
      </ol>}
      <p className="results-closing-note">Cette liste aide à organiser une revue humaine. Elle ne remplace ni la lecture du code ni les tests.</p>
    </>}
  </div>;
}
