.PHONY: dev migrate test lint backup

# Start local dev environment
dev:
	docker compose up --build

# Run database migrations
migrate:
	cd backend && poetry run alembic upgrade head

# Generate a new migration
migration:
	cd backend && poetry run alembic revision --autogenerate -m "$(msg)"

# Run backend tests
test:
	cd backend && poetry run pytest app/tests/ -v --tb=short

# Lint backend
lint:
	cd backend && poetry run black app/ && poetry run isort app/ && poetry run flake8 app/ --max-line-length=120

# Backup database (requires running Postgres container)
backup:
	docker exec $$(docker compose ps -q db) pg_dump -U postgres budget_db > backups/backup_$$(date +%Y%m%d_%H%M%S).sql

# Restore from backup
restore:
	docker exec -i $$(docker compose ps -q db) psql -U postgres budget_db < $(file)
