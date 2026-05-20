/**
 * Goals page: track savings goals with progress bars.
 */
import { useEffect, useState, FormEvent } from 'react';
import api from '../services/api';
import type { Goal } from '../types';

export default function GoalsPage() {
    const [goals, setGoals] = useState<Goal[]>([]);
    const [showForm, setShowForm] = useState(false);
    const [name, setName] = useState('');
    const [targetAmount, setTargetAmount] = useState('');
    const [targetDate, setTargetDate] = useState('');
    const [loading, setLoading] = useState(true);

    const fetchGoals = async () => {
        const { data } = await api.get('/goals/');
        setGoals(data);
        setLoading(false);
    };

    useEffect(() => { fetchGoals(); }, []);

    const handleCreate = async (e: FormEvent) => {
        e.preventDefault();
        await api.post('/goals/', {
            name,
            target_amount: targetAmount,
            target_date: targetDate || null,
        });
        setShowForm(false);
        setName('');
        setTargetAmount('');
        setTargetDate('');
        fetchGoals();
    };

    if (loading) {
        return <div className="flex items-center justify-center h-64" style={{ color: 'var(--color-text-muted)' }}>Loading...</div>;
    }

    return (
        <div className="space-y-6 fade-in">
            <div className="flex items-center justify-between">
                <h1 className="text-2xl font-bold">Goals</h1>
                <button className="btn btn-primary" onClick={() => setShowForm(!showForm)}>
                    {showForm ? 'Cancel' : '+ New Goal'}
                </button>
            </div>

            {showForm && (
                <div className="card">
                    <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                        <div>
                            <label className="label">Goal Name</label>
                            <input className="input" value={name} onChange={e => setName(e.target.value)} placeholder="Emergency Fund" required />
                        </div>
                        <div>
                            <label className="label">Target Amount</label>
                            <input className="input" type="number" step="0.01" min="0.01" value={targetAmount} onChange={e => setTargetAmount(e.target.value)} required />
                        </div>
                        <div>
                            <label className="label">Target Date (optional)</label>
                            <input className="input" type="date" value={targetDate} onChange={e => setTargetDate(e.target.value)} />
                        </div>
                        <div>
                            <button type="submit" className="btn btn-primary">Create Goal</button>
                        </div>
                    </form>
                </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {goals.map((g) => {
                    const current = parseFloat(g.current_amount);
                    const target = parseFloat(g.target_amount);
                    const pct = target > 0 ? Math.min((current / target) * 100, 100) : 0;
                    const isComplete = current >= target;

                    return (
                        <div key={g.id} className="card">
                            <div className="flex items-center justify-between mb-2">
                                <p className="font-semibold text-white text-lg">{g.name}</p>
                                {isComplete && <span className="badge badge-success">✓ Complete</span>}
                            </div>
                            <div className="flex items-baseline gap-1 mb-3">
                                <span className="text-xl font-bold" style={{ color: isComplete ? 'var(--color-success)' : 'var(--color-text)' }}>
                                    ${current.toLocaleString('en-US', { minimumFractionDigits: 2 })}
                                </span>
                                <span className="text-sm" style={{ color: 'var(--color-text-muted)' }}>
                                    / ${target.toLocaleString('en-US', { minimumFractionDigits: 2 })}
                                </span>
                            </div>
                            <div className="w-full h-2 rounded-full" style={{ background: 'var(--color-surface-alt)' }}>
                                <div
                                    className="h-2 rounded-full transition-all duration-500"
                                    style={{
                                        width: `${pct}%`,
                                        background: isComplete ? 'var(--color-success)' : 'var(--color-primary)',
                                    }}
                                />
                            </div>
                            <div className="flex items-center justify-between mt-2">
                                <p className="text-xs" style={{ color: 'var(--color-text-muted)' }}>
                                    {pct.toFixed(0)}% complete
                                </p>
                                {g.target_date && (
                                    <p className="text-xs" style={{ color: 'var(--color-text-muted)' }}>
                                        Target: {new Date(g.target_date).toLocaleDateString()}
                                    </p>
                                )}
                            </div>
                        </div>
                    );
                })}

                {goals.length === 0 && (
                    <div className="card col-span-full text-center py-8">
                        <p style={{ color: 'var(--color-text-muted)' }}>No goals yet. Set a savings target to get started!</p>
                    </div>
                )}
            </div>
        </div>
    );
}
