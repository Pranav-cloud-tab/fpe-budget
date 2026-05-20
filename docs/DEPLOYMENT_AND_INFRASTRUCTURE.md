# Deployment and Infrastructure

## Docker Setup

The application uses Docker Compose for both development and production.

### Development (`docker-compose.yml`)

```bash
docker compose up --build
# or
make dev
```

**Services:**
| Service  | Image                | Port  | Purpose                        |
|----------|----------------------|-------|--------------------------------|
| db       | postgres:15-alpine   | 5432  | PostgreSQL database            |
| backend  | Built from Dockerfile| 8000  | FastAPI application            |
| adminer  | adminer              | 8080  | Database admin UI              |

**Dev features:**
- `--reload` flag on uvicorn for hot-reloading
- Source code mounted as a volume (`./backend:/app`)
- PostgreSQL port exposed to host (5432)
- Adminer available for DB inspection
- Default credentials: `postgres / postgres_password / budget_db`

### Production (`docker-compose.prod.yml`)

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d
```

**Differences from dev:**
| Aspect              | Dev                          | Production                       |
|---------------------|------------------------------|----------------------------------|
| Uvicorn             | `--reload`                   | `--workers 4`                    |
| DB port             | Exposed (5432:5432)          | NOT exposed (internal only)      |
| Adminer             | Included                     | NOT included                     |
| Source volumes       | Mounted for hot reload       | Built into image (COPY)         |
| Credentials         | Hardcoded in YAML            | From `.env.prod` file           |
| DEBUG               | true (default)               | false (set in .env.prod)        |

### Dockerfile

```dockerfile
FROM python:3.11-slim
WORKDIR /app
ENV PYTHONPATH=/app
```

- Base: Python 3.11 slim
- System deps: `build-essential`, `libpq-dev` (for asyncpg/psycopg2)
- Package manager: Poetry (installed via pip)
- Dependencies installed without virtualenv (`poetry config virtualenvs.create false`)
- Layer caching: `pyproject.toml` + `poetry.lock` copied before source code
- Entrypoint: `uvicorn app.main:app --host 0.0.0.0 --port 8000`

## Environment Variables

All configuration is via environment variables, loaded by Pydantic Settings.

### Required in Production

| Variable           | Description                               | Dev Default                                    |
|--------------------|-------------------------------------------|------------------------------------------------|
| `SECRET_KEY`       | JWT signing key                           | `dev_secret_key_change_in_prod` (**MUST override**) |
| `DATABASE_URL`     | PostgreSQL connection string              | `postgresql+asyncpg://postgres:postgres_password@db:5432/budget_db` |
| `DEBUG`            | Set to `false` in production              | `true`                                         |
| `CORS_ORIGINS`     | Comma-separated allowed origins           | `http://localhost:5173,http://localhost:3000`   |

### Optional (with safe defaults)

| Variable                    | Default      | Description                             |
|-----------------------------|--------------|-----------------------------------------|
| `ALGORITHM`                 | `HS256`      | JWT algorithm                           |
| `ACCESS_TOKEN_EXPIRE_MINUTES`| `15`        | Access token lifetime                   |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7`          | Refresh token lifetime                  |
| `ARGON2_TIME_COST`          | `3`          | Argon2 time iterations                  |
| `ARGON2_MEMORY_COST`        | `65536`      | Argon2 memory in KB (64 MB)             |
| `ARGON2_PARALLELISM`        | `4`          | Argon2 parallel threads                 |
| `AUTH_RATE_LIMIT`           | `5/minute`   | Placeholder (NOT wired)                 |
| `MAX_FAILED_LOGIN_ATTEMPTS` | `5`          | Lockout threshold                       |
| `ACCOUNT_LOCK_MINUTES`      | `30`         | Lockout duration                        |

### Production Safety Check

On startup, `config.py → validate_production_settings()` is called:
- If `DEBUG=False` and `SECRET_KEY` is still the dev default → the application **refuses to start** with a `RuntimeError`.
- This prevents accidentally running production with an insecure secret.

**Defined in:** `config.py → validate_production_settings()`  
**Called from:** `main.py → on_startup()`

## Database Migrations (Alembic)

Alembic is configured for async PostgreSQL.

### Run migrations
```bash
cd backend && poetry run alembic upgrade head
# or
make migrate
```

### Generate a new migration
```bash
make migration msg="description of change"
# Runs: cd backend && poetry run alembic revision --autogenerate -m "..."
```

### Configuration
- `alembic.ini`: base configuration
- `alembic/env.py`: async migration runner, imports all models for autogenerate
- All 12 models are imported in `env.py` to ensure Alembic detects them

### Important notes
- The `sqlalchemy.url` in `alembic.ini` is overridden at runtime by `env.py` (reads from `settings.DATABASE_URL`).
- Migrations run with `asyncio.run(run_migrations_online())` — fully async.
- Uses `NullPool` to avoid connection pool complications during migrations.

## Database Backup

```bash
make backup
# Creates: backups/backup_YYYYMMDD_HHMMSS.sql
```

```bash
make restore file=backups/backup_20240115_120000.sql
```

**WARNING:** The `backups/` directory is expected to exist. The `make backup` command will fail if it doesn't.

## Testing

```bash
cd backend && poetry run pytest app/tests/ -v --tb=short
# or
make test
```

- Tests use SQLite (via `aiosqlite`) for fast in-memory testing.
- The DB is created/dropped before and after each test (`conftest.py → setup_db`).
- `get_db` dependency is overridden with the test session factory.
- Test client: `httpx.AsyncClient` with `ASGITransport`.

**NOTE:** Tests use SQLite, NOT PostgreSQL. This means PostgreSQL-specific features (JSONB, `FOR UPDATE`, certain constraint behaviors) are not tested.

## Linting

```bash
make lint
# Runs: black app/ && isort app/ && flake8 app/ --max-line-length=120
```

## Production Safety Checklist

1. ✅ Set `SECRET_KEY` to a strong random value
2. ✅ Set `DEBUG=false`
3. ✅ Override `DATABASE_URL` with production PostgreSQL credentials
4. ✅ Set `CORS_ORIGINS` to the actual frontend domain(s)
5. ✅ Run `alembic upgrade head` before starting the app
6. ⚠️ Set up HTTPS via reverse proxy (nginx) — NOT handled by the app
7. ⚠️ Set up database backups — manual (`make backup`)
8. ⚠️ Monitor logs — no structured logging configured
9. ⚠️ Set up database connection limits appropriate for worker count
10. ❌ No IP-based rate limiting middleware — `AUTH_RATE_LIMIT` is not wired
