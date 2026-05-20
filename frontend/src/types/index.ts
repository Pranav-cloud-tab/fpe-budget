/**
 * TypeScript types for the FPE Budget App.
 * Mirrors the backend Pydantic schemas.
 */

export interface User {
    id: number;
    email: string;
    is_active: boolean;
    created_at: string;
}

export interface TokenResponse {
    access_token: string;
    refresh_token: string;
    token_type: string;
}

export interface Account {
    id: number;
    name: string;
    type: 'bank' | 'cash' | 'credit_card';
    currency: string;
    is_active: boolean;
    balance: string; // Decimal as string to avoid float precision
    created_at: string;
}

export interface TransactionSplit {
    id: number;
    category_id: number | null;
    amount: string;
    memo: string | null;
}

export interface Transaction {
    id: number;
    account_id: number;
    transaction_date: string;
    amount: string;
    payee: string | null;
    memo: string | null;
    category_id: number | null;
    cleared: boolean;
    reconciled: boolean;
    version: number;
    splits: TransactionSplit[];
    created_at: string;
}

export interface Category {
    id: number;
    name: string;
    parent_id: number | null;
}

export interface Budget {
    id: number;
    category_id: number;
    amount: string;
    period: 'monthly' | 'yearly';
    start_date: string;
    spent: string;
    remaining: string;
}

export interface Goal {
    id: number;
    name: string;
    target_amount: string;
    current_amount: string;
    target_date: string | null;
}

export interface ApiError {
    code: string;
    message: string;
    details?: Record<string, unknown>;
}
