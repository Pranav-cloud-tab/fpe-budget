"""
SQLAlchemy models for the FPE Budget App.

Design decisions:
- No stored balance on Account — balance is always computed from transactions.
- All money fields use NUMERIC(12,2). No floats.
- Soft deletes (is_deleted, deleted_at) on all user-facing tables.
- Optimistic locking (version) on Transaction.
- JSONB for AuditLog.changes for structured querying.
- Composite indexes for common query patterns.
- user_id denormalized onto Transaction for direct authorization.
"""
import hashlib
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    Boolean, Column, DateTime, ForeignKey, Index, Integer,
    Numeric, String, Table, Text, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.db.session import Base


# ──────────────────────────────────────────────
# Many-to-Many: Transaction ↔ Tag
# Association table only — no extra columns.
# Composite PK (transaction_id, tag_id) prevents duplicate tag assignments.
# No cascade delete here; SQLAlchemy's relationship cascade handles cleanup.
# ──────────────────────────────────────────────
transaction_tags = Table(
    "transaction_tags",
    Base.metadata,
    Column("transaction_id", Integer, ForeignKey("transactions.id"), primary_key=True),
    Column("tag_id", Integer, ForeignKey("tags.id"), primary_key=True),
)


# ──────────────────────────────────────────────
# User & Auth
# ──────────────────────────────────────────────
class User(Base):
    """
    Central identity table. Every user-facing entity references this via user_id FK.

    Security:
    - password_hash stores Argon2 hash — never plaintext.
    - failed_login_attempts + locked_until implement brute-force protection:
      after MAX_FAILED_LOGIN_ATTEMPTS, the account is locked for ACCOUNT_LOCK_MINUTES.
      This is checked in auth.py → _authenticate_user() AND deps.py → get_current_user().
    - is_active=False blocks login and all authenticated endpoints.

    If this table is compromised, all user data is exposed. No row-level encryption exists.
    """
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)

    # Brute-force protection: counter resets on successful login or lock expiry.
    # Without these, an attacker could attempt unlimited password guesses.
    failed_login_attempts = Column(Integer, default=0, nullable=False)
    locked_until = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relationships — lazy="selectin" eagerly loads child collections in a single query.
    # This avoids N+1 but may over-fetch for users with many records.
    accounts = relationship("Account", back_populates="user", lazy="selectin")
    categories = relationship("Category", back_populates="user", lazy="selectin")
    tags = relationship("Tag", back_populates="user", lazy="selectin")
    refresh_tokens = relationship("RefreshToken", back_populates="user")
    budgets = relationship("Budget", back_populates="user")
    goals = relationship("Goal", back_populates="user")


class RefreshToken(Base):
    """
    Stores hashed refresh tokens for JWT rotation.

    Security design:
    - token_hash: SHA-256 of the raw token. Raw token is NEVER stored in DB.
      If the DB is compromised, stolen hashes cannot be used to forge sessions.
    - revoked: set to True on logout, refresh rotation, or reuse detection.
      Reuse detection (auth.py → refresh): if a revoked token is presented,
      ALL tokens for that user are revoked — this signals possible token theft.
    - user_agent: stored for audit/forensics, not used for validation.
    - CASCADE on user_id: deleting a user deletes all their refresh tokens.

    If this table is dropped, all users are logged out (cannot refresh).
    """
    __tablename__ = "refresh_tokens"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(255), unique=True, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked = Column(Boolean, default=False, nullable=False)
    user_agent = Column(String(512), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user = relationship("User", back_populates="refresh_tokens")


# ──────────────────────────────────────────────
# Core Finance Models
# ──────────────────────────────────────────────
class Account(Base):
    """
    Financial account (bank, cash, credit card).

    CRITICAL DESIGN: No stored balance column.
    Balance is always computed as SUM(transactions.amount) WHERE is_deleted=False.
    See accounts.py → _compute_balance(). This prevents stale/inconsistent balances
    but means every balance read requires an aggregate query.

    Constraints:
    - uq_account_user_name: prevents duplicate account names per user.
    - CASCADE on user_id: deleting a user deletes all accounts.
    - Soft delete (is_deleted/deleted_at): preserves transaction history.
      If hard-deleted, all FK references from Transaction would break.
    """
    __tablename__ = "accounts"
    __table_args__ = (
        Index("idx_accounts_user_created", "user_id", "created_at"),
        UniqueConstraint("user_id", "name", name="uq_account_user_name"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(255), nullable=False)
    type = Column(String(50), nullable=False)  # bank, cash, credit_card
    currency = Column(String(3), default="USD", nullable=False)  # ISO 4217
    is_active = Column(Boolean, default=True, nullable=False)

    # Soft delete: is_deleted=True hides from queries but preserves data.
    # deleted_at records when the soft delete occurred for audit purposes.
    is_deleted = Column(Boolean, default=False, nullable=False)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="accounts")
    transactions = relationship("Transaction", back_populates="account", lazy="selectin")


class Category(Base):
    """
    Hierarchical category for classifying transactions.

    Supports parent/child nesting via self-referential FK (parent_id → categories.id).
    Circular reference prevention is enforced in categories.py → update_category(),
    but only checks direct self-reference (parent_id == own id), NOT deep cycles.

    Constraint:
    - uq_category_user_name_parent: allows same name under different parents,
      but prevents duplicate names under the same parent for the same user.
    """
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("user_id", "name", "parent_id", name="uq_category_user_name_parent"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(255), nullable=False)
    parent_id = Column(Integer, ForeignKey("categories.id"), nullable=True)

    is_deleted = Column(Boolean, default=False, nullable=False)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user = relationship("User", back_populates="categories")
    # BUG-B FIX: Correct self-referential relationship
    parent = relationship("Category", remote_side=[id], backref="children")


class Tag(Base):
    __tablename__ = "tags"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_tag_user_name"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(100), nullable=False)
    color = Column(String(7), default="#6B7280", nullable=False)  # Hex color

    is_deleted = Column(Boolean, default=False, nullable=False)
    deleted_at = Column(DateTime(timezone=True), nullable=True)  # MISSING-2 FIX
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user = relationship("User", back_populates="tags")
    transactions = relationship("Transaction", secondary=transaction_tags, back_populates="tags")


class Transaction(Base):
    """
    Core financial record. This is the most critical table in the system.

    MONEY HANDLING:
    - amount uses NUMERIC(12,2) — never float. Supports values up to 9,999,999,999.99.
      Positive = income/inflow, negative = expense/outflow.
      This convention is used by budgets.py → _compute_spending() to filter expenses.

    COMPUTED BALANCE:
    - Account balance = SUM(transaction.amount WHERE is_deleted=False AND account_id=X).
      If a transaction is soft-deleted, it is excluded from balance. See accounts.py.

    OPTIMISTIC LOCKING:
    - version: incremented on every update. Client must send current version;
      if it doesn't match, 409 VERSION_CONFLICT is returned.
      This prevents lost updates from concurrent edits.
      See transactions.py → update_transaction().

    SYSTEM TRANSACTIONS:
    - is_system=True: generated by the system (e.g., opening balance on account creation).
      These CANNOT be edited or deleted by the user. Removing this guard would allow
      users to destroy their opening balance, corrupting account history.

    RECONCILIATION:
    - reconciled=True: transaction has been reconciled with bank statement.
      Reconciled transactions CANNOT be edited or deleted.
      Without this guard, reconciliation integrity would be destroyed.

    DUPLICATE DETECTION:
    - duplicate_hash: SHA-256 of (date|amount|payee). Used during import to detect
      duplicate transactions. NOT a unique constraint — duplicates are flagged, not blocked.

    DENORMALIZATION:
    - user_id is denormalized (also on Account). This avoids a JOIN on Account for
      every authorization check in list/update/delete queries.

    CASCADE SEMANTICS:
    - user_id ON DELETE CASCADE: deleting user deletes all transactions.
    - account_id ON DELETE RESTRICT: cannot delete an account that has transactions.
      (But soft delete on Account is used instead — see accounts.py → delete_account.)
    - category_id ON DELETE SET NULL: deleting a category nullifies the reference.
    """
    __tablename__ = "transactions"
    __table_args__ = (
        Index("idx_transactions_account_date", "account_id", "transaction_date"),
        Index("idx_transactions_user_date", "user_id", "transaction_date"),
        Index("idx_transactions_duplicate_hash", "duplicate_hash"),
    )

    id = Column(Integer, primary_key=True, index=True)
    # Denormalized: avoids JOIN on Account for authorization in every query.
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    # RESTRICT: prevents hard-deleting an account that still has transactions.
    account_id = Column(Integer, ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False)
    transaction_date = Column(DateTime(timezone=True), nullable=False)
    # NUMERIC(12,2): never float. All money math uses Decimal in Python.
    amount = Column(Numeric(12, 2), nullable=False)
    payee = Column(String(255), nullable=True)
    memo = Column(String(1000), nullable=True)
    # SET NULL: deleting a category does not destroy the transaction.
    category_id = Column(Integer, ForeignKey("categories.id", ondelete="SET NULL"), nullable=True)

    cleared = Column(Boolean, default=False, nullable=False)
    reconciled = Column(Boolean, default=False, nullable=False)
    # Optimistic locking: incremented on update, checked before write.
    version = Column(Integer, default=1, nullable=False)
    # System-generated transactions (e.g. opening balance) are immutable.
    is_system = Column(Boolean, default=False, nullable=False)

    # Duplicate detection hash: sha256(date + amount + payee)
    duplicate_hash = Column(String(64), nullable=True)

    # Soft delete: is_deleted transactions are excluded from balance and listings.
    is_deleted = Column(Boolean, default=False, nullable=False)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relationships
    account = relationship("Account", back_populates="transactions")
    # delete-orphan: removing a split from the list deletes the DB row.
    splits = relationship("TransactionSplit", back_populates="transaction", cascade="all, delete-orphan")
    tags = relationship("Tag", secondary=transaction_tags, back_populates="transactions")

    def compute_duplicate_hash(self) -> str:
        """Generate a deterministic hash for duplicate detection during imports."""
        raw = f"{self.transaction_date.isoformat()}|{self.amount}|{(self.payee or '').strip().lower()}"
        return hashlib.sha256(raw.encode()).hexdigest()


class TransactionSplit(Base):
    """
    Line items within a split transaction.

    INVARIANT: SUM(splits.amount) MUST equal parent Transaction.amount.
    Enforced in transactions.py → _validate_splits() at create/update time.
    NOT enforced at the database level — there is no CHECK constraint.
    If this validation is bypassed (e.g., direct DB insert), data integrity breaks.

    CASCADE on transaction_id: deleting a transaction deletes all its splits.
    """
    __tablename__ = "transaction_splits"

    id = Column(Integer, primary_key=True, index=True)
    transaction_id = Column(Integer, ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False)
    category_id = Column(Integer, ForeignKey("categories.id", ondelete="SET NULL"), nullable=True)
    amount = Column(Numeric(12, 2), nullable=False)
    memo = Column(String(500), nullable=True)

    transaction = relationship("Transaction", back_populates="splits")


# ──────────────────────────────────────────────
# Budgets & Goals
# ──────────────────────────────────────────────
class Budget(Base):
    """
    Spending limit for a category within a time period.

    COMPUTED VALUES (not stored):
    - spent: SUM(ABS(amount)) of negative transactions in the category within the date range.
    - remaining: budget.amount - spent.
    Both computed in budgets.py → _compute_spending().

    Constraint:
    - uq_budget_user_cat_period: prevents duplicate budgets for the same category+period+start_date.
    - amount > 0 enforced in schema (BudgetCreate), NOT at the database level.
    - category_id ON DELETE CASCADE: if the category is deleted, the budget is deleted.
    """
    __tablename__ = "budgets"
    __table_args__ = (
        UniqueConstraint("user_id", "category_id", "period", "start_date", name="uq_budget_user_cat_period"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    category_id = Column(Integer, ForeignKey("categories.id", ondelete="CASCADE"), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)  # Must be > 0, enforced in schema
    period = Column(String(20), nullable=False)  # monthly, yearly
    start_date = Column(DateTime(timezone=True), nullable=False)
    end_date = Column(DateTime(timezone=True), nullable=True)

    is_deleted = Column(Boolean, default=False, nullable=False)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="budgets")
    category = relationship("Category")


class Goal(Base):
    """
    Savings goal / bucket.

    Unlike budget spending, current_amount is MANUALLY updated by the user
    (via goals.py → update_goal), NOT automatically computed from transactions.
    There is no link between Goal and Transaction — progress is user-reported.
    """
    __tablename__ = "goals"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(255), nullable=False)
    target_amount = Column(Numeric(12, 2), nullable=False)
    current_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    target_date = Column(DateTime(timezone=True), nullable=True)

    is_deleted = Column(Boolean, default=False, nullable=False)
    deleted_at = Column(DateTime(timezone=True), nullable=True)  # MISSING-3 FIX
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="goals")


# ──────────────────────────────────────────────
# Recurring Rules
# ──────────────────────────────────────────────
class RecurringRule(Base):
    """
    Template for automatically creating transactions on a schedule.

    STATUS: Model exists but NO API endpoints or job scheduler reference it.
    The jobs/ directory is empty. This is a schema-only placeholder.
    last_job_key provides idempotency if a scheduler is added in the future.

    WARNING: No recurring transaction execution logic exists in the codebase.
    """
    __tablename__ = "recurring_rules"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    account_id = Column(Integer, ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    payee = Column(String(255), nullable=True)
    category_id = Column(Integer, ForeignKey("categories.id", ondelete="SET NULL"), nullable=True)
    memo = Column(String(500), nullable=True)

    frequency = Column(String(20), nullable=False)  # daily, weekly, monthly, yearly
    next_run_date = Column(DateTime(timezone=True), nullable=False)
    is_paused = Column(Boolean, default=False, nullable=False)
    # Idempotency key: prevents double-execution of the same scheduled run.
    # Unique constraint means a job can only run once per key.
    last_job_key = Column(String(100), nullable=True, unique=True)

    is_deleted = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


# ──────────────────────────────────────────────
# Import & Audit
# ──────────────────────────────────────────────
class ImportJob(Base):
    """
    Tracks batch import operations (e.g., CSV/OFX file imports).

    STATUS: Model exists but NO API endpoints or import logic reference it.
    This is a schema-only placeholder for future import functionality.
    The duplicate_hash on Transaction is designed to work with this model.

    WARNING: No import processing logic exists in the codebase.
    """
    __tablename__ = "import_jobs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    status = Column(String(20), default="pending", nullable=False)  # pending, processing, completed, failed
    total_rows = Column(Integer, default=0, nullable=False)
    imported_rows = Column(Integer, default=0, nullable=False)
    duplicates_found = Column(Integer, default=0, nullable=False)
    error_message = Column(String(2000), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)


class AuditLog(Base):
    """
    Immutable audit trail for all data-changing operations.
    The application DB user should have INSERT-only on this table.
    changes column uses JSONB for structured querying of deltas.
    """
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("idx_audit_user_time", "user_id", "timestamp"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action = Column(String(50), nullable=False)  # CREATE, UPDATE, DELETE, LOGIN, LOGOUT
    entity_type = Column(String(100), nullable=False)  # e.g. "Transaction", "Account"
    entity_id = Column(Integer, nullable=True)
    changes = Column(JSONB, nullable=True)  # {"field": {"old": X, "new": Y}}
    timestamp = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Attachment(Base):
    """
    File attachment metadata (receipts, statements, etc.).

    STATUS: Model exists but NO API endpoints or file upload logic reference it.
    This is a schema-only placeholder for future attachment support.
    entity_type + entity_id form a polymorphic reference (not a FK — no DB enforcement).
    checksum (SHA-256) is intended for integrity verification but nothing computes it yet.

    WARNING: No attachment upload/download logic exists in the codebase.
    """
    __tablename__ = "attachments"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    entity_type = Column(String(100), nullable=False)  # Transaction, Account
    entity_id = Column(Integer, nullable=False)
    file_path = Column(String(500), nullable=False)
    file_name = Column(String(255), nullable=False)
    mime_type = Column(String(100), nullable=True)
    checksum = Column(String(64), nullable=True)  # SHA-256 of file contents
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
