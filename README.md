
<div align="center">

# DBS TRADE

### INSTITUTIONAL AI TRADING AUTOMATION PLATFORM

**INTELLIGENT ANALYSIS · CONTROLLED EXECUTION · BROKER-VERIFIED TRADING**

A Modular AI-Powered Trading Automation Ecosystem

[![Platform](https://img.shields.io/badge/PLATFORM-ANDROID%20%7C%20BACKEND%20%7C%20MT5-0B132B?style=for-the-badge)](https://github.com/joashgevio-lab/dbs-trade)
[![Kotlin](https://img.shields.io/badge/ANDROID-KOTLIN-7F52FF?style=for-the-badge&logo=kotlin&logoColor=white)](https://kotlinlang.org/)
[![FastAPI](https://img.shields.io/badge/BACKEND-FASTAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/DATABASE-POSTGRESQL-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![MT5](https://img.shields.io/badge/EXECUTION-METATRADER%205-1C6E8C?style=for-the-badge)](https://www.metatrader5.com/)

[🌐 OFFICIAL WEBSITE](https://dbs-trade.my.id/) • [💻 GITHUB REPOSITORY](https://github.com/joashgevio-lab/dbs-trade) • [📚 DOCUMENTATION](docs/)

</div>

---

## 🚀 ABOUT DBS TRADE

**DBS TRADE** is a modular AI-powered trading automation platform engineered to integrate intelligent market analysis, technical strategy validation, risk management, and automated MetaTrader 5 execution within one coordinated ecosystem.

The platform combines three primary components:

1. **Android Control Center** — A native Android application for trading system management and monitoring.
2. **Intelligent Backend** — A centralized engine responsible for AI integration, strategy processing, risk validation, authentication, and trade-cycle orchestration.
3. **MetaTrader 5 Expert Advisor** — A dedicated MQL5 execution component responsible for communicating with the broker and managing permitted pending orders.

Initially designed for **XAUUSD (Gold)** with configurable multi-symbol support.

### Our Philosophy

> Intelligence in Analysis. Discipline in Risk. Precision in Execution.

DBS TRADE follows a controlled trading architecture where AI assists the decision process, strategy rules validate market setups, risk controls govern execution, and broker information determines the actual trade state.

AI is not granted unrestricted authority over trading operations.

---

## ⭐ CORE FEATURES

### 01. AI CENTER — INTELLIGENT MARKET ANALYSIS

The AI Center provides integration with supported AI providers through a Bring Your Own Key (BYOK) architecture.

**Features:**

- Configurable AI provider integration.
- AI-assisted market analysis.
- Trading setup confirmation.
- Token Optimizer.
- AI request budget management.
- API timeout protection.
- AI failure handling.
- Controlled AI decision integration.
- Risk Engine priority enforcement.

AI confirmation is only requested when local setup validation succeeds and the Trade Cycle Lock is available.

If AI fails, times out, or exceeds its configured budget, the system follows:

`WAIT / NO TRADE`

AI cannot override the Risk Engine or modify Manual Lot settings.

### 02. ADVANCED STRATEGY ENGINE

A technical strategy engine integrating multiple trading methodologies.

| Strategy | Description |
|---|---|
| SMC | Smart Money Concepts |
| ICT | Inner Circle Trader |
| CISD | Change in State of Delivery |
| FVG | Fair Value Gap |

**Additional capabilities:**

- Three independent strategy modes.
- Multi-condition setup validation.
- Configurable strategy settings.
- Integrated backtesting.
- Local setup validation.
- Structured signal processing.

### 03. INTELLIGENT RISK MANAGEMENT

DBS TRADE integrates a centralized Risk Engine to validate trading operations before execution.

**Features:**

- Manual Lot configuration.
- Automatic Lot calculation.
- Risk validation.
- Trade-cycle restrictions.
- Persistent execution lock.
- Broker-state verification.
- Fail-Closed protection.

Risk validation remains part of the mandatory execution pipeline.

### 04. METATRADER 5 INTEGRATION

A dedicated MQL5 Expert Advisor connects the backend trading system with MetaTrader 5.

**Execution capabilities:**

- BUY_LIMIT orders only.
- SELL_LIMIT orders only.
- HMAC-SHA256 signed communication.
- Pending-order monitoring.
- Position monitoring.
- Broker execution-state verification.
- Trade closure verification.
- No market-order fallback.

The system does not automatically convert rejected or unfilled pending orders into market orders.

### 05. ANDROID CONTROL CENTER

A native Android application developed with modern Android technologies.

**Technology stack:**

- Kotlin.
- Jetpack Compose.
- Material 3.
- MVVM Architecture.
- Retrofit.
- OkHttp.
- WebSocket.
- Android Keystore.
- WorkManager.

The project architecture specifies 13 navigation screens for managing the platform.

### 06. SECURE BACKEND INFRASTRUCTURE

A centralized backend responsible for managing platform operations.

**Features:**

- FastAPI REST API.
- JWT Authentication.
- Refresh Token Rotation.
- AI Center.
- Strategy Engine.
- Risk Engine.
- Trade Cycle Manager.
- MT5 Bridge.
- PostgreSQL persistence.
- Redis integration.
- Background Worker.

---

## 🧠 AI-ASSISTED TRADING ARCHITECTURE

DBS TRADE uses AI as a controlled analysis and confirmation layer rather than an unrestricted execution authority.

**AI processing principles:**

1. Local strategy analysis identifies a potential setup.
2. Strategy conditions must be validated.
3. Trade Cycle Lock must be in IDLE state.
4. AI confirmation is requested.
5. Backend validates the resulting decision.
6. Risk Engine evaluates execution eligibility.
7. Permitted pending orders are communicated to MT5.

### AI Failure Handling

| Condition | System Behavior |
|---|---|
| AI timeout | WAIT / NO TRADE |
| API failure | WAIT / NO TRADE |
| Budget exhausted | WAIT / NO TRADE |
| Invalid setup | NO TRADE |
| Lock unavailable | No new trading cycle |
| Risk validation failure | Execution rejected |

AI cannot bypass mandatory trading restrictions.

---

## 🛡️ TRADING SAFETY & EXECUTION INTEGRITY

DBS TRADE implements five fundamental safety principles.

### 1. SINGLE ACTIVE TRADE CYCLE LOCK

Only one active trade cycle is permitted at a time.

The lock is:

- Persisted in PostgreSQL.
- Non-disableable.
- Controlled by the backend.
- Released only after verified trade closure.

**Trade Cycle Lifecycle:**

```text
              IDLE
                |
                v
         LOCAL ANALYSIS
                |
                v
       STRATEGY VALIDATION
                |
                v
        AI CONFIRMATION
                |
                v
       RISK VALIDATION
                |
                v
       PENDING LIMIT ORDER
                |
                v
          OPEN POSITION
                |
                v
      BROKER CLOSE VERIFICATION
                |
                v
          RELEASE LOCK
                |
                v
              IDLE
```

A new trading analysis cycle cannot begin before the previous cycle has been verified as closed and the lock has been released.

### 2. PENDING LIMIT ORDERS ONLY

The execution system permits:

- `BUY_LIMIT`
- `SELL_LIMIT`

Market orders are excluded from the defined EA execution policy.

### 3. AI CONFIRMATION ONLY

AI cannot:

- Bypass strategy validation.
- Override the Risk Engine.
- Modify Manual Lot.
- Bypass the Single Active Trade Cycle Lock.

### 4. FAIL-CLOSED PROTECTION

If broker execution state becomes uncertain, the system enters:

```text
ERROR_LOCKED
```

The system does not assume that trading can safely continue while the broker state remains uncertain.

### 5. LIVE TRADING OFF BY DEFAULT

Live trading is disabled by default.

Demo forward testing should be completed before live activation.

Explicit confirmation is required to enable live trading.

---

## 🏗️ SYSTEM ARCHITECTURE

```text
                  DBS TRADE ECOSYSTEM
                           |
                           v
                ANDROID CONTROL CENTER
                  Kotlin / Compose
                           |
                    REST API / WS
                           |
                           v
                    BACKEND SERVER
                        FASTAPI
                           |
          +----------------+----------------+
          |                |                |
          v                v                v
       AI CENTER      STRATEGY ENGINE    RISK ENGINE
        BYOK           SMC / ICT          LOT CONTROL
                       CISD / FVG         VALIDATION
          |                |                |
          +----------------+----------------+
                           |
                           v
                SINGLE ACTIVE TRADE LOCK
                     POSTGRESQL
                           |
                           v
                      MT5 BRIDGE
                           |
                           v
                  MQL5 EXPERT ADVISOR
                           |
                           v
                     METATRADER 5
                           |
                           v
                     BROKER ACCOUNT
                           |
                           v
                EXECUTION VERIFICATION
                           |
                           v
                VERIFIED TRADE CLOSURE
                           |
                           v
                     RELEASE LOCK
```

---

## ⚙️ TECHNOLOGY STACK

| Layer | Technologies |
|---|---|
| Android Development | Kotlin |
| UI Framework | Jetpack Compose |
| Design System | Material 3 |
| Architecture | MVVM |
| Networking | Retrofit / OkHttp |
| Real-Time Communication | WebSocket |
| Android Security | Android Keystore |
| Background Processing | WorkManager |
| Backend | Python / FastAPI |
| Data Validation | Pydantic |
| ORM | SQLAlchemy 2.0 |
| Database Migration | Alembic |
| Database | PostgreSQL |
| Cache | Redis |
| AI Integration | BYOK |
| Strategy Engine | SMC / ICT / CISD / FVG |
| Trading Execution | MQL5 |
| Message Authentication | HMAC-SHA256 |
| Infrastructure | Docker Compose |

---

## 📂 PROJECT STRUCTURE

```text
DBS-TRADE/
│
├── android-app/
│   ├── Kotlin
│   ├── Jetpack Compose
│   ├── Material 3
│   ├── MVVM Architecture
│   ├── Retrofit / OkHttp
│   ├── WebSocket
│   ├── Android Keystore
│   └── WorkManager
│
├── backend/
│   ├── FastAPI
│   ├── Pydantic
│   ├── Authentication
│   ├── AI Center
│   ├── Token Optimizer
│   ├── Strategy Engine
│   ├── Risk Engine
│   ├── Trade Cycle Manager
│   ├── MT5 Bridge
│   ├── SQLAlchemy
│   └── Alembic
│
├── mt5-ea/
│   ├── DBS_TRADE.mq5
│   └── Include/
│       └── 7 EA Modules
│
├── branding/
│   └── assets/
│       ├── App Icon Reference
│       ├── Adaptive Icon
│       ├── Legacy Icon
│       └── Splash Assets
│
├── infrastructure/
│   ├── Docker Compose
│   ├── PostgreSQL Backup
│   ├── PostgreSQL Restore
│   └── Windows VPS Firewall Hardening
│
└── docs/
    ├── Architecture
    ├── Database Schema
    ├── API Contract
    ├── OpenAPI Specification
    ├── Security Documentation
    ├── Trade Cycle Specification
    ├── Setup Guide
    ├── Deployment Guide
    ├── VPS Guide
    ├── MT5 Guide
    ├── Validation Reports
    └── Known Limitations
```

---

## 🌐 DEPLOYMENT REQUIREMENTS

DBS TRADE is designed for modular infrastructure deployment.

| Requirement | Purpose |
|---|---|
| Android Device | Trading Control Center |
| Backend Server | API and application processing |
| Docker Compose | Infrastructure orchestration |
| PostgreSQL | Persistent database |
| Redis | Cache and processing support |
| Windows VPS | MetaTrader 5 execution environment |
| MT5 Broker Account | Demo and optional live trading |
| AI API Key | AI provider integration |

### Deployment Flow

```text
ANDROID APPLICATION
        |
        v
BACKEND SERVER
        |
        +---- POSTGRESQL
        |
        +---- REDIS
        |
        +---- BACKGROUND WORKER
        |
        +---- AI PROVIDER
        |
        v
MT5 BRIDGE
        |
        v
WINDOWS VPS
        |
        v
METATRADER 5
        |
        v
BROKER ACCOUNT
```

Refer to the `docs/` directory for detailed setup and deployment instructions.

---

## 🔐 SECURITY ARCHITECTURE

Security is integrated into the platform architecture.

**Project security components:**

- JWT authentication.
- Refresh Token Rotation.
- Android Keystore.
- HMAC-SHA256 signed communication.
- Persistent trade-cycle state.
- Fail-Closed protection.
- VPS firewall hardening scripts.
- PostgreSQL backup and restore scripts.

### Security Recommendations

- Never expose API secrets.
- Never commit broker credentials.
- Protect database credentials.
- Secure JWT signing secrets.
- Restrict VPS access.
- Use encrypted connections.
- Keep production environment variables outside source control.

---

## 🧪 TESTING & VALIDATION

Before enabling live trading, the following testing process is recommended:

1. Configure backend infrastructure.
2. Verify database connectivity.
3. Verify Android authentication.
4. Test API and WebSocket communication.
5. Validate AI provider integration.
6. Test AI failure and timeout behavior.
7. Validate strategy conditions.
8. Test Risk Engine restrictions.
9. Test Single Active Trade Cycle Lock.
10. Verify BUY_LIMIT and SELL_LIMIT restrictions.
11. Test broker disconnection.
12. Test uncertain execution states.
13. Verify trade closure.
14. Perform demo forward testing.
15. Review logs and execution integrity.

Backtesting and demo results do not guarantee future live-market performance.

---

## 📚 DOCUMENTATION

Detailed implementation references are maintained inside the `docs/` directory.

Documentation includes:

- System Architecture.
- Database Schema.
- API Contract.
- OpenAPI Specification.
- Security Design.
- Trade Cycle Specification.
- Installation Guide.
- Backend Deployment.
- VPS Configuration.
- MT5 Integration.
- Validation Reports.
- Known Limitations.

---

## 🙏 THANKS & ACKNOWLEDGEMENTS

DBS TRADE would like to express our sincere gratitude to everyone who has contributed their time, knowledge, support, collaboration, and dedication throughout the development of this project.

### SPECIAL THANKS

- **FRI PALUPUH**
- **KRISTOFORUS FASKO**
- **DBS TEAM**
- **DEBUGGING TEAM**

Your contributions, collaboration, ideas, and commitment are an important part of the DBS TRADE journey.

Every contribution, whether through development, testing, debugging, feedback, or support, helps make this project better.

**Together, We Build. Together, We Innovate. Together, We Move Forward.**

<div align="center">

### DBS TRADE DEVELOPMENT TEAM

*Built with Dedication. Driven by Innovation.*

</div>

---

## ⚠️ DISCLAIMER

DBS TRADE is software for trading automation and market analysis. It is not a broker, investment adviser, or guarantee of trading performance.

Trading XAUUSD, forex, and other financial instruments involves substantial financial risk, including the possibility of losing invested capital.

AI analysis, strategy signals, backtesting, and historical performance do not guarantee future results.

Technical protections cannot eliminate market risk, liquidity risk, connectivity failures, broker-related issues, or execution risks.

Users are responsible for:

- Trading configuration.
- Broker and account selection.
- Risk settings.
- Demo testing.
- Live trading activation.
- All trading decisions.

**Always test with a demo account before enabling live trading. Never trade money you cannot afford to lose.**

---

<div align="center">

# DBS TRADE

### BEYOND AUTOMATED TRADING.

**INTELLIGENT ANALYSIS. DISCIPLINED EXECUTION. VERIFIED CONTROL.**

[🌐 OFFICIAL WEBSITE](https://dbs-trade.my.id/)

[💻 GITHUB REPOSITORY](https://github.com/joashgevio-lab/dbs-trade)

**© DBS TRADE — ALL RIGHTS RESERVED.**

*Built with Innovation. Engineered for Control.*

</div>
