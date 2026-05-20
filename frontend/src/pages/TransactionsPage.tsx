/**
 * Transactions page: list, create, filter transactions.
 * Shows cleared/pending status, optimistic locking version in edit modal.
 */
import { useEffect, useState, FormEvent } from 'react';
import api from '../services/api';
import type { Transaction, Account } from '../types';

export default function TransactionsPage() {
    const [transactions, setTransactions] = useState<Transaction[]>([]);
    const [accounts, setAccounts] = useState<Account[]>([]);
    const [showForm, setShowForm] = useState(false);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');

    // Form state
    const [accountId, setAccountId] = useState('');
    const [date, setDate] = useState(new Date().toISOString().split('T')[0]);
    const [amount, setAmount] = useState('');
    const [payee, setPayee] = useState('');
    const [memo, setMemo] = useState('');

    // Filters
    const [filterAccount, setFilterAccount] = useState('');
    const [search, setSearch] = useState('');

    const fetchData = async () => {
        const params = new URLSearchParams();
        if (filterAccount) params.set('account_id', filterAccount);
        if (search) params.set('search', search);

        const [txnRes, acctRes] = await Promise.all([
            api.get(`/transactions/?${params.toString()}`),
            api.get('/accounts/'),
        ]);
        setTransactions(txnRes.data);
        setAccounts(acctRes.data);
        setLoading(false);
    };

    useEffect(() => { fetchData(); }, [filterAccount, search]);

    const handleCreate = async (e: FormEvent) => {
        e.preventDefault();
        setError('');
        try {
            await api.post('/transactions/', {
                account_id: parseInt(accountId),
                transaction_date: new Date(date + 'T00:00:00Z').toISOString(),
                amount,
                payee: payee || null,
                memo: memo || null,
            });
            setShowForm(false);
            setAmount('');
            setPayee('');
            setMemo('');
            fetchData();
        } catch (err: any) {
            setError(err?.response?.data?.detail?.message || 'Failed to create transaction');
        }
    };

    const handleDelete = async (id: number) => {
        if (!confirm('Delete this transaction?')) return;
        await api.delete(`/transactions/${id}`);
        fetchData();
    };

    if (loading) {
        return <div className="flex items-center justify-center h-64" style={{ color: 'var(--color-text-muted)' }}>Loading...</div>;
    }

    return (
        <div className="space-y-6 fade-in">
            <div className="flex items-center justify-between">
                <h1 className="text-2xl font-bold">Transactions</h1>
                <button className="btn btn-primary" onClick={() => setShowForm(!showForm)}>
                    {showForm ? 'Cancel' : '+ New Transaction'}
                </button>
            </div>

            {/* Filters */}
            <div className="card flex flex-col sm:flex-row gap-3">
                <div className="flex-1">
                    <input
                        className="input"
                        placeholder="Search payee or memo..."
                        value={search}
                        onChange={(e) => setSearch(e.target.value)}
                    />
                </div>
                <div>
                    <select
                        className="input"
                        value={filterAccount}
                        onChange={(e) => setFilterAccount(e.target.value)}
                    >
                        <option value="">All Accounts</option>
                        {accounts.map((a) => (
                            <option key={a.id} value={a.id}>{a.name}</option>
                        ))}
                    </select>
                </div>
            </div>

            {/* Create Form */}
            {showForm && (
                <div className="card">
                    <h2 className="text-lg font-semibold mb-4">New Transaction</h2>
                    {error && (
                        <div className="mb-4 p-3 rounded-lg text-sm" style={{ background: 'rgba(239,68,68,0.1)', color: 'var(--color-danger)' }}>
                            {error}
                        </div>
                    )}
                    <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <div>
                            <label className="label" htmlFor="txn-account">Account</label>
                            <select id="txn-account" className="input" value={accountId} onChange={e => setAccountId(e.target.value)} required>
                                <option value="">Select account</option>
                                {accounts.map((a) => (
                                    <option key={a.id} value={a.id}>{a.name}</option>
                                ))}
                            </select>
                        </div>
                        <div>
                            <label className="label" htmlFor="txn-date">Date</label>
                            <input id="txn-date" type="date" className="input" value={date} onChange={e => setDate(e.target.value)} required />
                        </div>
                        <div>
                            <label className="label" htmlFor="txn-amount">Amount</label>
                            <input id="txn-amount" type="number" step="0.01" className="input" value={amount} onChange={e => setAmount(e.target.value)} required placeholder="-50.00" />
                        </div>
                        <div>
                            <label className="label" htmlFor="txn-payee">Payee</label>
                            <input id="txn-payee" className="input" value={payee} onChange={e => setPayee(e.target.value)} placeholder="Grocery Store" />
                        </div>
                        <div className="sm:col-span-2">
                            <label className="label" htmlFor="txn-memo">Memo</label>
                            <input id="txn-memo" className="input" value={memo} onChange={e => setMemo(e.target.value)} placeholder="Weekly groceries" />
                        </div>
                        <div className="sm:col-span-2">
                            <button type="submit" className="btn btn-primary">Add Transaction</button>
                        </div>
                    </form>
                </div>
            )}

            {/* Transaction List */}
            <div className="card">
                {transactions.length === 0 ? (
                    <p className="text-center py-8" style={{ color: 'var(--color-text-muted)' }}>No transactions found.</p>
                ) : (
                    <div className="divide-y" style={{ borderColor: 'var(--color-border)' }}>
                        {transactions.map((txn) => (
                            <div key={txn.id} className="flex items-center justify-between py-3 first:pt-0 last:pb-0 group">
                                <div className="flex-1 min-w-0">
                                    <div className="flex items-center gap-2">
                                        <p className="font-medium text-sm text-white truncate">{txn.payee || 'No payee'}</p>
                                        <span className={`badge text-xs ${txn.cleared ? 'badge-success' : 'badge-warning'}`}>
                                            {txn.cleared ? '✓ Cleared' : '○ Pending'}
                                        </span>
                                        {txn.reconciled && (
                                            <span className="badge badge-success text-xs">🔒 Reconciled</span>
                                        )}
                                    </div>
                                    <p className="text-xs mt-0.5 truncate" style={{ color: 'var(--color-text-muted)' }}>
                                        {new Date(txn.transaction_date).toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' })}
                                        {txn.memo ? ` • ${txn.memo}` : ''}
                                    </p>
                                </div>
                                <div className="flex items-center gap-3">
                                    <span className={`font-semibold ${parseFloat(txn.amount) >= 0 ? 'amount-positive' : 'amount-negative'}`}>
                                        {parseFloat(txn.amount) >= 0 ? '+' : ''}${Math.abs(parseFloat(txn.amount)).toLocaleString('en-US', { minimumFractionDigits: 2 })}
                                    </span>
                                    {!txn.reconciled && (
                                        <button
                                            onClick={() => handleDelete(txn.id)}
                                            className="opacity-0 group-hover:opacity-100 text-xs px-2 py-1 rounded transition-opacity"
                                            style={{ color: 'var(--color-danger)' }}
                                        >
                                            ✕
                                        </button>
                                    )}
                                </div>
                            </div>
                        ))}
                    </div>
                )}
            </div>
        </div>
    );
}
