/**
 * Dashboard page: shows account summary cards, recent transactions, and quick stats.
 */
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import api from '../services/api';
import type { Account, Transaction } from '../types';

export default function DashboardPage() {
    const [accounts, setAccounts] = useState<Account[]>([]);
    const [transactions, setTransactions] = useState<Transaction[]>([]);
    const [loading, setLoading] = useState(true);

    useEffect(() => {
        Promise.all([
            api.get('/accounts/'),
            api.get('/transactions/?page_size=5'),
        ]).then(([acctRes, txnRes]) => {
            setAccounts(acctRes.data);
            setTransactions(txnRes.data);
        }).finally(() => setLoading(false));
    }, []);

    const netWorth = accounts.reduce(
        (sum, a) => sum + parseFloat(a.balance),
        0
    );

    if (loading) {
        return (
            <div className="flex items-center justify-center h-64">
                <div className="text-lg" style={{ color: 'var(--color-text-muted)' }}>Loading...</div>
            </div>
        );
    }

    return (
        <div className="space-y-6 fade-in">
            {/* Net Worth Banner */}
            <div className="card" style={{ background: 'linear-gradient(135deg, var(--color-surface), var(--color-surface-raised))' }}>
                <p className="text-sm font-medium" style={{ color: 'var(--color-text-muted)' }}>Net Worth</p>
                <p className={`text-3xl font-bold mt-1 ${netWorth >= 0 ? 'amount-positive' : 'amount-negative'}`}>
                    ${netWorth.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                </p>
                <p className="text-xs mt-2" style={{ color: 'var(--color-text-muted)' }}>
                    Across {accounts.length} account{accounts.length !== 1 ? 's' : ''}
                </p>
            </div>

            {/* Account Cards */}
            <div>
                <div className="flex items-center justify-between mb-3">
                    <h2 className="text-lg font-semibold">Accounts</h2>
                    <Link to="/accounts" className="text-sm hover:underline" style={{ color: 'var(--color-primary-light)' }}>
                        View all →
                    </Link>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                    {accounts.map((acct) => (
                        <div key={acct.id} className="card hover:border-[var(--color-primary)] transition-colors cursor-pointer">
                            <div className="flex items-center justify-between">
                                <div>
                                    <p className="font-medium text-white">{acct.name}</p>
                                    <p className="text-xs mt-0.5" style={{ color: 'var(--color-text-muted)' }}>
                                        {acct.type} • {acct.currency}
                                    </p>
                                </div>
                                <span className={`badge ${acct.is_active ? 'badge-success' : 'badge-warning'}`}>
                                    {acct.is_active ? 'Active' : 'Inactive'}
                                </span>
                            </div>
                            <p className={`text-xl font-bold mt-3 ${parseFloat(acct.balance) >= 0 ? 'amount-positive' : 'amount-negative'}`}>
                                ${parseFloat(acct.balance).toLocaleString('en-US', { minimumFractionDigits: 2 })}
                            </p>
                        </div>
                    ))}

                    {accounts.length === 0 && (
                        <div className="card col-span-full text-center py-8">
                            <p style={{ color: 'var(--color-text-muted)' }}>No accounts yet.</p>
                            <Link to="/accounts" className="btn btn-primary mt-3 inline-flex">+ Add Account</Link>
                        </div>
                    )}
                </div>
            </div>

            {/* Recent Transactions */}
            <div>
                <div className="flex items-center justify-between mb-3">
                    <h2 className="text-lg font-semibold">Recent Transactions</h2>
                    <Link to="/transactions" className="text-sm hover:underline" style={{ color: 'var(--color-primary-light)' }}>
                        View all →
                    </Link>
                </div>
                <div className="card">
                    {transactions.length === 0 ? (
                        <p className="text-center py-6" style={{ color: 'var(--color-text-muted)' }}>No transactions yet.</p>
                    ) : (
                        <div className="divide-y" style={{ borderColor: 'var(--color-border)' }}>
                            {transactions.map((txn) => (
                                <div key={txn.id} className="flex items-center justify-between py-3 first:pt-0 last:pb-0">
                                    <div>
                                        <p className="font-medium text-sm text-white">{txn.payee || 'No payee'}</p>
                                        <p className="text-xs" style={{ color: 'var(--color-text-muted)' }}>
                                            {new Date(txn.transaction_date).toLocaleDateString()} • {txn.memo || ''}
                                        </p>
                                    </div>
                                    <div className="flex items-center gap-2">
                                        <span className={`badge ${txn.cleared ? 'badge-success' : 'badge-warning'}`}>
                                            {txn.cleared ? 'Cleared' : 'Pending'}
                                        </span>
                                        <span className={`font-semibold text-sm ${parseFloat(txn.amount) >= 0 ? 'amount-positive' : 'amount-negative'}`}>
                                            ${Math.abs(parseFloat(txn.amount)).toLocaleString('en-US', { minimumFractionDigits: 2 })}
                                        </span>
                                    </div>
                                </div>
                            ))}
                        </div>
                    )}
                </div>
            </div>
        </div>
    );
}
