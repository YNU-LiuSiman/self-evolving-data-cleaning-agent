import type {
  ConstellationMeta,
  HistorySummary,
  MemoryItem,
  PlanetFetchResponse,
  PlanetItem,
  RunSnapshot,
  SecurityAlertPayload,
} from './types';

export interface AuthQuotaInfo {
  date: string;
  used_today: number;
  daily_limit: number;
  active_llm_jobs: number;
  max_concurrent_llm: number;
}

export interface AuthStatusResponse {
  unlocked: boolean;
  auth_required: boolean;
  quota: AuthQuotaInfo;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

function parseApiErrorMessage(txt: string, status: number): string {
  try {
    const parsed = JSON.parse(txt);
    if (parsed && typeof parsed.detail === 'string') return parsed.detail;
  } catch {
    // non-JSON body
  }
  return txt || `HTTP ${status}`;
}

export function triggerAuthRequired(message = '当前处于公网只读展示模式，请输入演示口令以解锁 AI 与写入功能') {
  window.dispatchEvent(new CustomEvent('cleanvault:auth-required', { detail: { message } }));
}

async function jsonReq<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    const txt = await res.text();
    const msg = parseApiErrorMessage(txt, res.status);
    if (res.status === 401 && !url.includes('/api/auth/unlock')) {
      triggerAuthRequired(msg);
    }
    throw new ApiError(msg, res.status);
  }
  return res.json();
}

export const api = {
  authStatus: () => jsonReq<AuthStatusResponse>('/api/auth/status'),
  unlock: async (passcode: string) => {
    const data = await jsonReq<{ unlocked: boolean; token: string; quota: AuthQuotaInfo }>('/api/auth/unlock', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ passcode }),
    });
    window.dispatchEvent(new CustomEvent('cleanvault:auth-changed', { detail: { unlocked: true, quota: data.quota } }));
    return data;
  },
  lock: async () => {
    const data = await jsonReq<{ unlocked: boolean }>('/api/auth/lock', { method: 'POST' });
    window.dispatchEvent(new CustomEvent('cleanvault:auth-changed', { detail: { unlocked: false } }));
    return data;
  },
  health: () => jsonReq<{ status: string }>('/api/health'),
  resetWorkspace: () => jsonReq<{ reset: boolean; stats: Record<string, unknown> }>('/api/workspace/reset', { method: 'POST' }),

  listUniverse: () =>
    jsonReq<{ constellations: ConstellationMeta[]; planets: PlanetItem[]; total_planets: number }>('/api/universe'),
  fetchPlanet: (planetId: string, forceLive = false) =>
    jsonReq<PlanetFetchResponse>(`/api/universe/${encodeURIComponent(planetId)}/fetch?force_live=${forceLive}`),
  fetchCustomUrl: (url: string, title = '') =>
    jsonReq<any>('/api/universe/fetch-url', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url, title }),
    }),

  uploadDataset: async (dirtyFile: File, fdRules: string, cleanFile?: File | null) => {
    const fd = new FormData();
    fd.append('dirty_file', dirtyFile);
    fd.append('fd_rules', fdRules);
    if (cleanFile) fd.append('clean_file', cleanFile);
    return jsonReq<any>('/api/datasets/upload', { method: 'POST', body: fd });
  },

  listHistory: (limit = 80) => jsonReq<{ total: number; runs: HistorySummary[] }>(`/api/history?limit=${limit}`),
  getHistoryDetail: (runId: string) => jsonReq<RunSnapshot>(`/api/history/${encodeURIComponent(runId)}`),

  startCleanJob: (datasetId: string, useMemory = true, model?: string) =>
    jsonReq<{ job_id: string; dataset_id: string; status: string }>('/api/clean/jobs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ dataset_id: datasetId, use_memory: useMemory, model: model || undefined }),
    }),
  listCleanJobs: () => jsonReq<{ jobs: Array<{ job_id: string; dataset_id: string; status: string; finished: boolean; elapsed_s: number }> }>('/api/clean/jobs'),
  stopCleanJob: (jobId: string) =>
    jsonReq<any>(`/api/clean/jobs/${encodeURIComponent(jobId)}/stop`, { method: 'POST' }),

  getCegarShowcase: () => jsonReq<any>('/api/distill/cegar-showcase'),

  getVault: () => jsonReq<{ stats: any; memories: MemoryItem[]; recent_events: any[] }>('/api/vault'),
  createMemory: (payload: Record<string, unknown>) =>
    jsonReq<any>('/api/vault/memories', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  editMemory: (memoryId: string, payload: Record<string, unknown>) =>
    jsonReq<any>(`/api/vault/memories/${encodeURIComponent(memoryId)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  addPreference: (text: string, title = '') =>
    jsonReq<any>('/api/vault/preferences', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, title }),
    }),
  patchMemoryStatus: (memoryId: string, status: string, adminOverride = false, note = '') =>
    jsonReq<any>(`/api/vault/memories/${encodeURIComponent(memoryId)}/status`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status, admin_override: adminOverride, note }),
    }),
  rollbackMemory: (memoryId: string, targetVersion: number) =>
    jsonReq<any>(`/api/vault/memories/${encodeURIComponent(memoryId)}/rollback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ target_version: targetVersion }),
    }),
  importMempack: (pack: Record<string, unknown>) =>
    jsonReq<any>('/api/vault/import', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pack),
    }),

  getSecurityPresets: () => jsonReq<{ presets: any[]; recent_alerts: SecurityAlertPayload[] }>('/api/security/presets'),
  runAttack: (scenarioId: string, payload: Record<string, unknown>) =>
    jsonReq<SecurityAlertPayload>('/api/security/attack', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ scenario_id: scenarioId, payload }),
    }),

  getAnalytics: () => jsonReq<any>('/api/analytics/overview'),

  getLlmConfig: () => jsonReq<any>('/api/llm/config'),
  saveLlmConfig: (payload: Record<string, unknown>) =>
    jsonReq<any>('/api/llm/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  testLlmConfig: (payload: Record<string, unknown>) =>
    jsonReq<any>('/api/llm/test', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
};
