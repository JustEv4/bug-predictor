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
    headers.set('Accept', 'application/json');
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
  getAnalysis: (id: string) => request<Analysis>(`/api/v1/analyses/${encodeURIComponent(id)}`),
  submitCode: (source: string, filename: string) => request<{ analysis_id: string; status: AnalysisStatus; file_count: number }>('/api/v1/analyses', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ source, filename }),
  }),
  submitGithub: (github_url: string) => request<{ analysis_id: string; status: AnalysisStatus; file_count: number }>('/api/v1/analyses', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ github_url }),
  }),
  submitZip: (archive: File) => {
    const body = new FormData();
    body.append('archive', archive);
    return request<{ analysis_id: string; status: AnalysisStatus; file_count: number }>('/api/v1/analyses', {
      method: 'POST', body,
    });
  },
};
