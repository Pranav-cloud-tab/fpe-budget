/**
 * Navigation sidebar for the app shell.
 */
import { NavLink, useNavigate } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';

const links = [
    { to: '/', label: 'Dashboard', icon: '📊' },
    { to: '/accounts', label: 'Accounts', icon: '🏦' },
    { to: '/transactions', label: 'Transactions', icon: '💳' },
    { to: '/budgets', label: 'Budgets', icon: '📋' },
    { to: '/goals', label: 'Goals', icon: '🎯' },
];

export default function Sidebar() {
    const { logout } = useAuth();
    const navigate = useNavigate();

    const handleLogout = () => {
        logout();
        navigate('/login');
    };

    return (
        <aside className="w-64 shrink-0 flex flex-col h-screen sticky top-0" style={{
            background: 'var(--color-surface)',
            borderRight: '1px solid var(--color-border)',
        }}>
            {/* Logo */}
            <div className="p-5 flex items-center gap-3" style={{ borderBottom: '1px solid var(--color-border)' }}>
                <div className="w-9 h-9 rounded-xl flex items-center justify-center bg-gradient-to-br from-[var(--color-primary)] to-[var(--color-primary-hover)]">
                    <span className="text-lg">💰</span>
                </div>
                <span className="font-bold text-lg text-white">FPE Budget</span>
            </div>

            {/* Nav links */}
            <nav className="flex-1 p-3 space-y-1">
                {links.map(({ to, label, icon }) => (
                    <NavLink
                        key={to}
                        to={to}
                        end={to === '/'}
                        className={({ isActive }) =>
                            `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${isActive
                                ? 'bg-[var(--color-primary)] text-white'
                                : 'hover:bg-[var(--color-surface-raised)]'
                            }`
                        }
                        style={({ isActive }) => ({
                            color: isActive ? 'white' : 'var(--color-text-muted)',
                        })}
                    >
                        <span className="text-base">{icon}</span>
                        {label}
                    </NavLink>
                ))}
            </nav>

            {/* Logout */}
            <div className="p-3" style={{ borderTop: '1px solid var(--color-border)' }}>
                <button
                    onClick={handleLogout}
                    className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors hover:bg-[var(--color-surface-raised)]"
                    style={{ color: 'var(--color-text-muted)' }}
                >
                    <span className="text-base">🚪</span>
                    Sign Out
                </button>
            </div>
        </aside>
    );
}
