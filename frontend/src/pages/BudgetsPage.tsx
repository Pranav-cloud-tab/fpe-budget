/**
 * Budgets page: list budgets with spending progress bars.
 */
import { useEffect, useState, FormEvent } from 'react';
import api from '../services/api';
import type { Budget, Category } from '../types';

export default function BudgetsPage() {
    const [budgets, setBudgets] = useState<Budget[]>([]);
    const [categories, setCategories] = useState<Category[]>([]);
    const [showForm, setShowForm] = useState(false);
    const [categoryId, setCategoryId] = useState('');
    const [amount, setAmount] = useState('');
    const [period, setPeriod] = useState('monthly');
    const [loading, setLoading] = useState(true);

    const fetchData = async () => {
        const [bRes, cRes] = await Promise.all([
            api.get('/budgets/'),
            api.get('/categories/'),
        ]);
        setBudgets(bRes.data);
        setCategories(cRes.data);
        setLoading(false);
    };

    useEffect(() => { fetchData(); }, []);

    const handleCreate = async (e: FormEvent) => {
        e.preventDefault();
        await api.post('/budgets/', {
            category_id: parseInt(categoryId),
            amount,
            period,
            start_date: new Date().toISOString(),
        });
        setShowForm(false);
        fetchData();
    };

    if (loading) {
        return <div className="flex items-center justify-center h-64" style={{ color: 'var(--color-text-muted)' }}>Loading...</div>;
    }

    return (
        <div className="space-y-6 fade-in">
            <div className="flex items-center justify-between">
                <h1 className="text-2xl font-bold">Budgets</h1>
                <button className="btn btn-primary" onClick={() => setShowForm(!showForm)}>
                    {showForm ? 'Cancel' : '+ New Budget'}
                </button>
            </div>

            {showForm && (
                <div className="card">
                    <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                        <div>
                            <label className="label">Category</label>
                            <select className="input" value={categoryId} onChange={e => setCategoryId(e.target.value)} required>
                                <option value="">Select</option>
                                {categories.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
                            </select>
                        </div>
                        <div>
                            <label className="label">Amount</label>
                            <input className="input" type="number" step="0.01" min="0.01" value={amount} onChange={e => setAmount(e.target.value)} required />
                        </div>
                        <div>
                            <label className="label">Period</label>
                            <select className="input" value={period} onChange={e => setPeriod(e.target.value)}>
                                <option value="monthly">Monthly</option>
                                <option value="yearly">Yearly</option>
                            </select>
                        </div>
                        <div>
                            <button type="submit" className="btn btn-primary">Create Budget</button>
                        </div>
                    </form>
                </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {budgets.map((b) => {
                    const spent = parseFloat(b.spent);
                    const total = parseFloat(b.amount);
                    const pct = total > 0 ? Math.min((spent / total) * 100, 100) : 0;
                    const isOver = spent > total;
                    const catName = categories.find(c => c.id === b.category_id)?.name || 'Unknown';

                    return (
                        <div key={b.id} className="card">
                            <div className="flex items-center justify-between mb-2">
                                <p className="font-semibold text-white">{catName}</p>
                                <span className="badge" style={{
                                    background: isOver ? 'rgba(239,68,68,0.15)' : 'rgba(34,197,94,0.15)',
                                    color: isOver ? 'var(--color-danger)' : 'var(--color-success)',
                                }}>
                                    {b.period}
                                </span>
                            </div>
                            <div className="flex items-baseline gap-1 mb-3">
                                <span className="text-xl font-bold" style={{ color: isOver ? 'var(--color-danger)' : 'var(--color-text)' }}>
                                    ${spent.toLocaleString('en-US', { minimumFractionDigits: 2 })}
                                </span>
                                <span className="text-sm" style={{ color: 'var(--color-text-muted)' }}>
                                    / ${total.toLocaleString('en-US', { minimumFractionDigits: 2 })}
                                </span>
                            </div>
                            {/* Progress bar */}
                            <div className="w-full h-2 rounded-full" style={{ background: 'var(--color-surface-alt)' }}>
                                <div
                                    className="h-2 rounded-full transition-all duration-500"
                                    style={{
                                        width: `${pct}%`,
                                        background: isOver
                                            ? 'var(--color-danger)'
                                            : pct > 75
                                                ? 'var(--color-warning)'
                                                : 'var(--color-success)',
                                    }}
                                />
                            </div>
                            <p className="text-xs mt-2" style={{ color: 'var(--color-text-muted)' }}>
                                {isOver ? `Over budget by $${(spent - total).toFixed(2)}` : `$${parseFloat(b.remaining).toFixed(2)} remaining`}
                            </p>
                        </div>
                    );
                })}
            </div>
        </div>
    );
}
