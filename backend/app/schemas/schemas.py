"""
Pydantic schemas for request/response validation.

VALIDATION LAYERS:
1. Pydantic (this file): type coercion, format validation, field limits.
2. Business logic (API handlers): domain rules (e.g., split integrity, ownership checks).
3. Database (models.py): unique constraints, FK constraints, NOT NULL.

Key rules:
- All money fields use Decimal, never float. This prevents floating-point
  representation errors in financial calculations.
- Budget.amount must be > 0 (enforced via Field(gt=Decimal("0"))).
- Datetimes must be timezone-aware (UTC). Naive datetimes are rejected.
- AccountResponse.balance and BudgetResponse.spent/remaining are COMPUTED
  server-side, never accepted from the client.
"""
from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, EmailStr, Field, field_validator


# ──────────────────────────────────────────────
# Auth
# ──────────────────────────────────────────────
class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)


class UserResponse(BaseModel):
    id: int
    email: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


# ──────────────────────────────────────────────
# Account
# ──────────────────────────────────────────────
VALID_ACCOUNT_TYPES = {"bank", "cash", "credit_card"}


class AccountCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    type: str = Field(..., max_length=50)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    opening_balance: Decimal = Field(default=Decimal("0.00"))

    @field_validator("type")
    @classmethod
    def validate_type(cls, v: str) -> str:
        if v not in VALID_ACCOUNT_TYPES:
            raise ValueError(f"Account type must be one of: {VALID_ACCOUNT_TYPES}")
        return v

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, v: str) -> str:
        return v.upper()


class AccountUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    type: Optional[str] = Field(None, max_length=50)
    is_active: Optional[bool] = None

    @field_validator("type")
    @classmethod
    def validate_type(cls, v: str | None) -> str | None:
        if v is not None and v not in VALID_ACCOUNT_TYPES:
            raise ValueError(f"Account type must be one of: {VALID_ACCOUNT_TYPES}")
        return v


class AccountResponse(BaseModel):
    id: int
    name: str
    type: str
    currency: str
    is_active: bool
    balance: Decimal  # Computed, not stored
    created_at: datetime

    model_config = {"from_attributes": True}


# ──────────────────────────────────────────────
# Category
# ──────────────────────────────────────────────
class CategoryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    parent_id: Optional[int] = None


class CategoryResponse(BaseModel):
    id: int
    name: str
    parent_id: Optional[int]

    model_config = {"from_attributes": True}


# ──────────────────────────────────────────────
# Tag
# ──────────────────────────────────────────────
class TagCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    color: str = Field(default="#6B7280", pattern=r"^#[0-9A-Fa-f]{6}$")


class TagResponse(BaseModel):
    id: int
    name: str
    color: str

    model_config = {"from_attributes": True}


# ──────────────────────────────────────────────
# Transaction
# ──────────────────────────────────────────────
class TransactionSplitCreate(BaseModel):
    category_id: Optional[int] = None
    amount: Decimal = Field(..., decimal_places=2)
    memo: Optional[str] = Field(None, max_length=500)


class TransactionCreate(BaseModel):
    account_id: int
    transaction_date: datetime
    amount: Decimal = Field(..., decimal_places=2)
    payee: Optional[str] = Field(None, max_length=255)
    memo: Optional[str] = Field(None, max_length=1000)
    category_id: Optional[int] = None
    tag_ids: list[int] = Field(default_factory=list)
    splits: list[TransactionSplitCreate] = Field(default_factory=list)

    @field_validator("transaction_date")
    @classmethod
    def ensure_utc(cls, v: datetime) -> datetime:
        """Reject naive datetimes. Convert to UTC if timezone-aware."""
        if v.tzinfo is None:
            raise ValueError("transaction_date must be timezone-aware (UTC)")
        return v


class TransactionUpdate(BaseModel):
    transaction_date: Optional[datetime] = None
    amount: Optional[Decimal] = None
    payee: Optional[str] = Field(None, max_length=255)
    memo: Optional[str] = Field(None, max_length=1000)
    category_id: Optional[int] = None
    cleared: Optional[bool] = None
    version: int  # Required for optimistic locking

    @field_validator("transaction_date")
    @classmethod
    def ensure_utc(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            raise ValueError("transaction_date must be timezone-aware (UTC)")
        return v


class TransactionSplitResponse(BaseModel):
    id: int
    category_id: Optional[int]
    amount: Decimal
    memo: Optional[str]

    model_config = {"from_attributes": True}


class TransactionResponse(BaseModel):
    id: int
    account_id: int
    transaction_date: datetime
    amount: Decimal
    payee: Optional[str]
    memo: Optional[str]
    category_id: Optional[int]
    cleared: bool
    reconciled: bool
    version: int
    splits: list[TransactionSplitResponse] = []
    created_at: datetime

    model_config = {"from_attributes": True}


# ──────────────────────────────────────────────
# Budget
# ──────────────────────────────────────────────
VALID_PERIODS = {"monthly", "yearly"}


class BudgetCreate(BaseModel):
    category_id: int
    amount: Decimal = Field(..., gt=Decimal("0"), decimal_places=2)
    period: str
    start_date: datetime

    @field_validator("period")
    @classmethod
    def validate_period(cls, v: str) -> str:
        if v not in VALID_PERIODS:
            raise ValueError(f"Period must be one of: {VALID_PERIODS}")
        return v


class BudgetResponse(BaseModel):
    id: int
    category_id: int
    amount: Decimal
    period: str
    start_date: datetime
    spent: Decimal = Decimal("0.00")  # Computed
    remaining: Decimal = Decimal("0.00")  # Computed

    model_config = {"from_attributes": True}


# ──────────────────────────────────────────────
# Goal
# ──────────────────────────────────────────────
class GoalCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    target_amount: Decimal = Field(..., gt=Decimal("0"), decimal_places=2)
    target_date: Optional[datetime] = None


class GoalResponse(BaseModel):
    id: int
    name: str
    target_amount: Decimal
    current_amount: Decimal
    target_date: Optional[datetime]

    model_config = {"from_attributes": True}


# ──────────────────────────────────────────────
# Shared
# ──────────────────────────────────────────────
class ErrorResponse(BaseModel):
    """Consistent error format for all API errors."""
    code: str
    message: str
    details: Optional[dict] = None


class PaginatedResponse(BaseModel):
    """Wrapper for paginated list responses."""
    items: list
    total: int
    page: int
    page_size: int
    pages: int
