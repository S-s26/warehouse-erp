/**
 * frontend/src/api/client.js
 * Central Axios HTTP client with automatic JWT Bearer injection & silent token refresh.
 */
import axios from 'axios';

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '';

const STORAGE_KEYS = {
  ACCESS: 'erp_access_token',
  REFRESH: 'erp_refresh_token',
  USER: 'erp_user_session',
};

let forceLogoutHandler = null;
export function registerForceLogout(handler) {
  forceLogoutHandler = handler;
}

export function getStoredSession() {
  try {
    const raw = localStorage.getItem(STORAGE_KEYS.USER);
    return {
      access: localStorage.getItem(STORAGE_KEYS.ACCESS),
      refresh: localStorage.getItem(STORAGE_KEYS.REFRESH),
      user: raw ? JSON.parse(raw) : null,
    };
  } catch {
    return { access: null, refresh: null, user: null };
  }
}

export function saveStoredSession({ access, refresh, user }) {
  if (access) localStorage.setItem(STORAGE_KEYS.ACCESS, access);
  if (refresh) localStorage.setItem(STORAGE_KEYS.REFRESH, refresh);
  if (user) localStorage.setItem(STORAGE_KEYS.USER, JSON.stringify(user));
}

export function clearStoredSession() {
  localStorage.removeItem(STORAGE_KEYS.ACCESS);
  localStorage.removeItem(STORAGE_KEYS.REFRESH);
  localStorage.removeItem(STORAGE_KEYS.USER);
}

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: { 'Content-Type': 'application/json' },
  timeout: 15000,
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem(STORAGE_KEYS.ACCESS);
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

let refreshPromise = null;

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const original = error.config;
    if (error.response?.status === 401 && !original._retry && !original.url?.includes('/login/')) {
      const refreshToken = localStorage.getItem(STORAGE_KEYS.REFRESH);
      if (refreshToken) {
        original._retry = true;
        try {
          if (!refreshPromise) {
            refreshPromise = axios
              .post(`${API_BASE_URL}/api/users/token/refresh/`, { refresh: refreshToken })
              .finally(() => {
                refreshPromise = null;
              });
          }
          const res = await refreshPromise;
          localStorage.setItem(STORAGE_KEYS.ACCESS, res.data.access);
          original.headers.Authorization = `Bearer ${res.data.access}`;
          return api(original);
        } catch {
          clearStoredSession();
          if (forceLogoutHandler) forceLogoutHandler();
        }
      }
    }
    return Promise.reject(error);
  }
);

export function extractApiError(err, fallback = 'Something went wrong. Please try again.') {
  const data = err?.response?.data;
  if (!data) return err?.message || fallback;
  if (typeof data === 'string') return data;
  if (data.detail) return data.detail;
  if (data.message) return data.message;
  const firstKey = Object.keys(data)[0];
  if (firstKey) {
    const val = data[firstKey];
    if (Array.isArray(val) && val.length > 0) return `${firstKey}: ${val[0]}`;
    if (typeof val === 'string') return `${firstKey}: ${val}`;
  }
  return fallback;
}

export default api;
