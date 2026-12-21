/**
 * frontend/src/context/AuthContext.jsx
 * Holds authenticated user session, JWT login/register actions, and role routing.
 */
import React, { createContext, useContext, useEffect, useState } from 'react';
import api, {
  clearStoredSession,
  getStoredSession,
  registerForceLogout,
  saveStoredSession,
} from '../api/client';

const AuthContext = createContext(null);

export function getDefaultPortalPath(user) {
  if (!user) return '/';
  if (user.role === 'WORKER') return '/floor';
  if (user.role === 'SUPERVISOR') return '/manager/verify';
  if (user.role === 'BUSINESS_ADMIN' || user.role === 'WAREHOUSE_MANAGER') return '/manager';
  return '/';
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => getStoredSession().user);
  const [loading, setLoading] = useState(false);

  const logout = () => {
    clearStoredSession();
    setUser(null);
  };

  useEffect(() => {
    registerForceLogout(logout);
  }, []);

  const refreshProfile = async () => {
    const token = getStoredSession().access;
    if (!token) return null;
    try {
      const res = await api.get('/api/users/profile/');
      saveStoredSession({ user: res.data });
      setUser(res.data);
      return res.data;
    } catch {
      return null;
    }
  };

  const login = async (username, password) => {
    setLoading(true);
    try {
      const res = await api.post('/api/users/login/', { username, password });
      saveStoredSession({
        access: res.data.access,
        refresh: res.data.refresh,
        user: res.data.user,
      });
      setUser(res.data.user);
      return res.data.user;
    } finally {
      setLoading(false);
    }
  };

  const registerCustomer = async (payload) => {
    setLoading(true);
    try {
      await api.post('/api/users/register/', payload);
      return await login(payload.username, payload.password);
    } finally {
      setLoading(false);
    }
  };

  const registerBusiness = async (payload) => {
    setLoading(true);
    try {
      await api.post('/api/users/register-business/', payload);
      return await login(payload.username, payload.password);
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        login,
        logout,
        refreshProfile,
        registerCustomer,
        registerBusiness,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
