/**
 * Auth context: provides login state and auth actions to the entire app.
 */
import { createContext, useContext, useState, useEffect } from 'react';
import type { ReactNode } from 'react';
import api, { setTokens, clearTokens, getAccessToken } from '../services/api';
import type { User } from '../types';

interface AuthContextType {
    user: User | null;
    isLoading: boolean;
    login: (email: string, password: string) => Promise<void>;
    register: (email: string, password: string) => Promise<void>;
    logout: () => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
    const [user, setUser] = useState<User | null>(null);
    const [isLoading, setIsLoading] = useState(true);

    // Try to load user on mount if token exists
    useEffect(() => {
        const token = getAccessToken();
        if (token) {
            // Decode user from token (JWT sub claim)
            try {
                const payload = JSON.parse(atob(token.split('.')[1]));
                setUser({ id: parseInt(payload.sub), email: '', is_active: true, created_at: '' });
            } catch {
                clearTokens();
            }
        }
        setIsLoading(false);
    }, []);

    const login = async (email: string, password: string) => {
        const { data } = await api.post('/auth/login', { email, password });
        setTokens(data.access_token, data.refresh_token);
        const payload = JSON.parse(atob(data.access_token.split('.')[1]));
        setUser({ id: parseInt(payload.sub), email, is_active: true, created_at: '' });
    };

    const register = async (email: string, password: string) => {
        await api.post('/auth/register', { email, password });
        await login(email, password);
    };

    const logout = async () => {
        // MISS-1 FIX: Revoke refresh token on the server before clearing local
        const refreshToken = localStorage.getItem('refresh_token');
        if (refreshToken) {
            try {
                await api.post('/auth/logout', { refresh_token: refreshToken });
            } catch {
                // Best-effort: even if revocation fails, clear local state
            }
        }
        clearTokens();
        setUser(null);
    };

    return (
        <AuthContext.Provider value={{ user, isLoading, login, register, logout }}>
            {children}
        </AuthContext.Provider>
    );
}

export function useAuth(): AuthContextType {
    const ctx = useContext(AuthContext);
    if (!ctx) throw new Error('useAuth must be used within AuthProvider');
    return ctx;
}
