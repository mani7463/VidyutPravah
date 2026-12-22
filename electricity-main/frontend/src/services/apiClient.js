import { API_CONFIG } from "../constants/config";

export const SESSION_STORAGE_KEY = "vidyutpravah_jwt_session_v4";

export function loadStoredSession() {
  try {
    const raw = sessionStorage.getItem(SESSION_STORAGE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function saveStoredSession(session) {
  if (!session) {
    sessionStorage.removeItem(SESSION_STORAGE_KEY);
  } else {
    sessionStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(session));
  }
}

function createRequestId() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `req-${Date.now()}-${Math.floor(Math.random() * 10000)}`;
}

/**
 * Thin HTTP client targeting Main API (/api/v1) ONLY.
 * Attaches JWT Bearer token and X-Request-ID automatically.
 */
export async function apiRequest(path, options = {}) {
  const url = `${API_CONFIG.BASE_URL}${path}`;
  const session = loadStoredSession();
  const isFormData = options.body instanceof FormData;

  const headers = {
    "X-Request-ID": options.requestId || createRequestId(),
    ...(isFormData ? {} : { "Content-Type": "application/json" }),
    ...(session?.access_token ? { Authorization: `Bearer ${session.access_token}` } : {}),
    ...(options.headers || {}),
  };

  const response = await fetch(url, { ...options, headers });
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const errBody = await response.json();
      detail = errBody.detail || errBody.message || detail;
    } catch {
      // ignore non-JSON body
    }
    const err = new Error(detail);
    err.status = response.status;
    throw err;
  }
  if (response.status === 204) return null;
  return response.json();
}
