import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { ThemeProvider } from './context/ThemeContext';
import { AppShell } from './components/AppShell';
import { LandingPage } from './pages/LandingPage';
import { AnalyzePage } from './pages/AnalyzePage';
import { HistoryPage } from './pages/HistoryPage';
import { ResultsPage } from './pages/ResultsPage';
import { EvaluationPage } from './pages/EvaluationPage';
import { SettingsPage } from './pages/SettingsPage';

export default function App() {
  return <ThemeProvider><BrowserRouter><Routes>
    <Route path="/" element={<LandingPage />} />
    <Route path="/app" element={<AppShell />}>
      <Route index element={<Navigate to="analyze" replace />} />
      <Route path="analyze" element={<AnalyzePage />} />
      <Route path="history" element={<HistoryPage />} />
      <Route path="evaluation" element={<EvaluationPage />} />
      <Route path="settings" element={<SettingsPage />} />
      <Route path="analyses/:analysisId" element={<ResultsPage />} />
    </Route>
    <Route path="*" element={<Navigate to="/" replace />} />
  </Routes></BrowserRouter></ThemeProvider>;
}
