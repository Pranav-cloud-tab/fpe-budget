"""
Tests for accounts: CRUD, computed balance, opening balance transaction.
"""
from decimal import Decimal

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_create_account_with_opening_balance(client: AsyncClient, auth_headers):
    """Creating an account with opening_balance creates a system transaction."""
    response = await client.post(
        "/api/v1/accounts/",
        json={
            "name": "My Checking",
            "type": "bank",
            "currency": "USD",
            "opening_balance": "1000.50",
        },
        headers=auth_headers,
    )
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "My Checking"
    assert Decimal(data["balance"]) == Decimal("1000.50")


@pytest.mark.asyncio
async def test_create_account_zero_balance(client: AsyncClient, auth_headers):
    """Account with no opening balance should have balance = 0."""
    response = await client.post(
        "/api/v1/accounts/",
        json={"name": "Petty Cash", "type": "cash"},
        headers=auth_headers,
    )
    assert response.status_code == 201
    assert Decimal(response.json()["balance"]) == Decimal("0.00")


@pytest.mark.asyncio
async def test_list_accounts(client: AsyncClient, auth_headers):
    # Create two accounts
    await client.post(
        "/api/v1/accounts/",
        json={"name": "Account A", "type": "bank"},
        headers=auth_headers,
    )
    await client.post(
        "/api/v1/accounts/",
        json={"name": "Account B", "type": "cash"},
        headers=auth_headers,
    )

    response = await client.get("/api/v1/accounts/", headers=auth_headers)
    assert response.status_code == 200
    assert len(response.json()) >= 2


@pytest.mark.asyncio
async def test_soft_delete_account(client: AsyncClient, auth_headers):
    """Deleted accounts should not appear in list."""
    create_resp = await client.post(
        "/api/v1/accounts/",
        json={"name": "To Delete", "type": "bank"},
        headers=auth_headers,
    )
    acct_id = create_resp.json()["id"]

    del_resp = await client.delete(f"/api/v1/accounts/{acct_id}", headers=auth_headers)
    assert del_resp.status_code == 204

    get_resp = await client.get(f"/api/v1/accounts/{acct_id}", headers=auth_headers)
    assert get_resp.status_code == 404


@pytest.mark.asyncio
async def test_invalid_account_type_rejected(client: AsyncClient, auth_headers):
    response = await client.post(
        "/api/v1/accounts/",
        json={"name": "Bad", "type": "invalid_type"},
        headers=auth_headers,
    )
    assert response.status_code == 422
