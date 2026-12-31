function resolveApiBase(): string {
  if (process.env.NEXT_PUBLIC_API_BASE_URL) {
    return process.env.NEXT_PUBLIC_API_BASE_URL;
  }
  if (typeof window !== "undefined") {
    const host = window.location.hostname;
    const proto = window.location.protocol === "https:" ? "https:" : "http:";
    if (host && host !== "tauri.localhost") {
      return `${proto}//${host}:8000`;
    }
  }
  return "http://127.0.0.1:8000";
}

const API_BASE = resolveApiBase();

const GET_CACHE_TTL_MS = 20_000;
const getCache = new Map<string, { expiresAt: number; data: unknown }>();
const inflightGets = new Map<string, Promise<unknown>>();

export function invalidateApiCache(): void {
  getCache.clear();
  inflightGets.clear();
}

export interface OrbitSession {
  token: string;
  role: "admin" | "user" | "guest";
  display_name: string;
  ai_access?: boolean;
  subscription_status?: string;
}

export function getStoredSession(): OrbitSession | null {
  if (typeof window === "undefined") return null;
  const token = localStorage.getItem("orbit_token");
  const role = localStorage.getItem("orbit_role") as "admin" | "user" | "guest" | null;
  const display_name = localStorage.getItem("orbit_name") || "User";
  const ai_access = localStorage.getItem("orbit_ai_access") === "true";
  const subscription_status = localStorage.getItem("orbit_sub_status") || (role === "admin" ? "active" : "inactive");
  if (!token || (role !== "admin" && role !== "user" && role !== "guest")) return null;
  try {
    const parts = token.split(".");
    if (parts.length !== 2 && parts.length !== 3) {
      clearStoredSession();
      return null;
    }
    const payloadPart = parts.length === 3 ? parts[1] : parts[0];
    const b64 = payloadPart.replace(/-/g, "+").replace(/_/g, "/");
    const padded = b64 + "=".repeat((4 - (b64.length % 4)) % 4);
    const payload = JSON.parse(atob(padded));
    if (payload?.exp && Number(payload.exp) * 1000 <= Date.now()) {
      clearStoredSession();
      return null;
    }
  } catch {
    // Do not wipe valid sessions if client-side decode fails; backend verify_token() is authoritative.
  }
  return { token, role, display_name, ai_access, subscription_status };
}

export function setStoredSession(session: OrbitSession): void {
  if (typeof window === "undefined") return;
  localStorage.setItem("orbit_token", session.token);
  localStorage.setItem("orbit_role", session.role);
  localStorage.setItem("orbit_name", session.display_name);
  localStorage.setItem("orbit_ai_access", String(Boolean(session.ai_access ?? (session.role === "admin"))));
  localStorage.setItem(
    "orbit_sub_status",
    session.subscription_status || (session.role === "admin" ? "active" : "inactive")
  );
  window.dispatchEvent(new Event("orbit:auth-changed"));
}

export function clearStoredSession(): void {
  if (typeof window === "undefined") return;
  invalidateApiCache();
  const keysToRemove: string[] = [];
  for (let i = 0; i < localStorage.length; i++) {
    const k = localStorage.key(i);
    if (k && k.startsWith("orbit_")) keysToRemove.push(k);
  }
  keysToRemove.forEach((k) => localStorage.removeItem(k));
  try {
    sessionStorage.clear();
  } catch {
    /* ignore */
  }
  window.dispatchEvent(new Event("orbit:auth-changed"));
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const session = getStoredSession();
  const method = (init?.method || "GET").toUpperCase();
  const isGet = method === "GET";
  const cacheableGet = isGet && !path.startsWith("/api/auth/me") && !path.startsWith("/api/voice/");
  const cacheKey = `${session?.token || "anon"}:${path}`;

  if (cacheableGet) {
    const cached = getCache.get(cacheKey);
    if (cached && cached.expiresAt > Date.now()) {
      return cached.data as T;
    }
    const existingInflight = inflightGets.get(cacheKey);
    if (existingInflight) {
      return existingInflight as Promise<T>;
    }
  } else if (!isGet) {
    invalidateApiCache();
  }

  const runFetch = async (): Promise<T> => {
    let res: Response;
    try {
      res = await fetch(`${API_BASE}${path}`, {
        ...init,
        headers: {
          ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
          ...(session?.token ? { Authorization: `Bearer ${session.token}` } : {}),
          ...(init?.headers || {})
        },
        cache: "no-store"
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Network error";
      throw new Error(`Unable to reach ORBIT backend (${API_BASE}): ${msg}`);
    }
    if (res.status === 401 && (path === "/api/auth/me" || !path.startsWith("/api/auth/"))) {
      clearStoredSession();
    }
    if (!res.ok) {
      const errText = await res.text();
      throw new Error(`API ${res.status}: ${errText}`);
    }
    const data = (await res.json()) as T;
    if (cacheableGet) {
      getCache.set(cacheKey, { expiresAt: Date.now() + GET_CACHE_TTL_MS, data });
    }
    return data;
  };

  if (cacheableGet) {
    const p = runFetch().finally(() => {
      inflightGets.delete(cacheKey);
    });
    inflightGets.set(cacheKey, p);
    return p;
  }
  return runFetch();
}

export const api = {
  baseUrl: API_BASE,
  wsUrl: (token?: string) => {
    const wsBase = API_BASE.replace(/^http/, "ws");
    return `${wsBase}/ws/orbit${token ? `?token=${encodeURIComponent(token)}` : ""}`;
  },
  authStatus: () => request<any>("/api/auth/status"),
  setupAdmin: (username: string, password: string, display_name = "Boss") =>
    request<any>("/api/auth/setup-admin", { method: "POST", body: JSON.stringify({ username, password, display_name }) }),
  loginAdmin: (username: string, password: string) =>
    request<any>("/api/auth/login", { method: "POST", body: JSON.stringify({ username, password }) }),
  sendRegistrationOtp: (body: { username: string; email: string; password: string; confirm_password: string; display_name?: string }) =>
    request<any>("/api/auth/register/send-otp", { method: "POST", body: JSON.stringify(body) }),
  verifyRegistrationOtp: (body: { email: string; otp: string }) =>
    request<any>("/api/auth/register/verify-otp", { method: "POST", body: JSON.stringify(body) }),
  sendLoginOtp: (email: string) =>
    request<any>("/api/auth/login/send-otp", { method: "POST", body: JSON.stringify({ email }) }),
  verifyLoginOtp: (email: string, otp: string) =>
    request<any>("/api/auth/login/verify-otp", { method: "POST", body: JSON.stringify({ email, otp }) }),
  forgotPassword: (email: string) =>
    request<any>("/api/auth/forgot-password", { method: "POST", body: JSON.stringify({ email }) }),
  resetPassword: (body: { token: string; new_password: string; confirm_password: string }) =>
    request<any>("/api/auth/reset-password", { method: "POST", body: JSON.stringify(body) }),
  loginGuest: (name: string) =>
    request<any>("/api/auth/guest", { method: "POST", body: JSON.stringify({ name }) }),
  logout: () => request<any>("/api/auth/logout", { method: "POST" }),
  authMe: () => request<any>("/api/auth/me"),
  getSubscription: () => request<any>("/api/subscription/me"),
  subscribeMonthly: () => request<any>("/api/subscription/subscribe", { method: "POST" }),
  createSubscriptionCheckout: (success_url: string, cancel_url: string) =>
    request<any>("/api/subscription/checkout", { method: "POST", body: JSON.stringify({ success_url, cancel_url }) }),
  verifySubscriptionCheckout: (session_id: string) =>
    request<any>("/api/subscription/verify-checkout", { method: "POST", body: JSON.stringify({ session_id }) }),
  cancelSubscription: () => request<any>("/api/subscription/cancel", { method: "POST" }),
  restoreSubscription: () => request<any>("/api/subscription/restore", { method: "POST" }),
  adminListUsers: (search?: string, role?: string) => {
    const sp = new URLSearchParams();
    if (search) sp.set("search", search);
    if (role) sp.set("role", role);
    return request<any>(`/api/admin/users${sp.toString() ? `?${sp}` : ""}`);
  },
  adminUpdateUser: (id: number, body: { role?: string; is_active?: boolean }) =>
    request<any>(`/api/admin/users/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  adminDeleteUser: (id: number) =>
    request<any>(`/api/admin/users/${id}`, { method: "DELETE" }),
  getDashboard: () => request<any>("/api/dashboard"),
  listTitles: (params?: Record<string, string | number | boolean | undefined>) => {
    const sp = new URLSearchParams();
    Object.entries(params || {}).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== null) sp.set(k, String(v));
    });
    const qs = sp.toString();
    return request<any>(`/api/library/titles${qs ? `?${qs}` : ""}`);
  },
  getTitle: (id: number | string) => request<any>(`/api/library/titles/${id}`),
  createTitle: (body: any) => request<any>("/api/library/titles", { method: "POST", body: JSON.stringify(body) }),
  updateTitle: (id: number, body: any) => request<any>(`/api/library/titles/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteTitle: (id: number) => request<any>(`/api/library/titles/${id}`, { method: "DELETE" }),
  refreshTitleMetadata: (id: number) => request<any>(`/api/library/titles/${id}/refresh-metadata`, { method: "POST" }),
  setRating: (id: number, body: any) => request<any>(`/api/library/titles/${id}/rating`, { method: "PUT", body: JSON.stringify(body) }),
  listCustomLists: () => request<any>("/api/library/lists"),
  createCustomList: (name: string, description?: string) =>
    request<any>("/api/library/lists", { method: "POST", body: JSON.stringify({ name, description }) }),
  addTitleToList: (listId: number, titleId: number) =>
    request<any>(`/api/library/lists/${listId}/items`, { method: "POST", body: JSON.stringify({ title_id: titleId }) }),
  toggleEpisode: (episodeId: number, body: any) =>
    request<any>(`/api/series/episodes/${episodeId}/toggle`, { method: "POST", body: JSON.stringify(body) }),
  markSeasonWatched: (titleId: number, seasonNumber: number) =>
    request<any>(`/api/series/${titleId}/seasons/${seasonNumber}/mark-watched`, { method: "POST" }),
  listHistory: (params?: Record<string, string | number | undefined>) => {
    const sp = new URLSearchParams();
    Object.entries(params || {}).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== null) sp.set(k, String(v));
    });
    return request<any>(`/api/history${sp.toString() ? `?${sp}` : ""}`);
  },
  recordSession: (body: any) => request<any>("/api/history/sessions", { method: "POST", body: JSON.stringify(body) }),
  logNaturalCommand: (command: string, confirmRewatch = false) =>
    request<any>("/api/history/natural", { method: "POST", body: JSON.stringify({ command, confirm_rewatch: confirmRewatch }) }),
  oneCommandImport: (body: any) => request<any>("/api/imports/one-command", { method: "POST", body: JSON.stringify(body) }),
  previewBulkImport: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<any>("/api/imports/bulk/preview", { method: "POST", body: fd });
  },
  commitBulkImport: (jobId: number, resolutions: Record<string, any> = {}) =>
    request<any>("/api/imports/bulk/commit", { method: "POST", body: JSON.stringify({ job_id: jobId, resolutions, skip_duplicates: true }) }),
  getCinemaDna: () => request<any>("/api/intelligence/dna"),
  getRecommendations: (category?: string, genre?: string) => {
    const sp = new URLSearchParams();
    if (category) sp.set("category", category);
    if (genre) sp.set("genre", genre);
    return request<any>(`/api/intelligence/recommendations${sp.toString() ? `?${sp}` : ""}`);
  },
  submitRecFeedback: (body: { title_id?: number; external_tmdb_id?: string; title_name: string; feedback_type: string }) =>
    request<any>("/api/intelligence/recommendations/feedback", { method: "POST", body: JSON.stringify(body) }),
  getFranchises: (orderBy = "release") => request<any>(`/api/intelligence/franchises?order_by=${orderBy}`),
  getAnalytics: (year?: number) => request<any>(`/api/intelligence/analytics${year ? `?year=${year}` : ""}`),
  getWatchingTime: (year?: number) => request<any>(`/api/intelligence/watching-time${year ? `?year=${year}` : ""}`),
  generatePdf: (body: any) => request<any>("/api/reports/generate", { method: "POST", body: JSON.stringify(body) }),
  listPdfExports: () => request<any>("/api/reports"),
  generateExcel: () => request<any>("/api/reports/excel", { method: "POST" }),
  downloadBlob: async (path: string, filename: string) => {
    const session = getStoredSession();
    const res = await fetch(`${API_BASE}${path}`, {
      headers: session?.token ? { Authorization: `Bearer ${session.token}` } : {},
      cache: "no-store",
    });
    if (!res.ok) {
      const errText = await res.text();
      throw new Error(`Download failed (${res.status}): ${errText}`);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
  getAgentStatus: () => request<any>("/api/agent/status"),
  agentChat: (message: string, conversationId?: number | null, voiceInput = false) =>
    request<any>("/api/agent/chat", { method: "POST", body: JSON.stringify({ message, conversation_id: conversationId, voice_input: voiceInput }) }),
  agentConfirm: (confirmationToken: string, approved: boolean) =>
    request<any>("/api/agent/confirm", { method: "POST", body: JSON.stringify({ confirmation_token: confirmationToken, approved }) }),
  agentNewConversation: () => request<any>("/api/agent/new-conversation", { method: "POST" }),
  getAgentActions: () => request<any>("/api/agent/actions"),
  getProviders: () => request<any>("/api/settings/providers"),
  createBackup: () => request<any>("/api/settings/backup", { method: "POST" }),
  listBackups: () => request<any>("/api/settings/backups"),
  explicitRefresh: (body: any) => request<any>("/api/settings/explicit-refresh", { method: "POST", body: JSON.stringify(body) }),
  voiceStatus: () => request<any>("/api/voice/status"),
  voiceActivate: () => request<any>("/api/voice/activate", { method: "POST" }),
  voiceSleep: () => request<any>("/api/voice/sleep", { method: "POST" }),
  voiceWake: () => request<any>("/api/voice/wake", { method: "POST" }),
  voiceStart: () => request<any>("/api/voice/start", { method: "POST" }),
  voicePause: () => request<any>("/api/voice/pause", { method: "POST" }),
  voiceResume: () => request<any>("/api/voice/resume", { method: "POST" }),
  voiceShutdown: () => request<any>("/api/voice/shutdown", { method: "POST" }),
  voiceExit: () => request<any>("/api/voice/exit", { method: "POST" }),
  voiceCommand: (text: string, signal?: AbortSignal) =>
    request<any>("/api/voice/command", { method: "POST", body: JSON.stringify({ text }), signal }),
  voiceEvents: (after?: string) => request<any>(`/api/voice/events${after ? `?after=${encodeURIComponent(after)}` : ""}`)
};
