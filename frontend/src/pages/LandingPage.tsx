import { Link } from 'react-router-dom';
import { Brand } from '../components/Brand';
import { Icon } from '../components/Icon';

export function LandingPage() {
  return <div className="landing-page">
    <header className="landing-nav"><Brand /><div className="landing-nav-links"><a href="#method">Méthode</a><a href="#limits">Limites</a><Link className="button button--quiet" to="/app">Ouvrir l’espace <Icon name="arrow" size={15} /></Link></div></header>
    <main>
      <section className="hero-section">
        <div className="hero-copy">
          <p className="eyebrow"><span className="eyebrow-line" /> OUTIL DE REVUE PYTHON · DEFECTORS V2</p>
          <h1>Un signal pour<br />mieux <em>regarder.</em></h1>
          <p className="hero-lede">BugPredictor classe des fichiers Python selon leur association historique à des défauts. Il aide à orienter la revue — il ne confirme pas qu’un bug est présent.</p>
          <div className="hero-actions"><Link to="/app/analyze" className="button button--primary">Analyser du code <Icon name="arrow" size={17} /></Link><a className="text-link" href="#method">Comprendre la méthode <span>↓</span></a></div>
          <div className="hero-meta"><span><i className="meta-dot" /> Fichier-level</span><span>TF‑IDF + Logistic Regression</span><span>Code jamais exécuté</span></div>
        </div>
        <div className="hero-report" aria-label="Aperçu du fonctionnement, non une prédiction">
          <div className="report-topline"><span>NOTE DE MÉTHODE <b>BP / 01</b></span><span className="report-status">APERÇU</span></div>
          <div className="report-title">Du code à un<br /><i>signal lisible.</i></div>
          <div className="pipeline-flow">
            <div className="pipeline-item"><span className="pipeline-number">01</span><span className="pipeline-node">{`{ }`}</span><div><b>Source Python</b><small>Texte UTF‑8 · jamais exécuté</small></div></div>
            <div className="pipeline-connector" />
            <div className="pipeline-item"><span className="pipeline-number">02</span><span className="pipeline-node pipeline-node--accent">tf</span><div><b>Représentation TF‑IDF</b><small>Prétraitement appris à l’entraînement</small></div></div>
            <div className="pipeline-connector" />
            <div className="pipeline-item"><span className="pipeline-number">03</span><span className="pipeline-node">∑</span><div><b>Association historique</b><small>Score continu par fichier</small></div></div>
          </div>
          <div className="report-foot"><span className="signal-bar" /> <span>Pas une probabilité calibrée</span></div>
        </div>
      </section>
      <section className="landing-proof" id="method">
        <div className="section-intro"><p className="eyebrow">CE QUE L’OUTIL FAIT</p><h2>Prioriser une lecture.<br /><em>Pas remplacer le jugement.</em></h2></div>
        <div className="proof-list">
          <article><span className="proof-index">A</span><div><h3>Le contenu, pas l’historique</h3><p>Code Python collé ou snapshot public d’un dépôt GitHub. Les commits ne sont jamais analysés; le code utilisateur n’est jamais exécuté.</p></div></article>
          <article><span className="proof-index">B</span><div><h3>Un score à interpréter avec prudence</h3><p>Le modèle apprend des associations Defectors au niveau fichier. Le score n’est pas calibré et ne désigne aucune ligne fautive.</p></div></article>
          <article><span className="proof-index">C</span><div><h3>Des limites affichées, pas cachées</h3><p>Les mesures publiées sont provisoires : l’audit des partitions comporte une incohérence qui reste à réconcilier.</p></div></article>
        </div>
      </section>
      <section className="landing-bottom" id="limits"><div><p className="eyebrow">UNE AIDE AU TRIAGE</p><h2>Le prochain pas<br />reste humain.</h2></div><div className="landing-bottom-copy"><p>Commencez par un fichier ou un petit snapshot, inspectez le classement, puis utilisez votre contexte de revue. Un score élevé indique une association statistique historique — pas une preuve.</p><Link to="/app/analyze" className="button button--light">Lancer une analyse <Icon name="arrow" size={17} /></Link></div></section>
    </main>
    <footer className="landing-footer"><Brand /><span>Une estimation historique. Une décision de revue humaine.</span><span>Defectors v2 · données et métriques en cours de validation</span></footer>
  </div>;
}
