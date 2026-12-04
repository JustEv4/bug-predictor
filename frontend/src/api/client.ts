export type AnalysisStatus = 'queued' | 'processing' | 'succeeded' | 'failed' | 'cancelled';

export interface FileResult {
  file_id: string;
  risk_score: number;
  score_kind: string;
  risk_class: string | null;
  threshold: number | null;
  warning: string;
}

export interface Analysis {
  id: string;
  status: AnalysisStatus;
  input_type: string;
  created_at: string;
  updated_at: string;
  finished_at: string | null;
  file_count: number;
  processed_count: number;
  error_code: string | null;
  error_message: string | null;
  results?: FileResult[];
}

export interface Evaluation {
  status: string;
  model: string;
  model_version: string;
  metrics: Record<string, { value: number; source: string }>;
  known_confusion_counts: Record<string, number>;
  review_conflict: {
    bug25: string;
    bug26: string;
    reported_overlap_exact_contents: number;
    reported_overlap_repo_filepath_pairs: number;
  };
  interpretation: string;
}

export interface AppSettings {
  history_retention_days: number;
  limits: {
    source_bytes: number;
    archive_bytes: number;
    python_files: number;
    zip_entries: number;
    expanded_bytes: number;
  };
}

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
    this.name = 'ApiError';
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    const headers = new Headers(init?.headers);
    if (!headers.has('Accept')) headers.set('Accept', 'application/json');
    response = await fetch(path, { ...init, headers });
  } catch {
    throw new ApiError(0, 'NETWORK_ERROR', 'Impossible de joindre l’API. Vérifiez que le backend Flask est lancé.');
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = body?.error;
    throw new ApiError(response.status, error?.code ?? 'REQUEST_FAILED', error?.message ?? 'La requête a échoué.');
  }
  return body as T;
}

export const api = {
  health: () => request<{ status: string }>('/health'),
  model: () => request<{ available: boolean; model_name?: string; model_version?: string; reason?: string }>('/api/v1/model'),
  evaluation: () => request<Evaluation>('/api/v1/evaluation'),
  listAnalyses: (limit = 20, offset = 0) => request<{ items: Analysis[]; total: number; limit: number; offset: number }>(`/api/v1/analyses?limit=${limit}&offset=${offset}`),
  getAnalysis: (id: string) => request<Analysis>(`/api/v1/analyses/${encodeURIComponent(id)}`),
  getSettings: () => request<AppSettings>('/api/v1/settings'),
  saveRetention: (days: number) => request<{ history_retention_days: number }>('/api/v1/settings', {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ history_retention_days: days }),
  }),
  submitFiles: (files: File[]) => {
    const form = new FormData();
    files.forEach((file) => form.append(files.length === 1 ? 'file' : 'files', file));
    return request<{ analysis_id: string; status: AnalysisStatus; file_count: number }>('/api/v1/analyses', { method: 'POST', body: form });
  },
  submitCode: (source: string, filename: string) => request<{ analysis_id: string; status: AnalysisStatus; file_count: number }>('/api/v1/analyses', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ source, filename }),
  }),
  submitGithub: (github_url: string) => request<{ analysis_id: string; status: AnalysisStatus; file_count: number }>('/api/v1/analyses', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ github_url }),
  }),
  deleteAnalysis: (id: string) => request<{ deleted: boolean }>(`/api/v1/analyses/${encodeURIComponent(id)}`, { method: 'DELETE' }),
};
