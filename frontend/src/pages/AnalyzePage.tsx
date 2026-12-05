import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import { Icon } from '../components/Icon';

type Mode = 'code' | 'github';
const MAX_SOURCE = 2_000_000;

export function AnalyzePage() {
  const navigate = useNavigate();
  const [mode, setMode] = useState<Mode>('code');
  const [source, setSource] = useState('');
  const [filename, setFilename] = useState('snippet.py');
  const [githubUrl, setGithubUrl] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const sourceBytes = new Blob([source]).size;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (mode === 'code' && sourceBytes > MAX_SOURCE) {
      setError('Le code dépasse la limite de 2 000 000 octets UTF‑8.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const response = mode === 'code'
        ? await api.submitCode(source, filename)
        : await api.submitGithub(githubUrl.trim());
      navigate(`/app/analyses/${response.analysis_id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'L’import a échoué.');
    } finally {
      setBusy(false);
    }
  }

  return <div className="content-narrow analyze-simple">
    <div className="page-intro">
      <p className="eyebrow">ANALYSE</p>
      <h2>Commencez par votre<br /><em>source Python.</em></h2>
      <p>Collez du code ou fournissez un dépôt GitHub public. Le code ne sera pas exécuté.</p>
    </div>
    <section className="form-panel">
      <form onSubmit={submit}>
        <div className="mode-tabs" role="group" aria-label="Type d’entrée">
          <button type="button" className={mode === 'code' ? 'is-active' : ''} aria-pressed={mode === 'code'} onClick={() => setMode('code')}>Code Python</button>
          <button type="button" className={mode === 'github' ? 'is-active' : ''} aria-pressed={mode === 'github'} onClick={() => setMode('github')}>Dépôt GitHub</button>
        </div>
        {mode === 'code' && <div className="field-stack">
          <label htmlFor="filename">Nom du fichier</label>
          <input id="filename" value={filename} onChange={(e) => setFilename(e.target.value)} maxLength={240} required pattern=".*\.py" />
          <label htmlFor="source">Code Python</label>
          <textarea id="source" className="code-area" value={source} onChange={(e) => setSource(e.target.value)} placeholder={'def example():\n    return True'} rows={12} required spellCheck={false} aria-describedby="source-size" />
          <div className="field-foot"><small>UTF‑8 · code non exécuté</small><small id="source-size">{sourceBytes.toLocaleString('fr-FR')} / 2 000 000 octets</small></div>
        </div>}
        {mode === 'github' && <div className="field-stack">
          <label htmlFor="github">URL HTTPS d’un dépôt GitHub public</label>
          <input id="github" type="url" value={githubUrl} onChange={(e) => setGithubUrl(e.target.value)} placeholder="https://github.com/owner/repo" required />
          <p className="field-hint">Seul un snapshot des fichiers Python de la branche par défaut est analysé. Aucun historique Git ni dépôt privé.</p>
        </div>}
        {error && <div className="form-error" role="alert"><Icon name="close" size={16} />{error}</div>}
        <div className="form-submit-row">
          <span className="submit-note">Score de classement expérimental — pas un pourcentage.</span>
          <button className="button button--primary" type="submit" disabled={busy || (mode === 'code' && (!source.trim() || sourceBytes > MAX_SOURCE)) || (mode === 'github' && !githubUrl.trim())}>{busy ? 'Envoi…' : 'Lancer l’analyse'} <Icon name="arrow" size={16} /></button>
        </div>
      </form>
    </section>
    <p className="limits-note"><span className="eyebrow">Limites</span><span>Source : 2 Mo · URL : dépôt GitHub public · code temporaire, résultats et métadonnées selon le backend.</span></p>
  </div>;
}
