import { createContext, useContext, useEffect, useState } from 'react';
import { api, setUnauthorizedHandler } from '../services/api.js';

const Ctx = createContext(null);
export const useAuth = () => useContext(Ctx);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem('infrascan_user'));
    } catch {
      return null;
    }
  });

  const finish = ({ token, user: u }) => {
    localStorage.setItem('infrascan_token', token);
    localStorage.setItem('infrascan_user', JSON.stringify(u));
    setUser(u);
  };

  const login = async (c) => finish(await api.login(c));
  const register = async (u) => finish(await api.register(u));

  const logout = async () => {
    try {
      if (localStorage.getItem('infrascan_token')) {
        await api.logout();
      }
    } catch {
      // ignore logout error if token already expired
    } finally {
      localStorage.removeItem('infrascan_token');
      localStorage.removeItem('infrascan_user');
      setUser(null);
    }
  };

  const updateProfile = async (p) => {
    const updated = await api.updateProfile(p);
    localStorage.setItem('infrascan_user', JSON.stringify(updated));
    setUser(updated);
    return updated;
  };

  useEffect(() => {
    setUnauthorizedHandler(() => setUser(null));
  }, []);

  return (
    <Ctx.Provider value={{ user, login, register, logout, updateProfile }}>
      {children}
    </Ctx.Provider>
  );
}
