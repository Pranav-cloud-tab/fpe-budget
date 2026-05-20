/**
 * Accounts page: list accounts, create new account with opening balance.
 */
import { useEffect, useState, FormEvent } from 'react';
import api from '../services/api';
import type { Account } from '../types';

export default function AccountsPage() {
    const [accounts, setAccounts] = useState<Account[]>([]);
    const [showForm, setShowForm] = useState(false);
    const [name, setName] = useState('');
    const [type, setType] = useState('bank');
    const [currency, setCurrency] = useState('USD');
    const [openingBalance, setOpeningBalance] = useState('0.00');
    const [error, setError] = useState('');
    const [loading, setLoading] = useState(true);

    const fetchAccounts = async () => {
        const { data } = await api.get('/accounts/');
        setAccounts(data);
        setLoading(false);
    };

    useEffect(() => { fetchAccounts(); }, []);

    const handleCreate = async (e: FormEvent) => {
        e.preventDefault();
        setError('');
        try {
            await api.post('/accounts/', {
                name,
                type,
                currency,
                opening_balance: openingBalance,
            });
            setShowForm(false);
            setName('');
            setOpeningBalance('0.00');
            fetchAccounts();
        } catch (err: any) {
            setError(err?.response?.data?.detail?.message || 'Failed to create account');
        }
    };

    const handleDelete = async (id: number) => {
        if (!confirm('Are you sure? This will soft-delete the account.')) return;
        await api.delete(`/accounts/${id}`);
        fetchAccounts();
    };

    if (loading) {
        return <div className="flex items-center justify-center h-64" style={{ color: 'var(--color-text-muted)' }}>Loading...</div>;
    }

    return (
        <div className="space-y-6 fade-in">
            <div className="flex items-center justify-between">
                <h1 className="text-2xl font-bold">Accounts</h1>
                <button className="btn btn-primary" onClick={() => setShowForm(!showForm)}>
                    {showForm ? 'Cancel' : '+ New Account'}
                </button>
            </div>

            {/* Create Form */}
            {showForm && (
                <div className="card">
                    <h2 className="text-lg font-semibold mb-4">New Account</h2>
                    {error && (
                        <div className="mb-4 p-3 rounded-lg text-sm" style={{ background: 'rgba(239,68,68,0.1)', color: 'var(--color-danger)' }}>
                            {error}
                        </div>
                    )}
                    <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <div>
                            <label className="label" htmlFor="acct-name">Name</label>
                            <input id="acct-name" className="input" value={name} onChange={e => setName(e.target.value)} required />
                        </div>
                        <div>
                            <label className="label" htmlFor="acct-type">Type</label>
                            <select id="acct-type" className="input" value={type} onChange={e => setType(e.target.value)}>
                                <option value="bank">Bank</option>
                                <option value="cash">Cash</option>
                                <option value="credit_card">Credit Card</option>
                            </select>
                        </div>
                        <div>
                            <label className="label" htmlFor="acct-currency">Currency</label>
                            <input id="acct-currency" className="input" value={currency} onChange={e => setCurrency(e.target.value)} maxLength={3} />
                        </div>
                        <div>
                            <label className="label" htmlFor="acct-balance">Opening Balance</label>
                            <input id="acct-balance" className="input" type="number" step="0.01" value={openingBalance} onChange={e => setOpeningBalance(e.target.value)} />
                        </div>
                        <div className="sm:col-span-2">
                            <button type="submit" className="btn btn-primary">Create Account</button>
                        </div>
                    </form>
                </div>
            )}

            {/* Account List */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {accounts.map((acct) => (
                    <div key={acct.id} className="card">
                        <div className="flex items-start justify-between">
                            <div>
                                <p className="font-semibold text-white text-lg">{acct.name}</p>
                                <p className="text-xs mt-0.5" style={{ color: 'var(--color-text-muted)' }}>
                                    {acct.type} • {acct.currency}
                                </p>
                            </div>
                            <button
                                onClick={() => handleDelete(acct.id)}
                                className="text-xs px-2 py-1 rounded hover:bg-[var(--color-surface-raised)]"
                                style={{ color: 'var(--color-danger)' }}
                                title="Delete account"
                            >
                                ✕
                            </button>
                        </div>
                        <p className={`text-2xl font-bold mt-4 ${parseFloat(acct.balance) >= 0 ? 'amount-positive' : 'amount-negative'}`}>
                            ${parseFloat(acct.balance).toLocaleString('en-US', { minimumFractionDigits: 2 })}
                        </p>
                        <span className={`badge mt-3 ${acct.is_active ? 'badge-success' : 'badge-warning'}`}>
                            {acct.is_active ? 'Active' : 'Inactive'}
                        </span>
                    </div>
                ))}
            </div>
        </div>
    );
}
