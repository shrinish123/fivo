# Fivo — Backend Implementation Plan

## 1. Architecture Overview

### System Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        Client Layer                             │
│   Next.js Web App  │  Expo Mobile App  │  Future Integrations   │
└────────┬────────────────────┬────────────────────┬──────────────┘
         │                    │                    │
         ▼                    ▼                    ▼
┌─────────────────────────────────────────────────────────────────┐
│                     API Gateway (FastAPI)                        │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌───────────────────┐  │
│  │   REST   │ │WebSocket │ │   SSE    │ │  Auth Middleware   │  │
│  │Endpoints │ │ Server   │ │ Stream   │ │  (JWT + Refresh)   │  │
│  └──────────┘ └──────────┘ └──────────┘ └───────────────────┘  │
└────────┬────────────────────┬────────────────────┬──────────────┘
         │                    │                    │
         ▼                    ▼                    ▼
┌─────────────────────────────────────────────────────────────────┐
│                       Service Layer                              │
│  ┌────────────┐ ┌──────────────┐ ┌────────────┐ ┌───────────┐  │
│  │Transaction │ │  Analytics   │ │   Budget   │ │  Account   │  │
│  │  Service   │ │   Service    │ │  Service   │ │  Service   │  │
│  └────────────┘ └──────────────┘ └────────────┘ └───────────┘  │
│  ┌────────────┐ ┌──────────────┐ ┌────────────┐ ┌───────────┐  │
│  │    AI      │ │    Voice     │ │   Chat     │ │  Insight   │  │
│  │  Service   │ │   Service    │ │  Service   │ │  Service   │  │
│  └────────────┘ └──────────────┘ └────────────┘ └───────────┘  │
└────────┬────────────────────┬────────────────────┬──────────────┘
         │                    │                    │
         ▼                    ▼                    ▼
┌─────────────────────────────────────────────────────────────────┐
│                       Data Layer                                 │
│  ┌──────────────┐  ┌──────────┐  ┌──────────┐  ┌────────────┐  │
│  │  PostgreSQL  │  │  Redis   │  │  S3/Minio│  │  Celery +  │  │
│  │  (Primary)   │  │ (Cache)  │  │ (Files)  │  │  Redis Q   │  │
│  └──────────────┘  └──────────┘  └──────────┘  └────────────┘  │
└─────────────────────────────────────────────────────────────────┘
         │
         ▼
┌─────────────────────────────────────────────────────────────────┐
│                   External Services                              │
│  ┌──────────┐ ┌──────────────┐ ┌──────────────┐ ┌────────────┐  │
│  │ Claude   │ │  Grok (xAI)  │ │  Email/Push  │ │  pgvector  │  │
│  │   API    │ │   (STT)      │ │ Notifications│ │ (Embeddings│  │
│  └──────────┘ └──────────────┘ └──────────────┘ └────────────┘  │
└─────────────────────────────────────────────────────────────────┘
```

### Tech Stack

| Component | Technology | Rationale |
|-----------|-----------|-----------|
| **Framework** | FastAPI | Async-first, auto OpenAPI docs, Pydantic validation, WebSocket support built-in |
| **Database** | PostgreSQL 16 | ACID compliance for financial data, JSON columns for flexible data, excellent indexing |
| **ORM** | SQLAlchemy 2.0 + Alembic | Async ORM with type hints, declarative models, reliable migrations |
| **Cache** | Redis 7 | Session store, rate limiting, real-time pub/sub, analytics caching |
| **Task Queue** | Celery + Redis broker | Background AI processing, report generation, scheduled insight computation |
| **Auth** | JWT (access + refresh tokens) | Stateless auth, works across web and mobile clients |
| **AI/LLM** | Claude API (Anthropic SDK) | Chat assistant, insight generation, transaction categorization, RAG reasoning |
| **Speech-to-Text** | Grok (xAI API) | Voice transcription — fast, accurate, supports streaming transcription |
| **Embeddings** | Claude / Voyage AI | Generate embeddings for transaction descriptions, chat history, user financial context |
| **Vector Store** | pgvector (PostgreSQL extension) | Store and query embeddings directly in Postgres — no separate infra needed |
| **RAG Pipeline** | Custom (embeddings + pgvector + Claude tools) | Retrieval-augmented generation for contextual financial conversations |
| **File Storage** | S3-compatible (MinIO for dev) | Receipt attachments, exported reports, audio files |
| **Validation** | Pydantic v2 | Request/response schemas, settings management |
| **Testing** | pytest + httpx | Async test client, fixtures, parametrized tests |
| **Containerization** | Docker + Docker Compose | Local dev environment, consistent deployments |

---

## 2. Project Structure

```
backend/
├── alembic/                     # Database migrations
│   ├── versions/
│   └── env.py
├── app/
│   ├── __init__.py
│   ├── main.py                  # FastAPI app factory, lifespan events
│   ├── config.py                # Settings via Pydantic BaseSettings
│   ├── dependencies.py          # Shared FastAPI dependencies (db session, current_user)
│   │
│   ├── models/                  # SQLAlchemy ORM models
│   │   ├── __init__.py
│   │   ├── user.py
│   │   ├── account.py
│   │   ├── transaction.py
│   │   ├── category.py
│   │   ├── budget.py
│   │   ├── insight.py
│   │   ├── chat.py
│   │   └── voice_record.py
│   │
│   ├── schemas/                 # Pydantic request/response schemas
│   │   ├── __init__.py
│   │   ├── user.py
│   │   ├── account.py
│   │   ├── transaction.py
│   │   ├── category.py
│   │   ├── budget.py
│   │   ├── insight.py
│   │   ├── chat.py
│   │   ├── voice.py
│   │   └── analytics.py
│   │
│   ├── api/                     # Route handlers
│   │   ├── __init__.py
│   │   ├── router.py            # Main API router aggregation
│   │   ├── auth.py              # Login, signup, refresh, logout
│   │   ├── users.py             # Profile CRUD
│   │   ├── accounts.py          # Account management
│   │   ├── transactions.py      # Transaction CRUD + search + filters
│   │   ├── categories.py        # Category management
│   │   ├── budgets.py           # Budget CRUD
│   │   ├── analytics.py         # Analytics computations
│   │   ├── chat.py              # AI chat endpoints (SSE streaming)
│   │   ├── voice.py             # Voice transcription + command processing
│   │   ├── insights.py          # AI-generated insights
│   │   ├── exports.py           # PDF/CSV report generation
│   │   └── ws.py                # WebSocket connections
│   │
│   ├── rag/                     # RAG pipeline
│   │   ├── __init__.py
│   │   ├── embeddings.py        # Embedding generation (Voyage AI / Claude)
│   │   ├── retriever.py         # pgvector similarity search + hybrid retrieval
│   │   ├── context_builder.py   # Build rich context from retrieved docs + tools
│   │   ├── indexer.py           # Index transactions, insights, patterns into vectors
│   │   └── tools.py             # Tool definitions for Claude (RAG-aware)
│   │
│   ├── services/                # Business logic layer
│   │   ├── __init__.py
│   │   ├── auth_service.py
│   │   ├── transaction_service.py
│   │   ├── account_service.py
│   │   ├── analytics_service.py
│   │   ├── budget_service.py
│   │   ├── ai_service.py        # Claude API integration + RAG orchestration
│   │   ├── chat_service.py
│   │   ├── voice_service.py     # Grok (xAI) transcription integration
│   │   ├── insight_service.py   # Insight generation engine
│   │   ├── export_service.py    # PDF/CSV generation
│   │   └── notification_service.py
│   │
│   ├── core/                    # Cross-cutting concerns
│   │   ├── __init__.py
│   │   ├── database.py          # Async engine, session factory
│   │   ├── redis.py             # Redis client
│   │   ├── security.py          # Password hashing, JWT encode/decode
│   │   ├── storage.py           # S3/MinIO file operations
│   │   └── exceptions.py        # Custom exception classes + handlers
│   │
│   └── tasks/                   # Celery background tasks
│       ├── __init__.py
│       ├── celery_app.py
│       ├── insight_tasks.py     # Periodic insight computation
│       ├── export_tasks.py      # Async report generation
│       └── analytics_tasks.py   # Pre-compute analytics aggregations
│
├── tests/
│   ├── conftest.py              # Shared fixtures (test db, client, auth)
│   ├── test_auth.py
│   ├── test_transactions.py
│   ├── test_analytics.py
│   ├── test_chat.py
│   ├── test_voice.py
│   └── test_budgets.py
│
├── scripts/
│   ├── seed.py                  # Seed database with sample data
│   └── create_superuser.py
│
├── alembic.ini
├── pyproject.toml               # Dependencies, tool config
├── Dockerfile
├── docker-compose.yml           # Postgres, Redis, MinIO, app
└── .env.example
```

---

## 3. Database Schema

### Entity Relationship Diagram

```
┌──────────────┐       ┌──────────────────┐       ┌──────────────┐
│    users     │──1:N──│    accounts      │──1:N──│ transactions │
│              │       │                  │       │              │
│ id (PK)      │       │ id (PK)          │       │ id (PK)      │
│ email        │       │ user_id (FK)     │       │ account_id   │
│ password_hash│       │ name             │       │ user_id (FK) │
│ first_name   │       │ type             │       │ category_id  │
│ last_name    │       │ bank_name        │       │ merchant     │
│ tier         │       │ mask_last4       │       │ amount       │
│ currency     │       │ currency         │       │ type         │
│ timezone     │       │ balance          │       │ payment_meth │
│ avatar_url   │       │ is_primary       │       │ timestamp    │
│ created_at   │       │ is_active        │       │ balance_after│
│ updated_at   │       │ created_at       │       │ status       │
└──────┬───────┘       └──────────────────┘       │ notes        │
       │                                          │ tags (ARRAY) │
       │                                          │ receipt_url  │
       │       ┌──────────────────┐               └──────────────┘
       │──1:N──│    budgets       │                      │
       │       │                  │               ┌──────┴───────┐
       │       │ id (PK)          │               │  categories  │
       │       │ user_id (FK)     │               │              │
       │       │ category_id (FK) │──N:1──────────│ id (PK)      │
       │       │ amount           │               │ user_id (FK) │
       │       │ period           │               │ name         │
       │       │ start_date       │               │ icon         │
       │       │ end_date         │               │ color        │
       │       └──────────────────┘               │ parent_id    │
       │                                          │ is_default   │
       │       ┌──────────────────┐               └──────────────┘
       │──1:N──│  chat_sessions   │
       │       │                  │       ┌──────────────────┐
       │       │ id (PK)          │──1:N──│  chat_messages   │
       │       │ user_id (FK)     │       │                  │
       │       │ title            │       │ id (PK)          │
       │       │ created_at       │       │ session_id (FK)  │
       │       │ updated_at       │       │ role (user/ai)   │
       │       └──────────────────┘       │ content          │
       │                                  │ viz_data (JSONB) │
       │                                  │ created_at       │
       │       ┌──────────────────┐       └──────────────────┘
       │──1:N──│    insights      │
       │       │                  │
       │       │ id (PK)          │       ┌──────────────────┐
       │       │ user_id (FK)     │       │  voice_records   │
       │       │ type             │       │                  │
       │       │ title            │       │ id (PK)          │
       │       │ description      │       │ user_id (FK)     │
       │       │ impact_value     │       │ audio_url        │
       │       │ impact_pct       │       │ transcript       │
       │       │ category         │       │ confidence       │
       │       │ action_type      │       │ duration_sec     │
       │       │ status           │       │ intent           │
       │       │ data (JSONB)     │       │ txn_id (FK, opt) │
       │       │ created_at       │       │ status           │
       │       │ expires_at       │       │ created_at       │
       └───────┘──────────────────┘       └──────────────────┘
```

### Detailed Table Definitions

#### `users`

```sql
CREATE TABLE users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email           VARCHAR(255) NOT NULL UNIQUE,
    password_hash   VARCHAR(255) NOT NULL,
    first_name      VARCHAR(100) NOT NULL,
    last_name       VARCHAR(100) NOT NULL,
    tier            VARCHAR(30) NOT NULL DEFAULT 'free',
                    -- free | premium | premium_sanctuary | private_client
    preferred_currency VARCHAR(3) NOT NULL DEFAULT 'USD',
    timezone        VARCHAR(50) NOT NULL DEFAULT 'UTC',
    avatar_url      TEXT,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_users_email ON users(email);
```

#### `accounts`

```sql
CREATE TABLE accounts (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name            VARCHAR(100) NOT NULL,
    account_type    VARCHAR(20) NOT NULL,
                    -- bank | credit_card | debit_card | savings | wallet | investment
    bank_name       VARCHAR(100),
    mask_last4      VARCHAR(4),
    currency        VARCHAR(3) NOT NULL DEFAULT 'USD',
    balance         NUMERIC(15, 2) NOT NULL DEFAULT 0,
    is_primary      BOOLEAN NOT NULL DEFAULT FALSE,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_accounts_user ON accounts(user_id);
```

#### `categories`

```sql
CREATE TABLE categories (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID REFERENCES users(id) ON DELETE CASCADE,
                    -- NULL for system-default categories
    name            VARCHAR(50) NOT NULL,
    icon            VARCHAR(50) NOT NULL DEFAULT 'category',
    color           VARCHAR(7) NOT NULL DEFAULT '#6BD8CB',
    parent_id       UUID REFERENCES categories(id) ON DELETE SET NULL,
    is_default      BOOLEAN NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_categories_user ON categories(user_id);
CREATE UNIQUE INDEX idx_categories_name_user ON categories(name, user_id);
```

**Default categories (seeded):**
- Housing, Food & Dining, Shopping, Transport, Entertainment, Subscriptions, Utilities, Income, Savings, Investments, Health, Education, Travel, Gifts, Other

#### `transactions`

```sql
CREATE TABLE transactions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    account_id      UUID NOT NULL REFERENCES accounts(id) ON DELETE RESTRICT,
    category_id     UUID REFERENCES categories(id) ON DELETE SET NULL,
    merchant_name   VARCHAR(200) NOT NULL,
    amount          NUMERIC(15, 2) NOT NULL,
    transaction_type VARCHAR(10) NOT NULL,     -- income | expense
    payment_method  VARCHAR(20) NOT NULL DEFAULT 'card',
                    -- upi | card | bank_transfer | cash | wallet | crypto
    description     TEXT,
    balance_after   NUMERIC(15, 2),
    status          VARCHAR(15) NOT NULL DEFAULT 'completed',
                    -- completed | pending | failed | cancelled
    notes           TEXT,
    tags            TEXT[] DEFAULT '{}',
    receipt_url     TEXT,
    occurred_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Critical indexes for the query patterns in the designs
CREATE INDEX idx_txn_user_date ON transactions(user_id, occurred_at DESC);
CREATE INDEX idx_txn_user_category ON transactions(user_id, category_id);
CREATE INDEX idx_txn_user_type ON transactions(user_id, transaction_type);
CREATE INDEX idx_txn_user_merchant ON transactions(user_id, merchant_name);
CREATE INDEX idx_txn_user_status ON transactions(user_id, status);
CREATE INDEX idx_txn_occurred ON transactions(occurred_at DESC);

-- Full-text search index for transaction search
CREATE INDEX idx_txn_search ON transactions
    USING GIN (to_tsvector('english', merchant_name || ' ' || COALESCE(description, '') || ' ' || COALESCE(notes, '')));
```

#### `budgets`

```sql
CREATE TABLE budgets (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category_id     UUID NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    amount          NUMERIC(15, 2) NOT NULL,
    period          VARCHAR(10) NOT NULL DEFAULT 'monthly',
                    -- monthly | quarterly | yearly
    start_date      DATE NOT NULL,
    end_date        DATE,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_budgets_user ON budgets(user_id);
CREATE UNIQUE INDEX idx_budgets_user_category_period ON budgets(user_id, category_id, period)
    WHERE is_active = TRUE;
```

#### `chat_sessions`

```sql
CREATE TABLE chat_sessions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title           VARCHAR(200),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_chat_sessions_user ON chat_sessions(user_id, updated_at DESC);
```

#### `chat_messages`

```sql
CREATE TABLE chat_messages (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id      UUID NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
    role            VARCHAR(10) NOT NULL,      -- user | assistant
    content         TEXT NOT NULL,
    visualization_data JSONB,                   -- chart configs, breakdowns, etc.
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_chat_messages_session ON chat_messages(session_id, created_at);
```

#### `insights`

```sql
CREATE TABLE insights (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    insight_type    VARCHAR(30) NOT NULL,
                    -- spending_pattern | savings_opportunity | yield_opportunity
                    -- | subscription_optimization | budget_alert | trend_analysis
    title           VARCHAR(200) NOT NULL,
    description     TEXT NOT NULL,
    impact_value    NUMERIC(15, 2),
    impact_percentage NUMERIC(5, 2),
    category        VARCHAR(50),
    action_type     VARCHAR(50),
                    -- cancel_subscription | consolidate | rebalance | reduce_spending | etc.
    status          VARCHAR(15) NOT NULL DEFAULT 'active',
                    -- active | dismissed | executed
    data            JSONB,                      -- supporting data for visualizations
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at      TIMESTAMPTZ
);

CREATE INDEX idx_insights_user_status ON insights(user_id, status);
CREATE INDEX idx_insights_user_type ON insights(user_id, insight_type);
```

#### `voice_records`

```sql
CREATE TABLE voice_records (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    audio_url       TEXT,
    transcript      TEXT,
    confidence      NUMERIC(3, 2),
    duration_seconds INTEGER,
    parsed_intent   VARCHAR(30),
                    -- add_transaction | query_balance | ask_advice | set_reminder
    transaction_id  UUID REFERENCES transactions(id) ON DELETE SET NULL,
    status          VARCHAR(15) NOT NULL DEFAULT 'pending',
                    -- pending | transcribing | processed | error
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_voice_user ON voice_records(user_id, created_at DESC);
```

#### `analytics_cache` (materialized/pre-computed)

```sql
CREATE TABLE analytics_cache (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    metric_key      VARCHAR(50) NOT NULL,
                    -- total_liquidity | monthly_savings | net_worth_trend
                    -- | spending_by_category | spending_trend | budget_vs_actual
    period          VARCHAR(20) NOT NULL,       -- 2026-04 | 2026-Q1 | 2026
    data            JSONB NOT NULL,
    computed_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX idx_analytics_cache_key ON analytics_cache(user_id, metric_key, period);
```

#### `embeddings` (pgvector — RAG)

```sql
-- Requires: CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE embeddings (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    source_type     VARCHAR(30) NOT NULL,
                    -- transaction | insight | chat_summary | spending_pattern
                    -- | budget_status | financial_profile
    source_id       UUID,                       -- FK to source record (nullable for derived docs)
    content         TEXT NOT NULL,               -- The text that was embedded
    embedding       vector(1024) NOT NULL,       -- Voyage AI / Claude embedding vector
    metadata        JSONB DEFAULT '{}',          -- Category, date range, amount range, etc.
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- HNSW index for fast approximate nearest neighbor search
CREATE INDEX idx_embeddings_vector ON embeddings
    USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

CREATE INDEX idx_embeddings_user_source ON embeddings(user_id, source_type);
CREATE INDEX idx_embeddings_metadata ON embeddings USING GIN (metadata);
```

**What gets embedded (document types):**

| Source Type | Content Embedded | When Indexed |
|-------------|-----------------|--------------|
| `transaction` | `"{merchant} - {category} - ₹{amount} - {date} - {notes}"` | On transaction create/update |
| `spending_pattern` | `"Monthly spending: Housing 45% (₹4200), Food 28% (₹1240)..."` | Daily recompute |
| `budget_status` | `"Food budget: ₹1240/₹1500 (82.7%) - on track"` | On budget or transaction change |
| `insight` | Full insight title + description text | On insight generation |
| `chat_summary` | Summarized conversation context (last 5 exchanges) | After each chat session |
| `financial_profile` | `"Net worth: ₹284,500. 8 accounts. Premium tier. Monthly savings: ₹3,200"` | Daily recompute |

---

## 4. API Design

All endpoints are prefixed with `/api/v1`. Authentication required unless noted.

### 4.1 Authentication

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/auth/signup` | Register new user |
| POST | `/auth/login` | Login, returns access + refresh tokens |
| POST | `/auth/refresh` | Refresh access token |
| POST | `/auth/logout` | Invalidate refresh token |
| POST | `/auth/forgot-password` | Send password reset email |
| POST | `/auth/reset-password` | Reset password with token |

**Auth Flow:**
- Access token: JWT, 15-minute expiry, stored in memory (frontend)
- Refresh token: opaque UUID, 30-day expiry, stored in httpOnly cookie (web) or secure storage (mobile)
- Refresh tokens stored in Redis with user_id mapping for revocation

```python
# POST /auth/signup
Request:
{
    "email": "alex@example.com",
    "password": "securePassword123!",
    "first_name": "Alex",
    "last_name": "Chen",
    "preferred_currency": "USD"
}

Response: 201
{
    "access_token": "eyJ...",
    "refresh_token": "550e8400-...",
    "user": {
        "id": "uuid",
        "email": "alex@example.com",
        "first_name": "Alex",
        "last_name": "Chen",
        "tier": "free"
    }
}
```

### 4.2 User Profile

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/users/me` | Get current user profile |
| PATCH | `/users/me` | Update profile fields |
| PATCH | `/users/me/avatar` | Upload profile picture |
| DELETE | `/users/me` | Soft-delete account |

### 4.3 Accounts

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/accounts` | List all user accounts |
| POST | `/accounts` | Create new account |
| GET | `/accounts/{id}` | Get account details |
| PATCH | `/accounts/{id}` | Update account |
| DELETE | `/accounts/{id}` | Deactivate account |
| GET | `/accounts/summary` | Aggregated balances across all accounts |

```python
# GET /accounts/summary
Response: 200
{
    "total_balance": 284500.00,
    "total_accounts": 8,
    "currency": "USD",
    "accounts": [
        {
            "id": "uuid",
            "name": "Main Checking",
            "type": "bank",
            "balance": 42500.00,
            "currency": "USD"
        }
    ],
    "change_percentage": 12.4,  # net worth trend
    "change_period": "month"
}
```

### 4.4 Transactions

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/transactions` | List transactions (paginated, filtered) |
| POST | `/transactions` | Create transaction |
| GET | `/transactions/{id}` | Get transaction detail |
| PATCH | `/transactions/{id}` | Update transaction |
| DELETE | `/transactions/{id}` | Delete transaction |
| GET | `/transactions/recent` | Recent transactions for dashboard |
| GET | `/transactions/search` | Full-text search |

**Query Parameters for `GET /transactions`:**

```
?page=1
&per_page=20
&category_id=uuid
&transaction_type=expense
&payment_method=upi
&status=completed
&date_from=2026-01-01
&date_to=2026-03-31
&amount_min=10.00
&amount_max=500.00
&merchant=starbucks
&sort_by=occurred_at    # occurred_at | amount | merchant_name
&sort_order=desc
&group_by=date          # date (for transaction history screen)
```

```python
# GET /transactions?group_by=date&page=1&per_page=20
Response: 200
{
    "groups": [
        {
            "date": "2026-04-02",
            "label": "Today",
            "transactions": [
                {
                    "id": "uuid",
                    "merchant_name": "Starbucks Reserve",
                    "category": {"id": "uuid", "name": "Food & Dining", "icon": "restaurant", "color": "#FFB59A"},
                    "amount": 24.50,
                    "transaction_type": "expense",
                    "payment_method": "card",
                    "occurred_at": "2026-04-02T09:15:00Z",
                    "balance_after": 42475.50,
                    "status": "completed"
                }
            ]
        },
        {
            "date": "2026-04-01",
            "label": "Yesterday",
            "transactions": [...]
        }
    ],
    "pagination": {
        "page": 1,
        "per_page": 20,
        "total_items": 247,
        "total_pages": 13
    }
}

# POST /transactions
Request:
{
    "account_id": "uuid",
    "merchant_name": "Whole Foods",
    "category_id": "uuid",
    "amount": 85.30,
    "transaction_type": "expense",
    "payment_method": "card",
    "occurred_at": "2026-04-02T14:30:00Z",
    "notes": "Weekly groceries",
    "tags": ["groceries", "weekly"]
}
```

### 4.5 Categories

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/categories` | List all categories (default + custom) |
| POST | `/categories` | Create custom category |
| PATCH | `/categories/{id}` | Update category |
| DELETE | `/categories/{id}` | Delete custom category |

### 4.6 Budgets

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/budgets` | List all active budgets |
| POST | `/budgets` | Create budget |
| GET | `/budgets/{id}` | Get budget with actual spending |
| PATCH | `/budgets/{id}` | Update budget |
| DELETE | `/budgets/{id}` | Deactivate budget |
| GET | `/budgets/overview` | All budgets with actual vs allocated |

```python
# GET /budgets/overview
Response: 200
{
    "budgets": [
        {
            "id": "uuid",
            "category": {"id": "uuid", "name": "Food & Dining", "icon": "restaurant"},
            "allocated": 1500.00,
            "actual": 1240.00,
            "percentage_used": 82.7,
            "status": "on_track",
            "period": "monthly",
            "remaining": 260.00
        },
        {
            "id": "uuid",
            "category": {"id": "uuid", "name": "Shopping"},
            "allocated": 800.00,
            "actual": 842.15,
            "percentage_used": 105.3,
            "status": "exceeded",
            "period": "monthly",
            "remaining": -42.15
        }
    ],
    "total_allocated": 5000.00,
    "total_spent": 4200.00,
    "overall_percentage": 84.0
}
```

### 4.7 Analytics

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/analytics/summary` | Total liquidity, monthly savings, net worth trend |
| GET | `/analytics/spending-trend` | Spending over time (line/area chart data) |
| GET | `/analytics/category-breakdown` | Spending by category (donut chart data) |
| GET | `/analytics/top-categories` | Top N spending categories |
| GET | `/analytics/budget-vs-actual` | Budget comparison (bar chart data) |
| GET | `/analytics/income-vs-expense` | Income vs expense comparison |
| GET | `/analytics/balance-trend` | Balance sparkline data |

**Query parameters common to all analytics:**
```
?period=monthly        # monthly | quarterly | yearly | custom
&date_from=2026-01-01
&date_to=2026-03-31
&account_id=uuid       # optional, specific account
```

```python
# GET /analytics/summary
Response: 200
{
    "total_liquidity": 284500.00,
    "monthly_savings": 3200.00,
    "monthly_income": 12500.00,
    "monthly_expenses": 9300.00,
    "net_worth_trend": {
        "value": 284500.00,
        "change_percentage": 12.4,
        "change_absolute": 31400.00,
        "direction": "up",
        "period": "month",
        "total_accounts": 8
    }
}

# GET /analytics/spending-trend?period=monthly&months=6
Response: 200
{
    "data_points": [
        {"month": "2025-11", "label": "Nov", "amount": 8500.00},
        {"month": "2025-12", "label": "Dec", "amount": 11200.00},
        {"month": "2026-01", "label": "Jan", "amount": 7800.00},
        {"month": "2026-02", "label": "Feb", "amount": 9100.00},
        {"month": "2026-03", "label": "Mar", "amount": 8900.00},
        {"month": "2026-04", "label": "Apr", "amount": 3200.00}
    ],
    "average": 8116.67,
    "trend": "stable"
}

# GET /analytics/category-breakdown?period=monthly
Response: 200
{
    "categories": [
        {"name": "Housing", "amount": 4200.00, "percentage": 45.2, "color": "#6BD8CB"},
        {"name": "Food & Dining", "amount": 1240.00, "percentage": 13.3, "color": "#FFB59A"},
        {"name": "Shopping", "amount": 842.15, "percentage": 9.1, "color": "#A6CFC8"},
        {"name": "Transport", "amount": 420.00, "percentage": 4.5, "color": "#BCC9C6"},
        {"name": "Other", "amount": 2597.85, "percentage": 27.9, "color": "#879391"}
    ],
    "total": 9300.00,
    "period": "2026-04"
}

# GET /analytics/budget-vs-actual
Response: 200
{
    "comparisons": [
        {"category": "Home", "budget": 4500.00, "actual": 4200.00, "percentage": 93.3},
        {"category": "Food", "budget": 1500.00, "actual": 1240.00, "percentage": 82.7},
        {"category": "Travel", "budget": 600.00, "actual": 420.00, "percentage": 70.0},
        {"category": "Other", "budget": 2000.00, "actual": 2597.85, "percentage": 129.9}
    ]
}
```

### 4.8 AI Chat (SSE Streaming)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/chat/sessions` | List chat sessions |
| POST | `/chat/sessions` | Create new session |
| GET | `/chat/sessions/{id}/messages` | Get message history |
| POST | `/chat/sessions/{id}/messages` | Send message, get streamed AI response |
| DELETE | `/chat/sessions/{id}` | Delete session |

```python
# POST /chat/sessions/{id}/messages
Request:
{
    "content": "How much did I spend on dining this month?"
}

Response: SSE Stream (text/event-stream)
data: {"type": "text", "content": "Based on your "}
data: {"type": "text", "content": "transactions this month, "}
data: {"type": "text", "content": "you've spent **$1,240.00** on Food & Dining."}
data: {"type": "visualization", "content": {
    "chart_type": "bar",
    "title": "Dining Spend by Week",
    "data": [
        {"label": "Week 1", "value": 320.00},
        {"label": "Week 2", "value": 280.00},
        {"label": "Week 3", "value": 340.00},
        {"label": "Week 4", "value": 300.00}
    ]
}}
data: {"type": "insight", "content": {
    "title": "Weekend Dining Alert",
    "description": "Your weekend dining is 15% higher than weekdays",
    "impact_value": 85.00,
    "action": "Consider meal prepping on Sundays"
}}
data: {"type": "done"}
```

**AI Chat Architecture:**

The AI service uses Claude API with tool use. The LLM has access to the following tools:

1. **`query_transactions`** — Search/filter user's transaction data
2. **`get_analytics`** — Retrieve spending summaries, trends, breakdowns
3. **`get_budget_status`** — Check budget vs actual
4. **`get_account_balances`** — Fetch account info
5. **`add_transaction`** — Create a new transaction from conversation
6. **`get_insights`** — Retrieve active insights

The system prompt provides the AI with:
- User's name, tier, and preferences
- Current date/time context
- Instruction to respond with financial data and visualizations
- Persona as "Aura" — the financial AI assistant

### 4.9 Voice (Grok / xAI)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/voice/transcribe` | Upload audio, transcribe via Grok |
| POST | `/voice/transcribe/stream` | Stream audio chunks, get real-time transcription |
| POST | `/voice/process` | Process transcription into action |
| GET | `/voice/history` | List voice records |

**Grok Integration**: Uses xAI's Grok API for speech-to-text. Grok supports both batch and streaming transcription, which aligns with the real-time transcription UI shown in the voice recording screen.

```python
# POST /voice/transcribe
Request: multipart/form-data
  - audio: <file> (webm, m4a, wav, ogg)

Response: 200
{
    "record_id": "uuid",
    "transcript": "Add expense Starbucks twenty four fifty dining",
    "confidence": 0.94,
    "duration_seconds": 4,
    "language": "en"
}

# POST /voice/transcribe/stream  (WebSocket upgrade)
# Client streams audio chunks, server returns partial transcripts in real-time
# Used for the live transcription display in the voice recording UI

WS /voice/transcribe/stream
Client → {"type": "audio_chunk", "data": "<base64 audio>"}
Client → {"type": "audio_chunk", "data": "<base64 audio>"}
Server → {"type": "partial", "transcript": "Add expense", "is_final": false}
Server → {"type": "partial", "transcript": "Add expense Starbucks", "is_final": false}
Client → {"type": "end"}
Server → {"type": "final", "transcript": "Add expense Starbucks twenty four fifty dining", "confidence": 0.94, "record_id": "uuid"}

# POST /voice/process
Request:
{
    "record_id": "uuid",
    "transcript": "Add expense Starbucks twenty four fifty dining"
}

Response: 200
{
    "intent": "add_transaction",
    "parsed_data": {
        "merchant_name": "Starbucks",
        "amount": 24.50,
        "category": "Food & Dining",
        "transaction_type": "expense"
    },
    "confirmation_message": "Add $24.50 expense at Starbucks under Food & Dining?",
    "requires_confirmation": true
}
```

### 4.10 Insights

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/insights` | List active insights for user |
| GET | `/insights/{id}` | Get insight detail |
| POST | `/insights/{id}/execute` | Execute recommendation |
| POST | `/insights/{id}/dismiss` | Dismiss insight |
| POST | `/insights/generate` | Trigger insight generation (manual) |

```python
# GET /insights
Response: 200
{
    "insights": [
        {
            "id": "uuid",
            "type": "savings_opportunity",
            "title": "Redundant Streaming Subscriptions",
            "description": "You have 3 streaming services totaling $42.90/mo. Consolidating could save $28.90/mo.",
            "impact_value": 28.90,
            "impact_percentage": null,
            "action_type": "cancel_subscription",
            "status": "active",
            "data": {
                "subscriptions": [
                    {"name": "Netflix", "amount": 15.99},
                    {"name": "Hulu", "amount": 12.99},
                    {"name": "Disney+", "amount": 13.99}
                ]
            },
            "created_at": "2026-04-01T10:00:00Z"
        },
        {
            "id": "uuid",
            "type": "yield_opportunity",
            "title": "High-Yield Savings Opportunity",
            "description": "Moving $25,000 to a high-yield account could earn $1,100 annually.",
            "impact_value": 1100.00,
            "impact_percentage": 4.4,
            "action_type": "rebalance",
            "status": "active"
        }
    ],
    "total_potential_savings": 1446.80,
    "count": 5
}
```

### 4.11 Exports

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/exports/transactions` | Generate transaction export (PDF/CSV) |
| GET | `/exports/{id}/status` | Check export status |
| GET | `/exports/{id}/download` | Download generated file |

```python
# POST /exports/transactions
Request:
{
    "format": "pdf",         # pdf | csv
    "date_from": "2026-01-01",
    "date_to": "2026-03-31",
    "category_ids": [],      # empty = all
    "include_summary": true
}

Response: 202
{
    "export_id": "uuid",
    "status": "processing",
    "estimated_seconds": 10
}
```

### 4.12 WebSocket — Real-time Updates

```python
# WS /ws/updates
# After connection, client authenticates with JWT

# Server pushes events:
{"event": "balance_update", "data": {"account_id": "uuid", "new_balance": 42475.50}}
{"event": "transaction_created", "data": {"id": "uuid", "merchant": "...", "amount": 24.50}}
{"event": "insight_generated", "data": {"id": "uuid", "title": "New savings found"}}
{"event": "export_ready", "data": {"export_id": "uuid", "download_url": "/api/v1/exports/uuid/download"}}
```

---

## 5. AI, RAG & Voice Engine

### 5.1 RAG System Architecture

The RAG (Retrieval-Augmented Generation) system is the core intelligence layer. Instead of just passing raw SQL results to Claude, we embed the user's financial data into vectors, retrieve semantically relevant context for each query, and combine it with structured tool results for rich, personalized responses.

```
User Message: "Am I spending too much on food compared to last month?"
    │
    ▼
┌───────────────────────────────────────────────────────────────────┐
│                    RAG PIPELINE                                    │
│                                                                    │
│  ┌─────────────────┐                                              │
│  │ 1. EMBED QUERY  │  Embed the user's message using Voyage AI    │
│  │                 │  → vector(1024)                               │
│  └────────┬────────┘                                              │
│           │                                                        │
│           ▼                                                        │
│  ┌─────────────────┐                                              │
│  │ 2. RETRIEVE     │  Hybrid retrieval:                           │
│  │                 │  a) pgvector cosine similarity (top 10)      │
│  │                 │  b) Metadata filter (user_id, source_type)   │
│  │                 │  c) Recency boost (recent data ranked higher)│
│  │                 │  d) Keyword match fallback (full-text search)│
│  └────────┬────────┘                                              │
│           │                                                        │
│           ▼                                                        │
│  ┌─────────────────┐                                              │
│  │ 3. BUILD        │  Combine:                                    │
│  │    CONTEXT      │  • Retrieved embeddings (spending patterns,  │
│  │                 │    transaction clusters, budget status)       │
│  │                 │  • Structured tool results (exact numbers)    │
│  │                 │  • Conversation history (last 10 messages)    │
│  │                 │  • User financial profile                     │
│  └────────┬────────┘                                              │
│           │                                                        │
│           ▼                                                        │
│  ┌─────────────────┐                                              │
│  │ 4. CLAUDE +     │  Claude with tools + rich context:           │
│  │    TOOLS        │  • System prompt (Aura persona + context)    │
│  │                 │  • Tools for live data queries                │
│  │                 │  • RAG context as prefilled knowledge         │
│  │                 │  • Stream response with visualizations        │
│  └────────┬────────┘                                              │
│           │                                                        │
│           ▼                                                        │
│  ┌─────────────────┐                                              │
│  │ 5. POST-PROCESS │  • Save AI response to chat history          │
│  │                 │  • Update conversation summary embedding      │
│  │                 │  • Log tool usage for analytics               │
│  └─────────────────┘                                              │
└───────────────────────────────────────────────────────────────────┘
```

### 5.2 Embedding & Indexing Pipeline

**Embedding Model**: Voyage AI `voyage-finance-2` (optimized for financial text) or `voyage-3` as fallback. 1024-dimension vectors.

**When documents get indexed:**

```
┌──────────────────────┐
│  Event Triggers       │
│                       │
│  Transaction Created ─┼──► Embed transaction doc
│  Transaction Updated ─┼──► Re-embed transaction doc
│  Transaction Deleted ─┼──► Remove embedding
│                       │
│  Budget Changed ──────┼──► Re-embed budget status doc
│                       │
│  Insight Generated ───┼──► Embed insight doc
│                       │
│  Chat Session Ends ───┼──► Embed conversation summary
│                       │
│  Daily Cron (2 AM) ───┼──► Rebuild:
│                       │    - spending_pattern docs (per category)
│                       │    - financial_profile doc
│                       │    - budget_status docs (all budgets)
│                       │    - monthly summary docs
└──────────────────────┘
```

**Document templates (what gets embedded):**

```python
# Transaction document
f"""Transaction on {date}: {merchant_name} | Category: {category}
Amount: {currency}{amount} ({transaction_type}) | Payment: {payment_method}
Account: {account_name} | Balance after: {currency}{balance_after}
{f'Notes: {notes}' if notes else ''}
{f'Tags: {", ".join(tags)}' if tags else ''}"""

# Spending pattern document (per category, per month)
f"""Spending Pattern - {category} - {month_year}:
Total spent: {currency}{total} across {count} transactions
Average transaction: {currency}{avg}
Largest: {currency}{max} at {max_merchant}
Smallest: {currency}{min} at {min_merchant}
vs Previous month: {change_pct}% {'increase' if change_pct > 0 else 'decrease'}
Top merchants: {top_merchants_list}
Day pattern: {weekday_vs_weekend_split}"""

# Budget status document
f"""Budget Status - {category} - {period}:
Allocated: {currency}{allocated} | Spent: {currency}{actual} | Remaining: {currency}{remaining}
Usage: {percentage}% | Status: {status}
Projected end-of-month: {currency}{projected} ({projected_pct}% of budget)
Daily run rate: {currency}{daily_rate}"""

# Financial profile document
f"""Financial Profile for {user_name} ({tier} member):
Net worth: {currency}{net_worth} across {account_count} accounts
Monthly income: {currency}{monthly_income}
Monthly expenses: {currency}{monthly_expenses}
Monthly savings: {currency}{monthly_savings} (savings rate: {savings_rate}%)
Top spending categories: {top_categories}
Active budgets: {budget_count} | On track: {on_track_count} | Over budget: {over_count}
Accounts: {account_summary}"""

# Conversation summary document
f"""Chat Summary ({session_date}):
User asked about: {topic_summary}
Key data discussed: {data_points_mentioned}
Actions taken: {actions_list}
Recommendations given: {recommendations_list}"""
```

### 5.3 Retrieval Strategy — Hybrid Search

The retriever combines multiple signals for the most relevant context:

```python
class HybridRetriever:
    """
    Retrieval strategy:
    1. Vector similarity  — semantic match via pgvector
    2. Metadata filtering — scope to user, source type, date range
    3. Recency weighting  — recent data gets a boost
    4. Keyword fallback   — full-text search for exact merchant/category names
    """

    async def retrieve(
        self,
        query: str,
        user_id: UUID,
        top_k: int = 10,
        source_types: list[str] | None = None,
        date_range: tuple[date, date] | None = None,
    ) -> list[RetrievedDocument]:

        # 1. Embed the query
        query_embedding = await self.embed(query)

        # 2. Vector search with metadata filters
        vector_results = await db.execute(
            select(Embedding)
            .where(Embedding.user_id == user_id)
            .where(Embedding.source_type.in_(source_types) if source_types else True)
            .order_by(Embedding.embedding.cosine_distance(query_embedding))
            .limit(top_k * 2)  # Over-fetch for re-ranking
        )

        # 3. Keyword search (catches exact names vectors might miss)
        keyword_results = await db.execute(
            select(Embedding)
            .where(Embedding.user_id == user_id)
            .where(
                func.to_tsvector('english', Embedding.content)
                .match(func.plainto_tsquery('english', query))
            )
            .limit(5)
        )

        # 4. Merge, deduplicate, re-rank with recency boost
        merged = self._merge_and_rerank(
            vector_results, keyword_results,
            recency_weight=0.15,  # 15% boost for recent data
            top_k=top_k
        )

        return merged
```

**Source type routing** — Based on the query, the retriever prioritizes different document types:

| Query Pattern | Priority Source Types |
|--------------|---------------------|
| "How much did I spend on..." | `spending_pattern`, `transaction` |
| "Am I on budget for..." | `budget_status`, `spending_pattern` |
| "What's my net worth / balance" | `financial_profile` |
| "Last time we talked about..." | `chat_summary` |
| "Any suggestions / advice" | `insight`, `spending_pattern`, `budget_status` |
| "Tell me about [merchant]" | `transaction` (filtered by merchant) |

### 5.4 Claude Tools (RAG-Aware)

Claude receives both RAG context (pre-fetched, embedded in system prompt) and live tools (for real-time queries). This dual approach means Claude has background knowledge from embeddings AND can fetch exact numbers on demand.

```python
AURA_SYSTEM_PROMPT = """You are Aura, a premium AI financial assistant for Fivo.
You help users understand their finances, track spending, manage budgets,
and make smarter financial decisions.

## Your personality
- Knowledgeable but approachable — explain finances without jargon
- Proactive — notice patterns and surface insights before being asked
- Precise — always cite exact numbers from tools, never guess amounts
- Visual — use charts when data is better shown than told

## User context
{user_financial_profile}

## Relevant financial context (from your knowledge of this user)
{rag_retrieved_context}

## Conversation history
{conversation_history}

## Rules
- ALWAYS use tools to get exact, current numbers — don't rely on context alone for amounts
- Context above gives you background knowledge for richer analysis
- When comparing periods, use get_spending_comparison tool for exact numbers
- When the user asks about a pattern, combine context knowledge with tool data
- Generate charts for any data with 3+ data points
- For transaction creation from voice, ALWAYS confirm before executing
- Use the user's preferred currency ({user_currency})
"""

CHAT_TOOLS = [
    {
        "name": "query_transactions",
        "description": "Search and filter the user's financial transactions. Use for finding specific transactions, listing recent activity, or getting raw transaction data.",
        "input_schema": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "description": "Category name to filter by"},
                "date_from": {"type": "string", "format": "date"},
                "date_to": {"type": "string", "format": "date"},
                "merchant": {"type": "string", "description": "Merchant name (partial match)"},
                "transaction_type": {"type": "string", "enum": ["income", "expense"]},
                "payment_method": {"type": "string", "enum": ["upi", "card", "bank_transfer", "cash", "wallet"]},
                "amount_min": {"type": "number"},
                "amount_max": {"type": "number"},
                "search_query": {"type": "string", "description": "Full-text search across merchant, description, notes"},
                "limit": {"type": "integer", "default": 10},
                "sort_by": {"type": "string", "enum": ["date", "amount"], "default": "date"}
            }
        }
    },
    {
        "name": "get_spending_summary",
        "description": "Get aggregated spending breakdown by category for a time period. Returns totals, percentages, and category-level data suitable for donut/bar charts.",
        "input_schema": {
            "type": "object",
            "properties": {
                "period": {"type": "string", "enum": ["week", "month", "quarter", "year"]},
                "category": {"type": "string", "description": "Specific category, or omit for all"},
                "date_from": {"type": "string", "format": "date"},
                "date_to": {"type": "string", "format": "date"}
            }
        }
    },
    {
        "name": "get_spending_comparison",
        "description": "Compare spending between two time periods. Returns side-by-side totals and percentage changes per category. Use when user asks about trends or changes.",
        "input_schema": {
            "type": "object",
            "properties": {
                "period_a_from": {"type": "string", "format": "date"},
                "period_a_to": {"type": "string", "format": "date"},
                "period_b_from": {"type": "string", "format": "date"},
                "period_b_to": {"type": "string", "format": "date"},
                "category": {"type": "string", "description": "Optional category filter"}
            },
            "required": ["period_a_from", "period_a_to", "period_b_from", "period_b_to"]
        }
    },
    {
        "name": "get_account_balances",
        "description": "Get all account balances, total net worth, and account-level details.",
        "input_schema": {"type": "object", "properties": {}}
    },
    {
        "name": "get_budget_status",
        "description": "Check budget allocation vs actual spending. Returns status, percentage used, projected end-of-period, and daily run rate.",
        "input_schema": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "description": "Specific category, or omit for all budgets"}
            }
        }
    },
    {
        "name": "get_recurring_transactions",
        "description": "Identify recurring/subscription transactions. Groups by merchant and frequency.",
        "input_schema": {
            "type": "object",
            "properties": {
                "min_occurrences": {"type": "integer", "default": 2, "description": "Minimum times a transaction must recur"}
            }
        }
    },
    {
        "name": "get_merchant_analysis",
        "description": "Deep dive into spending at a specific merchant. Returns total spent, frequency, average transaction, trend over time.",
        "input_schema": {
            "type": "object",
            "properties": {
                "merchant_name": {"type": "string"},
                "months": {"type": "integer", "default": 6}
            },
            "required": ["merchant_name"]
        }
    },
    {
        "name": "create_transaction",
        "description": "Create a new transaction. ALWAYS confirm with the user before executing. Show them the parsed data and ask for confirmation.",
        "input_schema": {
            "type": "object",
            "properties": {
                "merchant_name": {"type": "string"},
                "amount": {"type": "number"},
                "category": {"type": "string"},
                "transaction_type": {"type": "string", "enum": ["income", "expense"]},
                "payment_method": {"type": "string", "enum": ["upi", "card", "bank_transfer", "cash", "wallet"]},
                "account_id": {"type": "string", "description": "Account UUID, uses primary if omitted"},
                "notes": {"type": "string"},
                "occurred_at": {"type": "string", "format": "date-time", "description": "Defaults to now"}
            },
            "required": ["merchant_name", "amount", "transaction_type"]
        }
    },
    {
        "name": "generate_chart",
        "description": "Generate a chart visualization to embed in your response. Use for any data with 3+ data points.",
        "input_schema": {
            "type": "object",
            "properties": {
                "chart_type": {"type": "string", "enum": ["bar", "horizontal_bar", "line", "area", "donut", "progress"]},
                "title": {"type": "string"},
                "data": {"type": "array", "items": {"type": "object"}},
                "x_key": {"type": "string"},
                "y_key": {"type": "string"},
                "color": {"type": "string", "description": "Primary color for the chart"}
            },
            "required": ["chart_type", "data"]
        }
    },
    {
        "name": "search_financial_context",
        "description": "Semantic search over the user's financial history and patterns. Use when the user asks vague or open-ended questions that need contextual understanding rather than exact queries.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Natural language search query"},
                "source_types": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["transaction", "spending_pattern", "budget_status", "insight", "chat_summary", "financial_profile"]},
                    "description": "Types of documents to search. Omit for all."
                },
                "top_k": {"type": "integer", "default": 5}
            },
            "required": ["query"]
        }
    }
]
```

**How RAG + Tools work together** — an example flow:

```
User: "Am I spending too much on food compared to last month?"

1. RAG RETRIEVAL (pre-fetch, before Claude call):
   Query embedding → cosine search → returns:
   - spending_pattern doc: "Food & Dining March 2026: ₹1,240 across 18 txns..."
   - spending_pattern doc: "Food & Dining Feb 2026: ₹1,080 across 15 txns..."
   - budget_status doc: "Food budget: ₹1,240/₹1,500 (82.7%) - on track"
   → Injected into system prompt as context

2. CLAUDE REASONING (with context + tools):
   Claude sees the context, knows roughly what the numbers are.
   Claude calls get_spending_comparison tool for EXACT current numbers.
   Claude calls get_budget_status tool for live budget status.
   Claude calls generate_chart tool to create a comparison bar chart.

3. STREAMED RESPONSE:
   "Your food spending is up 14.8% this month — ₹1,240 vs ₹1,080 last month.
   That said, you're still within your ₹1,500 budget (82.7% used) with 5 days left.
   [BAR CHART: Feb vs Mar food spending]
   The increase is mainly from 3 extra dining-out transactions on weekends.
   Consider meal prepping on Sundays to bring this back down."
```

### 5.5 Insight Generation Engine

Insights are generated via a background Celery task that runs:
- **On-demand**: When user opens dashboard or requests refresh
- **Scheduled**: Daily at midnight (user's timezone)
- **Event-driven**: After N new transactions are added

**Insight Generation Pipeline:**

```
1. SPENDING PATTERN ANALYSIS
   ─ Compare current period to previous period by category
   ─ Detect anomalies (>20% variance)
   ─ Identify day-of-week patterns (weekend spending spikes)
   ─ Output: spending_pattern insights
   ─ Embed: pattern documents updated in vector store

2. SUBSCRIPTION DETECTION
   ─ Find recurring transactions (same merchant, similar amount, monthly cadence)
   ─ Cross-reference subscriptions for overlap (multiple streaming services)
   ─ Calculate potential savings from cancellation
   ─ Output: subscription_optimization insights

3. SAVINGS OPPORTUNITIES
   ─ Analyze category spend vs budget
   ─ Identify high-frequency small transactions (daily coffee)
   ─ Calculate impact of behavioral changes
   ─ Output: savings_opportunity insights

4. YIELD ANALYSIS
   ─ Check idle cash in low-interest accounts
   ─ Calculate potential earnings from higher-yield alternatives
   ─ Output: yield_opportunity insights

5. BUDGET ALERTS
   ─ Check actual vs budget (>80% triggers warning, >100% triggers alert)
   ─ Project end-of-period based on current rate
   ─ Output: budget_alert insights

6. REBUILD EMBEDDINGS
   ─ Recompute spending_pattern docs for each active category
   ─ Recompute financial_profile doc
   ─ Recompute budget_status docs for each active budget
   ─ Embed all new insight docs
```

**Implementation approach**: SQL aggregation queries compute raw metrics. Claude generates human-readable insight text and determines relevance/priority. All generated insights are embedded into the vector store for future RAG retrieval.

### 5.6 Voice Command Processing (Grok / xAI)

```
Audio Input (file or stream)
    │
    ├── Batch Mode ──────────────────┐
    │   (POST /voice/transcribe)     │
    │                                ▼
    │                     ┌──────────────────┐
    │                     │  Grok xAI API    │
    │                     │  (audio/          │
    │                     │   transcriptions) │──► Transcript + confidence
    │                     └────────┬─────────┘
    │                              │
    ├── Stream Mode ───────────────┤
    │   (WS /voice/transcribe/     │
    │    stream)                    │
    │   Real-time audio chunks ──► │
    │   Partial transcripts ◄───── │
    │                              │
    │                              ▼
    │                   ┌──────────────────┐
    │                   │  Claude API      │
    │                   │  (Intent Parse)  │
    │                   │                  │
    │                   │  + RAG context   │──► Intent + entities + context
    │                   │  for smarter     │
    │                   │  disambiguation  │
    │                   └────────┬─────────┘
    │                            │
    │                            ▼
    │                   ┌──────────────────┐
    │                   │  Action Router   │
    │                   │                  │
    │                   │  add_transaction │──► Create txn (with confirmation)
    │                   │  query_balance   │──► Fetch and return balance
    │                   │  ask_advice      │──► Route to chat service (with RAG)
    │                   │  set_reminder    │──► Create scheduled notification
    │                   │  categorize      │──► Re-categorize a transaction
    │                   └──────────────────┘
```

**Why Grok for STT**: Grok's xAI API provides fast transcription with good support for financial terminology (amounts, merchant names, currency references). The streaming mode enables the real-time transcription display shown in the voice recording UI design.

**RAG-enhanced voice processing**: When the user says "Add the usual Starbucks order", the intent parser uses RAG context to look up the user's typical Starbucks transaction (amount, category, payment method) and pre-fill those fields — smarter defaults from history.

```python
# Voice service — Grok integration
class VoiceService:
    def __init__(self, xai_client: XAIClient, ai_service: AIService):
        self.xai = xai_client
        self.ai = ai_service

    async def transcribe(self, audio_file: UploadFile) -> TranscriptionResult:
        """Batch transcription via Grok."""
        response = await self.xai.audio.transcriptions.create(
            model="grok-2-audio",
            file=audio_file,
            language="en",
            response_format="json"
        )
        return TranscriptionResult(
            transcript=response.text,
            confidence=response.confidence,
            duration_seconds=response.duration
        )

    async def parse_intent(
        self, transcript: str, user_id: UUID
    ) -> ParsedVoiceCommand:
        """Parse transcript into structured command using Claude + RAG."""
        # Retrieve relevant context (e.g., past transactions at mentioned merchants)
        rag_context = await self.ai.retrieve_context(
            query=transcript,
            user_id=user_id,
            source_types=["transaction", "spending_pattern"],
            top_k=5
        )

        response = await self.ai.parse_voice_command(
            transcript=transcript,
            rag_context=rag_context
        )
        return response
```

---

## 6. Security Considerations

### Authentication & Authorization
- **Password hashing**: bcrypt via passlib
- **JWT**: RS256 signing (asymmetric keys), 15-min access token, 30-day refresh token
- **Rate limiting**: Redis-backed, per-user and per-IP limits
  - Auth endpoints: 5 req/min
  - General API: 60 req/min
  - AI chat: 20 req/min
  - Voice upload: 10 req/min
- **CORS**: Whitelist frontend origins only

### Data Protection
- All financial amounts stored as `NUMERIC(15,2)` — never floating point
- Sensitive fields (account numbers) stored masked — only last 4 digits
- Audio files auto-deleted after 24 hours of processing
- Database-level row security: all queries filtered by `user_id`
- Input validation via Pydantic schemas on every endpoint
- SQL injection prevention via SQLAlchemy parameterized queries

### API Security
- All endpoints require valid JWT except auth routes
- File upload size limits (audio: 10MB, receipts: 5MB)
- Content-type validation on uploads
- HTTPS enforced in production

---

## 7. Performance & Scalability

### Caching Strategy (Redis)

| Key Pattern | TTL | Description |
|-------------|-----|-------------|
| `user:{id}:profile` | 1 hour | User profile data |
| `user:{id}:accounts:summary` | 5 min | Account balances summary |
| `user:{id}:analytics:{metric}:{period}` | 15 min | Analytics computations |
| `user:{id}:categories` | 1 hour | Category list |
| `user:{id}:insights:active` | 30 min | Active insights |
| `rate:{ip}:{endpoint}` | 1 min | Rate limit counters |

**Cache invalidation**: On write operations (create/update/delete transaction, update account), invalidate relevant analytics and summary caches for that user.

### Database Optimization
- **Indexes**: All query patterns from the API have corresponding indexes (see schema above)
- **Partitioning**: `transactions` table partitioned by `occurred_at` (monthly) once data grows beyond ~1M rows
- **Connection pooling**: SQLAlchemy async pool, min 5, max 20 connections
- **Read replicas**: For analytics queries in production (future)

### Background Processing (Celery)

| Task | Trigger | Priority |
|------|---------|----------|
| Generate insights | Daily schedule + after 5 new transactions | Medium |
| Pre-compute analytics | Daily schedule, 2 AM | Low |
| Generate export (PDF/CSV) | User request | High |
| Process voice recording | Upload event | High |
| Clean expired insights | Daily, 3 AM | Low |
| Purge old audio files | Daily, 4 AM | Low |

---

## 8. Implementation Phases

### Phase 1: Foundation (Week 1)

- [ ] Initialize project structure (see Section 2)
- [ ] Set up `pyproject.toml` with dependencies
- [ ] Docker Compose with PostgreSQL 16, Redis 7, MinIO
- [ ] FastAPI app factory with lifespan events (startup/shutdown)
- [ ] Pydantic settings (`config.py`) loading from `.env`
- [ ] Database engine + async session factory
- [ ] Alembic initialization and first migration
- [ ] Health check endpoint (`GET /health`)
- [ ] Custom exception handlers
- [ ] Logging configuration (structured JSON logs)
- [ ] Base SQLAlchemy model with `id`, `created_at`, `updated_at`

**Deliverable**: `docker compose up` starts the full stack, `/health` returns OK.

### Phase 2: Auth & Users (Week 1-2)

- [ ] User model + migration
- [ ] Password hashing utility (bcrypt)
- [ ] JWT encode/decode utility (RS256)
- [ ] Signup endpoint with validation
- [ ] Login endpoint returning token pair
- [ ] Refresh token endpoint + Redis storage
- [ ] Logout with token revocation
- [ ] `get_current_user` dependency for protected routes
- [ ] User profile GET/PATCH endpoints
- [ ] Rate limiting middleware (Redis-backed)
- [ ] CORS middleware configuration

**Deliverable**: Full auth flow working, protected endpoints accessible with JWT.

### Phase 3: Core Data — Accounts, Categories, Transactions (Week 2-3)

- [ ] Account model + CRUD endpoints
- [ ] Account summary aggregation endpoint
- [ ] Category model + seed default categories (migration)
- [ ] Category CRUD endpoints
- [ ] Transaction model + migration with all indexes
- [ ] Transaction CRUD endpoints
- [ ] Transaction search with full-text search
- [ ] Transaction filtering (category, date, type, payment method, amount range)
- [ ] Transaction date-grouping for history view
- [ ] Transaction pagination
- [ ] Running balance calculation (trigger or application-level)
- [ ] Account balance update on transaction create/update/delete

**Deliverable**: All transaction CRUD working with search, filtering, and date grouping. Account balances auto-update.

### Phase 4: Analytics (Week 3-4)

- [ ] Analytics service with SQL aggregation queries
- [ ] Summary endpoint (total liquidity, monthly savings, net worth trend)
- [ ] Spending trend endpoint (monthly data points)
- [ ] Category breakdown endpoint (donut chart data)
- [ ] Top spending categories endpoint
- [ ] Budget vs actual endpoint
- [ ] Income vs expense comparison
- [ ] Balance sparkline data
- [ ] Analytics cache table + caching logic
- [ ] Cache invalidation on transaction writes

**Deliverable**: All analytics endpoints returning chart-ready data. Redis caching active.

### Phase 5: Budgets (Week 4)

- [ ] Budget model + migration
- [ ] Budget CRUD endpoints
- [ ] Budget overview with actual spending computation
- [ ] Budget status calculation (on_track, warning, exceeded)
- [ ] Budget alerts integration with insights

**Deliverable**: Full budget management with real-time status tracking.

### Phase 6: RAG Foundation (Week 4-5)

- [ ] Enable pgvector extension in PostgreSQL
- [ ] Embeddings table model + migration
- [ ] Voyage AI client setup (embedding generation)
- [ ] Embedding service: generate embeddings for text documents
- [ ] Indexer service: embed transactions, patterns, profiles on create/update
- [ ] Hybrid retriever: pgvector cosine search + metadata filtering + keyword fallback
- [ ] Context builder: assemble RAG context from retrieved documents
- [ ] Transaction create/update hooks to trigger embedding
- [ ] Daily Celery task to rebuild spending_pattern + financial_profile embeddings
- [ ] Test retrieval quality with sample queries

**Deliverable**: RAG pipeline operational — financial documents indexed, semantic search returning relevant context.

### Phase 7: AI Chat + RAG (Week 5-6)

- [ ] Claude API client setup (Anthropic SDK)
- [ ] Chat session and message models + migrations
- [ ] Chat session CRUD endpoints
- [ ] Aura system prompt template with RAG context injection
- [ ] AI service with all tool definitions (10 tools — see Section 5.4)
- [ ] Tool handlers: `query_transactions`, `get_spending_summary`, `get_spending_comparison`, `get_account_balances`, `get_budget_status`, `get_recurring_transactions`, `get_merchant_analysis`, `create_transaction`, `generate_chart`, `search_financial_context`
- [ ] RAG context pre-fetch on each chat message (embed query → retrieve → inject)
- [ ] SSE streaming endpoint for chat responses
- [ ] Chat message persistence (user + AI messages)
- [ ] Post-response: embed conversation summary for future context
- [ ] Visualization data embedding in responses

**Deliverable**: Working AI chat with RAG-augmented responses, streaming, tool use, and inline charts. Aura has deep contextual knowledge of user's financial history.

### Phase 8: Voice Processing — Grok (Week 6-7)

- [ ] Voice record model + migration
- [ ] Audio file upload to S3/MinIO
- [ ] Grok xAI API client setup
- [ ] Batch transcription endpoint (`POST /voice/transcribe`)
- [ ] Streaming transcription WebSocket (`WS /voice/transcribe/stream`)
- [ ] Intent parsing via Claude + RAG context (smart defaults from history)
- [ ] Voice process endpoint (transcript → structured action)
- [ ] Action router (add_transaction, query, advice, categorize)
- [ ] Voice history endpoint
- [ ] Audio file cleanup task (24h retention)

**Deliverable**: End-to-end voice flow — upload/stream audio → Grok transcription → RAG-enhanced intent parsing → action. Real-time transcription for the voice UI.

### Phase 9: Insights Engine (Week 7-8)

- [ ] Insight model + migration
- [ ] Celery setup with Redis broker
- [ ] Spending pattern analysis task
- [ ] Subscription detection task
- [ ] Savings opportunity computation
- [ ] Yield analysis computation
- [ ] Budget alert generation
- [ ] Insight CRUD endpoints (list, dismiss, execute)
- [ ] Scheduled insight generation (daily cron)
- [ ] Event-driven generation (after N transactions)
- [ ] Embed all generated insights into vector store
- [ ] Rebuild pattern/profile embeddings as part of insight pipeline

**Deliverable**: Automated insight generation producing actionable recommendations. All insights indexed for RAG retrieval.

### Phase 10: Exports & Real-time (Week 8-9)

- [ ] PDF generation (ReportLab or WeasyPrint)
- [ ] CSV export
- [ ] Async export via Celery task
- [ ] Export status polling + download endpoints
- [ ] WebSocket endpoint with JWT auth
- [ ] Real-time balance update broadcasting
- [ ] Transaction event broadcasting
- [ ] Insight notification broadcasting

**Deliverable**: Export flow working (request → background generate → download). WebSocket pushing real-time events.

### Phase 11: Polish & Hardening (Week 9-10)

- [ ] Comprehensive test suite (pytest)
  - Unit tests for services
  - Integration tests for API endpoints
  - Test fixtures with factory functions
- [ ] API documentation review (auto-generated OpenAPI)
- [ ] Error handling audit — consistent error response format
- [ ] Performance profiling (slow query detection)
- [ ] Security audit (rate limits, input validation, auth edge cases)
- [ ] Database seed script with realistic sample data
- [ ] Production deployment config (Dockerfile, env vars, health checks)
- [ ] CI pipeline (lint + test + type check)

**Deliverable**: Production-ready backend with test coverage, documentation, and deployment artifacts.

---

## 9. Dependencies

```toml
[project]
name = "fivo-backend"
requires-python = ">=3.12"

dependencies = [
    # Framework
    "fastapi>=0.115",
    "uvicorn[standard]>=0.34",
    "python-multipart>=0.0.18",

    # Database
    "sqlalchemy[asyncio]>=2.0",
    "asyncpg>=0.30",
    "alembic>=1.14",

    # Cache & Queue
    "redis>=5.2",
    "celery[redis]>=5.4",

    # Auth & Security
    "pyjwt[crypto]>=2.9",
    "passlib[bcrypt]>=1.7",

    # Validation
    "pydantic>=2.10",
    "pydantic-settings>=2.7",

    # AI, RAG & Voice
    "anthropic>=0.42",
    "xai-sdk>=0.4",          # Grok API (xAI) for voice transcription
    "voyageai>=0.3",         # Voyage AI embeddings (finance-optimized)
    "pgvector>=0.3",         # pgvector Python bindings for SQLAlchemy

    # Storage
    "boto3>=1.36",           # S3-compatible storage

    # Export
    "weasyprint>=63",        # PDF generation
    "openpyxl>=3.1",         # Excel/CSV

    # Utilities
    "httpx>=0.28",
    "python-dateutil>=2.9",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.3",
    "pytest-asyncio>=0.24",
    "httpx>=0.28",           # async test client
    "factory-boy>=3.3",
    "ruff>=0.8",
    "mypy>=1.13",
]
```

---

## 10. Environment Configuration

```env
# .env.example

# App
APP_ENV=development
APP_DEBUG=true
APP_HOST=0.0.0.0
APP_PORT=8000

# Database
DATABASE_URL=postgresql+asyncpg://fivo:fivo@localhost:5432/fivo

# Redis
REDIS_URL=redis://localhost:6379/0

# Auth
JWT_PRIVATE_KEY_PATH=./keys/private.pem
JWT_PUBLIC_KEY_PATH=./keys/public.pem
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=15
JWT_REFRESH_TOKEN_EXPIRE_DAYS=30

# AI & LLM
ANTHROPIC_API_KEY=sk-ant-...

# Voice (Grok / xAI)
XAI_API_KEY=xai-...

# Embeddings (Voyage AI)
VOYAGE_API_KEY=pa-...
VOYAGE_MODEL=voyage-finance-2

# Storage (S3/MinIO)
S3_ENDPOINT_URL=http://localhost:9000
S3_ACCESS_KEY=minioadmin
S3_SECRET_KEY=minioadmin
S3_BUCKET_NAME=fivo-uploads

# CORS
CORS_ORIGINS=["http://localhost:3000","http://localhost:8081"]
```

---

## 11. Docker Compose (Development)

```yaml
services:
  api:
    build: .
    ports:
      - "8000:8000"
    env_file: .env
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
    volumes:
      - ./app:/app/app
    command: uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

  celery-worker:
    build: .
    env_file: .env
    depends_on:
      - redis
      - postgres
    command: celery -A app.tasks.celery_app worker --loglevel=info

  celery-beat:
    build: .
    env_file: .env
    depends_on:
      - redis
    command: celery -A app.tasks.celery_app beat --loglevel=info

  postgres:
    image: pgvector/pgvector:pg16    # PostgreSQL 16 with pgvector extension
    environment:
      POSTGRES_USER: fivo
      POSTGRES_PASSWORD: fivo
      POSTGRES_DB: fivo
    ports:
      - "5432:5432"
    volumes:
      - pgdata:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U fivo"]
      interval: 5s
      timeout: 5s
      retries: 5

  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      timeout: 5s
      retries: 5

  minio:
    image: minio/minio
    ports:
      - "9000:9000"
      - "9001:9001"
    environment:
      MINIO_ROOT_USER: minioadmin
      MINIO_ROOT_PASSWORD: minioadmin
    command: server /data --console-address ":9001"
    volumes:
      - miniodata:/data

volumes:
  pgdata:
  miniodata:
```

---

## 12. Error Response Format

All errors follow a consistent structure:

```json
{
    "error": {
        "code": "VALIDATION_ERROR",
        "message": "Invalid request data",
        "details": [
            {"field": "amount", "message": "Amount must be positive"}
        ]
    }
}
```

Error codes:
- `VALIDATION_ERROR` (422) — Request validation failed
- `UNAUTHORIZED` (401) — Missing or invalid token
- `FORBIDDEN` (403) — Insufficient permissions
- `NOT_FOUND` (404) — Resource not found
- `CONFLICT` (409) — Duplicate resource (e.g., duplicate email)
- `RATE_LIMITED` (429) — Too many requests
- `INTERNAL_ERROR` (500) — Unexpected server error

---

## 13. Key Design Decisions & Rationale

| Decision | Rationale |
|----------|-----------|
| **FastAPI over Django** | Async-first for WebSocket + SSE streaming. Auto OpenAPI docs. Lighter weight — we don't need Django's admin, ORM, or template engine. |
| **SQLAlchemy 2.0 over raw SQL** | Type-safe queries, migration support, relationship loading control. Async support is mature in 2.0. |
| **Separate service layer** | Routes stay thin (validation + response). Business logic testable without HTTP. Easy to swap implementations. |
| **SSE for chat, not WebSocket** | SSE is simpler for one-directional AI streaming. Frontend `EventSource` or `fetch` with ReadableStream. WebSocket reserved for bidirectional real-time updates. |
| **Claude for chat + insight text** | Single LLM provider. Tool use for structured financial queries. Claude's large context window handles conversation history well. |
| **Grok (xAI) for STT over Whisper** | Fast transcription with streaming support for real-time UI. Good financial terminology recognition. xAI API is straightforward to integrate. |
| **RAG with pgvector over standalone vector DB** | pgvector lives inside PostgreSQL — no extra infra (Pinecone, Weaviate). Transactional consistency with relational data. HNSW index is fast enough for per-user queries. |
| **Hybrid retrieval (vector + keyword)** | Pure vector search misses exact merchant/category names. Keyword fallback catches literal matches. Combined re-ranking gives best results. |
| **Voyage AI for embeddings** | `voyage-finance-2` is optimized for financial text. Better semantic understanding of amounts, categories, and financial patterns than general-purpose embeddings. |
| **RAG context + live tools (dual approach)** | RAG gives Claude background knowledge (patterns, history) without tool calls. Tools give exact current numbers. Combined = faster responses with deeper analysis. |
| **Celery for background tasks** | Report generation, insight computation, and embedding rebuilds are CPU-bound. Celery provides retry, scheduling, and monitoring. |
| **NUMERIC(15,2) for money** | Never use float for financial data. PostgreSQL NUMERIC is exact decimal. 15 digits supports up to trillions. |
| **Redis for cache + rate limiting** | Single dependency for multiple concerns. Pub/sub for WebSocket event broadcasting. |
| **Pre-computed analytics cache** | Analytics queries aggregate large transaction sets. Caching avoids repeated expensive queries. Invalidated on writes. |
| **UUID primary keys** | No sequential ID enumeration attacks. Safe to expose in URLs. Works well with distributed systems. |
