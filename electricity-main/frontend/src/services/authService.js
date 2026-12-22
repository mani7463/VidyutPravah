import { API_CONFIG } from "../constants/config";
import { apiRequest, saveStoredSession } from "./apiClient";

export const AuthService = {
  async login(role, identifier, password) {
    const endpoint = API_CONFIG.ENDPOINTS.auth[role];
    if (!endpoint) throw new Error(`Unsupported role: ${role}`);
    const session = await apiRequest(endpoint, {
      method: "POST",
      body: JSON.stringify({ identifier: identifier.trim(), password }),
    });
    saveStoredSession(session);
    return session;
  },

  logout() {
    saveStoredSession(null);
  },
};
