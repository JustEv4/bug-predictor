import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import { Icon } from '../components/Icon';

type Mode = 'code' | 'github' | 'zip';
const MAX_SOURCE = 2_000_000;
const MAX_ARCHIVE = 50_000_000;

export function AnalyzePage() {
  const navigate = useNavigate();
  const [mode, setMode] = useState<Mode>('code');
  const [source, setSource] = useState('');
  const [filename, setFilename] = useState('snippet.py');
  const [githubUrl, setGithubUrl] = useState('');
  const [archive, setArchive] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const sourceBytes = new Blob([source]).size;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (mode === 'code' && sourceBytes > MAX_SOURCE) {
      setError('Le code dépasse la limite de 2 000 000 octets UTF‑8.');
      return;
    }
    if (mode === 'zip' && !archive) {
      setError('Sélectionnez une archive ZIP à importer.');
      return;
    }
    if (mode === 'zip' && archive && archive.size > MAX_ARCHIVE) {
      setError('L’archive ZIP dépasse la limite de 50 Mo.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const response = mode === 'code'
        ? await api.submitCode(source, filename)
        : mode === 'github'
          ? await api.submitGithub(githubUrl.trim())
          : await api.submitZip(archive!);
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
      <p>Collez du code, fournissez un dépôt GitHub public ou importez un projet ZIP. Le code ne sera pas exécuté.</p>
    </div>
    <section className="form-panel">
      <form onSubmit={submit}>
        <div className="mode-tabs" role="group" aria-label="Type d’entrée">
          <button type="button" className={mode === 'code' ? 'is-active' : ''} aria-pressed={mode === 'code'} onClick={() => setMode('code')}>Code Python</button>
          <button type="button" className={mode === 'github' ? 'is-active' : ''} aria-pressed={mode === 'github'} onClick={() => setMode('github')}>Dépôt GitHub</button>
          <button type="button" className={mode === 'zip' ? 'is-active' : ''} aria-pressed={mode === 'zip'} onClick={() => setMode('zip')}>Importer un ZIP</button>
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
        {mode === 'zip' && <div className="field-stack">
          <label htmlFor="archive">Archive ZIP du projet</label>
          <input id="archive" type="file" accept=".zip,application/zip" required aria-describedby="archive-help archive-size" onChange={(e) => setArchive(e.target.files?.[0] ?? null)} />
          <p className="field-hint" id="archive-help">Importez un ZIP de 50 Mo maximum. Seuls les fichiers Python UTF‑8 sont retenus; l’archive n’est jamais extraite sur le disque et son code n’est jamais exécuté.</p>
          <div className="field-foot"><small>{archive?.name ?? 'Aucun fichier sélectionné'}</small><small id="archive-size">{archive ? `${archive.size.toLocaleString('fr-FR')} / 50 000 000 octets` : 'Limite : 50 Mo'}</small></div>
          {archive && archive.size > MAX_ARCHIVE && <p className="field-hint" role="alert">Ce fichier dépasse la limite de 50 Mo.</p>}
        </div>}
        {error && <div className="form-error" role="alert"><Icon name="close" size={16} />{error}</div>}
        <div className="form-submit-row">
          <span className="submit-note">Score de classement expérimental — pas un pourcentage.</span>
          <button className="button button--primary" type="submit" disabled={busy || (mode === 'code' && (!source.trim() || sourceBytes > MAX_SOURCE)) || (mode === 'github' && !githubUrl.trim()) || (mode === 'zip' && (!archive || archive.size > MAX_ARCHIVE))}>{busy ? 'Envoi…' : 'Lancer l’analyse'} <Icon name="arrow" size={16} /></button>
        </div>
      </form>
    </section>
    <p className="limits-note"><span className="eyebrow">Limites</span><span>Code : 2 Mo · ZIP : 50 Mo et 500 fichiers Python maximum · dépôt GitHub public · le code importé n’est jamais exécuté.</span></p>
  </div>;
}
