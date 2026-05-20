# Authentication and Security

## Overview

Authentication uses JWT access tokens (short-lived, 15 min) + refresh tokens (opaque, 7 days) with rotation. Password hashing uses Argon2. Brute-force protection via per-account lockout.

## Authentication Flow

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API (auth.py)
    participant DB as PostgreSQL

    C->>A: POST /auth/login {email, password}
    A->>DB: SELECT User WHERE email = ?
    A->>A: Check lockout (locked_until)
    A->>A: Verify password (Argon2)
    A->>DB: Reset failed_login_attempts = 0
    A->>DB: INSERT RefreshToken (hash only)
    A->>DB: INSERT AuditLog (LOGIN)
    A-->>C: {access_token, refresh_token}
```

## JWT Access Token

- **Algorithm:** HS256 (symmetric, single-server)
- **Lifetime:** 15 minutes (configurable via `ACCESS_TOKEN_EXPIRE_MINUTES`)
- **Payload:**
  ```json
  {"sub": "user_id", "exp": "expiry_timestamp", "type": "access"}
  ```
- **Validation:** `deps.py → get_current_user()` — extracts from `Authorization: Bearer <token>` header via OAuth2PasswordBearer
- **Key:** `SECRET_KEY` from environment. Defaults to `dev_secret_key_change_in_prod` — production startup check rejects this default when `DEBUG=False`.

**Created in:** `security.py → create_access_token()`  
**Decoded in:** `security.py → decode_access_token()`  
**Validated in:** `deps.py → get_current_user()`

## Refresh Token

- **Format:** `secrets.token_urlsafe(64)` — cryptographically random, opaque
- **Lifetime:** 7 days (configurable via `REFRESH_TOKEN_EXPIRE_DAYS`)
- **Storage:** SHA-256 hash stored in `refresh_tokens.token_hash`. Raw token is NEVER stored in DB.
- **Rotation:** Each refresh request revokes the old token and issues a new pair.

**Created in:** `security.py → create_refresh_token()`  
**Hashed in:** `security.py → hash_token()`  
**Rotated in:** `auth.py → refresh()`

## Token Reuse Detection (Theft Detection)

If a client presents a refresh token that has **already been revoked** (i.e., it was already used in a previous rotation), the system concludes that **token theft may have occurred**:

1. The old token was used by the legitimate client (rotated, old token revoked).
2. An attacker replays the old token.
3. The system detects the revoked token and **revokes ALL active tokens** for that user.
4. An `AuditLog` entry with action `TOKEN_REUSE_DETECTED` is created.
5. 401 with code `TOKEN_REUSE` is returned.

**Enforced in:** `auth.py → refresh()` (EDGE-B FIX)

## Brute-Force Protection

Per-account lockout after configurable failed attempts:

| Setting                     | Default | Source               |
|-----------------------------|---------|----------------------|
| `MAX_FAILED_LOGIN_ATTEMPTS` | 5       | `config.py`          |
| `ACCOUNT_LOCK_MINUTES`      | 30      | `config.py`          |

**Flow:**
1. On each failed login: `user.failed_login_attempts += 1`
2. If `failed_login_attempts >= MAX_FAILED_LOGIN_ATTEMPTS`: set `locked_until = now + ACCOUNT_LOCK_MINUTES`
3. On subsequent login attempt: if `locked_until > now`, return 423 LOCKED.
4. If lock has expired (`locked_until <= now`): reset counter to 0 (BUG-6 FIX).
5. On successful login: reset counter and `locked_until` to None.

**CRITICAL:** Locked users are also rejected in `deps.py → get_current_user()` (BUG-4 FIX). Even if a locked user has a valid access token (issued before lockout), they are rejected on every authenticated endpoint.

**Enforced in:** `auth.py → _authenticate_user()`, `deps.py → get_current_user()`

## Password Hashing

- **Algorithm:** Argon2 (via `passlib`)
- **Parameters:**
  - `time_cost`: 3 (default, configurable via `ARGON2_TIME_COST`)
  - `memory_cost`: 65536 KB = 64 MB (configurable via `ARGON2_MEMORY_COST`)
  - `parallelism`: 4 (configurable via `ARGON2_PARALLELISM`)

Argon2 is chosen over bcrypt for its memory-hard design, which provides resistance against GPU and ASIC attacks.

**Defined in:** `security.py → pwd_context`

## Rate Limiting

`AUTH_RATE_LIMIT: str = "5/minute"` is defined in `config.py` but **NO rate-limiting middleware is wired in `main.py`**. This is a configuration placeholder only. The actual brute-force protection is per-account (not per-IP).

## Security Assumptions

1. **Single server:** HS256 JWT signing works because there's only one server that both creates and validates tokens. If multiple servers are introduced, RS256 (asymmetric) should be used.
2. **No HTTPS enforcement:** The application does not enforce HTTPS. This must be handled by a reverse proxy (e.g., nginx) in production.
3. **No CSRF protection:** The application uses JWT Bearer tokens (not cookies), so CSRF is not applicable for API calls. However, if cookies are ever used, CSRF middleware must be added.
4. **CORS is whitelist-based:** Origins are restricted to `settings.cors_origins_list`. `allow_methods=["*"]` and `allow_headers=["*"]` are broad but acceptable since origins are locked down.
5. **No token blacklist for access tokens:** Access tokens are stateless. If a user is locked out, the access token remains valid for up to 15 minutes. The `get_current_user` dependency mitigates this by checking lockout on every request.

## Attack Surface

| Attack Vector              | Mitigation                                    | Residual Risk                        |
|----------------------------|-----------------------------------------------|--------------------------------------|
| Password brute force       | Per-account lockout after 5 attempts          | No per-IP rate limiting              |
| Token theft (refresh)      | Token rotation + reuse detection              | 15-min window for stolen access token|
| SQL injection              | SQLAlchemy ORM (parameterized queries)        | No raw SQL in codebase               |
| Information leakage        | Global exception handler hides stack traces   | Error codes could reveal structure   |
| Credential enumeration     | Generic "Invalid email or password" message   | Timing attack possible (Argon2 slow) |
| DB compromise              | Passwords: Argon2 hash; Tokens: SHA-256 hash  | No encryption at rest                |

## Threat Model

**Assets:** User credentials, financial transaction data, account balances.

**Threats:**
1. **Unauthorized access:** Mitigated by JWT + refresh rotation + brute-force lockout.
2. **Data exfiltration via API:** Mitigated by user_id isolation on every query.
3. **Token theft:** Mitigated by short-lived access tokens + refresh rotation + reuse detection.
4. **DB compromise:** Passwords are Argon2-hashed. Refresh tokens are SHA-256-hashed. No encryption at rest.
5. **Privilege escalation:** No admin role exists. No role-based access control. All users are equal.

## Audit Logging for Security Events

| Action                  | When logged                              | File:Function                    |
|-------------------------|------------------------------------------|----------------------------------|
| LOGIN                   | Successful authentication                | `auth.py → _issue_tokens()`     |
| FAILED_LOGIN            | Failed password verification             | `auth.py → _authenticate_user()`|
| LOGOUT                  | Single refresh token revocation          | `auth.py → logout()`            |
| REVOKE_ALL_SESSIONS     | All refresh tokens revoked               | `auth.py → revoke_all_sessions()`|
| TOKEN_REUSE_DETECTED    | Revoked refresh token presented          | `auth.py → refresh()`           |
| CREATE (User)           | New user registration                    | `auth.py → register()`          |
