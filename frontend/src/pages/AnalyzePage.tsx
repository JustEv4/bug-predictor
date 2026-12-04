import { useRef, useState, type FormEvent, type DragEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import { Icon } from '../components/Icon';

type Mode = 'files' | 'code' | 'github';
const MAX_SOURCE = 2_000_000;
const MAX_ARCHIVE = 50_000_000;
const MAX_FILES = 500;
const MAX_REQUEST = 51_000_000;

export function AnalyzePage() {
  const navigate = useNavigate();
  const picker = useRef<HTMLInputElement>(null);
  const [mode, setMode] = useState<Mode>('files');
  const [otherMethodsOpen, setOtherMethodsOpen] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [source, setSource] = useState('');
  const [filename, setFilename] = useState('snippet.py');
  const [githubUrl, setGithubUrl] = useState('');
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  function acceptFiles(fileList: FileList | File[]) {
    const chosen = Array.from(fileList);
    setFiles([]);
    setError('');
    if (chosen.length > MAX_FILES) return setError(`Maximum ${MAX_FILES} fichiers Python par analyse.`);
    const allowed = chosen.every((file) => file.name.toLowerCase().endsWith('.py') || (chosen.length === 1 && file.name.toLowerCase().endsWith('.zip')));
    if (!allowed) return setError('Choisissez des fichiers .py ou une seule archive .zip.');
    const names = chosen.map((file) => file.name.toLowerCase());
    if (new Set(names).size !== names.length) return setError('Les noms de fichiers doivent être uniques.');
    if (chosen.reduce((total, file) => total + file.size, 0) > MAX_REQUEST) return setError('Le volume total dépasse 51 Mo.');
    for (const file of chosen) {
      const isZip = file.name.toLowerCase().endsWith('.zip');
      if (file.size > (isZip ? MAX_ARCHIVE : MAX_SOURCE)) return setError(`${file.name} dépasse la limite de ${isZip ? '50 Mo' : '2 Mo'}.`);
      if (file.size === 0) return setError(`${file.name} est vide.`);
    }
    setFiles(chosen);
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    acceptFiles(event.dataTransfer.files);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      const response = mode === 'files'
        ? await api.submitFiles(files)
        : mode === 'code'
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
      <h2>Commencez par vos<br /><em>fichiers Python.</em></h2>
      <p>Choisissez vos fichiers ou un ZIP. Le code ne sera pas exécuté.</p>
    </div>

    <section className="form-panel">
      <form onSubmit={submit}>
        {mode === 'files' && <>
          <div className={`dropzone${dragging ? ' is-dragging' : ''}`} onDragOver={(e) => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={onDrop} onClick={() => picker.current?.click()} role="button" tabIndex={0} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') picker.current?.click(); }}>
            <input ref={picker} className="visually-hidden" type="file" accept=".py,.zip" multiple onChange={(e) => { if (e.target.files) acceptFiles(e.target.files); e.currentTarget.value = ''; }} />
            <span className="drop-icon"><Icon name="upload" size={22} /></span>
            <strong>Déposez vos fichiers ici</strong>
            <span>ou <u>choisissez sur votre ordinateur</u></span>
            <small>Fichiers .py multiples ou un seul ZIP · jusqu’à 500 fichiers</small>
          </div>
          {files.length > 0 && <div className="selected-files"><div className="selected-heading"><b>{files.length} fichier{files.length > 1 ? 's' : ''} prêt{files.length > 1 ? 's' : ''}</b><button className="text-button" type="button" onClick={() => setFiles([])}>Effacer</button></div>{files.slice(0, 5).map((file) => <div className="selected-file" key={`${file.name}-${file.size}`}><span className="file-glyph">.py</span><span>{file.name}</span><small>{(file.size / 1024).toFixed(0)} Ko</small></div>)}{files.length > 5 && <small className="muted">et {files.length - 5} autre(s)</small>}</div>}
          <div className="other-methods">
            <button className="text-button" type="button" aria-expanded={otherMethodsOpen} onClick={() => setOtherMethodsOpen((open) => !open)}>{otherMethodsOpen ? 'Masquer les autres options' : 'Autres options : coller du code ou analyser GitHub'}</button>
            {otherMethodsOpen && <div className="other-method-buttons"><button type="button" className="button button--quiet button--small" onClick={() => setMode('code')}>Coller du code</button><button type="button" className="button button--quiet button--small" onClick={() => setMode('github')}>Dépôt GitHub public</button></div>}
          </div>
        </>}

        {mode !== 'files' && <div className="alternate-mode-heading"><strong>{mode === 'code' ? 'Coller du code Python' : 'Analyser un dépôt public'}</strong><button className="text-button" type="button" onClick={() => setMode('files')}>← Choisir des fichiers</button></div>}
        {mode === 'code' && <div className="field-stack"><label htmlFor="filename">Nom du fichier</label><input id="filename" value={filename} onChange={(e) => setFilename(e.target.value)} maxLength={240} required pattern=".*\.py" /><label htmlFor="source">Code Python</label><textarea id="source" className="code-area" value={source} onChange={(e) => setSource(e.target.value)} placeholder={'def example():\n    return True'} rows={12} maxLength={MAX_SOURCE} required spellCheck={false} /><div className="field-foot"><small>UTF‑8 · code non exécuté</small><small>{new Blob([source]).size.toLocaleString('fr-FR')} / 2 000 000 octets</small></div></div>}
        {mode === 'github' && <div className="field-stack"><label htmlFor="github">URL HTTPS d’un dépôt GitHub public</label><input id="github" type="url" value={githubUrl} onChange={(e) => setGithubUrl(e.target.value)} placeholder="https://github.com/owner/repo" required /><p className="field-hint">Seul un snapshot des fichiers Python de la branche par défaut est analysé. Aucun historique Git ni dépôt privé.</p></div>}

        {error && <div className="form-error" role="alert"><Icon name="close" size={16} />{error}</div>}
        <div className="form-submit-row"><span className="submit-note">Score de classement expérimental — pas un pourcentage.</span><button className="button button--primary" type="submit" disabled={busy || (mode === 'files' && files.length === 0) || (mode === 'code' && !source.trim()) || (mode === 'github' && !githubUrl.trim())}>{busy ? 'Envoi…' : 'Lancer l’analyse'} <Icon name="arrow" size={16} /></button></div>
      </form>
    </section>
    <p className="limits-note"><span className="eyebrow">Limites</span><span>.py : 2 Mo chacun · ZIP : 50 Mo · code temporaire, résultats et métadonnées conservés dans l’historique.</span></p>
  </div>;
}
