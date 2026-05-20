# FPE Budget — Personal Finance & Expense Tracker

A production-oriented personal budget and expense tracking web application built with **FastAPI**, **React**, **PostgreSQL**, and **Docker**.

## ✨ Features

### Backend (FastAPI + SQLAlchemy)
- **JWT Authentication** with Argon2 password hashing, refresh token rotation, brute-force protection, and account lockout
- **Accounts** with computed balances (no stored balance), opening balance as system transaction, soft delete
- **Transactions** with split validation (`sum(splits) == amount`), optimistic locking (version conflicts), reconciliation guard
- **Categories** with hierarchical support (parent/child)
- **Budgets** with computed spending progress (spent/remaining from transactions)
- **Goals** with savings tracking
- **Audit Logging** on every mutation (JSONB changes)
- **Alembic** for database migrations (async)

### Frontend (React + TypeScript + Vite)
- **Premium dark theme** with modern design system
- **Dashboard** with net worth banner, account cards, recent transactions
- **Transaction management** with search, filters, cleared/pending/reconciled badges
- **Budget tracking** with animated progress bars and over-budget alerts
- **Goals** with progress visualization
- **Auto-refreshing JWT** with request queuing during token refresh

### DevOps
- **Docker Compose** for local development (Postgres + FastAPI + Adminer)
- **GitHub Actions CI** (lint, test, build, type check)
- **Backup/Restore scripts** with SHA-256 checksum verification and rotation

## 🚀 Quick Start

```bash
# Clone the repository
git clone <repo-url> && cd fpe-budget

# Copy environment config
cp backend/.env.example backend/.env

# Start everything with Docker Compose
make dev
```

This starts:
- **Backend API** at `http://localhost:8000` (docs at `/docs`)
- **PostgreSQL 15** at port 5432
- **Adminer** at `http://localhost:8080`

### Frontend Development (separate terminal)
```bash
cd frontend
npm install
npm run dev  # → http://localhost:5173
```

## 🧪 Testing

```bash
# Backend tests
make test

# Frontend tests
cd frontend && npm run test
```

## 📦 Project Structure

```
fpe-budget/
├── backend/
│   ├── app/
│   │   ├── api/           # FastAPI routers (auth, accounts, transactions, etc.)
│   │   ├── core/          # Config, security utilities
│   │   ├── db/            # Database session, base model
│   │   ├── models/        # SQLAlchemy models
│   │   ├── schemas/       # Pydantic request/response schemas
│   │   ├── services/      # Business logic (planned)
│   │   ├── jobs/          # Background jobs (planned)
│   │   └── tests/         # pytest tests
│   ├── alembic/           # Database migrations
│   ├── Dockerfile
│   └── pyproject.toml
├── frontend/
│   ├── src/
│   │   ├── components/    # Sidebar, shared UI
│   │   ├── hooks/         # useAuth context
│   │   ├── pages/         # Login, Dashboard, Accounts, Transactions, Budgets, Goals
│   │   ├── services/      # API client with JWT interceptor
│   │   └── types/         # TypeScript types
│   └── vite.config.ts
├── .github/workflows/ci.yml
├── docker-compose.yml
├── Makefile
└── scripts/               # Backup & restore
```

## 🔐 Security

| Feature | Implementation |
|---------|---------------|
| Password Hashing | Argon2id (time=3, memory=64MB, parallelism=4) |
| JWT Tokens | 15min access + 7d refresh with DB-backed rotation |
| Brute Force | 5 failed attempts → 30min lockout |
| CORS | Explicit origin allowlist |
| Money | `NUMERIC(12,2)` — no floats anywhere |
| Audit Trail | Append-only log with JSONB diffs |
| Soft Deletes | Data preserved, excluded from queries |

## 🛠️ Make Commands

| Command | Description |
|---------|-------------|
| `make dev` | Start Docker Compose (Postgres + API) |
| `make migrate` | Run Alembic migrations |
| `make migration msg="description"` | Generate new migration |
| `make test` | Run backend pytest |
| `make lint` | Black + isort + flake8 |
| `make backup` | Dump DB with checksum |
| `make restore file=path` | Restore from SQL dump |

## 📝 License

MIT
