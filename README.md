DBS TRADE

Institutional AI Trading Automation Platform

Trade Smarter. Execute with Precision. Control Every Decision.

DBS TRADE is a modular AI-powered trading automation platform engineered to connect intelligent market analysis, configurable trading strategies, risk management, and MetaTrader 5 execution in one integrated ecosystem.

Built with a security-first architecture, DBS TRADE combines an Android-based Trading Control Center, an intelligent backend, and a dedicated MetaTrader 5 Expert Advisor to deliver a structured and controlled automated trading workflow.

Designed initially for XAUUSD (Gold) with configurable multi-symbol support.

---

🚀 Platform Overview

DBS TRADE is designed around one fundamental principle:

Intelligent Analysis. Controlled Execution. Verified Trading.

Rather than allowing AI to execute trades without restrictions, DBS TRADE implements a layered decision-making architecture where local strategy validation, AI confirmation, risk controls, and broker execution work together.

Core Ecosystem

Component| Technology| Purpose
Android Application| Kotlin, Jetpack Compose, Material 3| Trading Control Center
Backend| Python, FastAPI, PostgreSQL, Redis| Trading Intelligence & API
AI Center| Multi-provider AI, BYOK| AI Analysis & Confirmation
Strategy Engine| SMC, ICT, CISD, FVG| Market Setup Detection
Risk Engine| Python| Trade Risk Validation
MT5 Expert Advisor| MQL5| Broker Execution
Infrastructure| Docker, PostgreSQL, Redis| Deployment & Data Management

---

⭐ Key Features

1. AI Trading Intelligence

An integrated AI Center designed to provide additional analysis and confirmation of trading opportunities.

Features:

- Bring Your Own Key (BYOK).
- Configurable AI providers.
- AI market analysis and setup confirmation.
- Token Optimizer to help manage AI usage.
- AI request budget management.
- Timeout and failure protection.
- AI responses cannot override the Risk Engine.
- AI failure automatically results in WAIT / NO TRADE.

2. Advanced Strategy Engine

A strategy engine combining multiple technical trading methodologies.

Supported analysis frameworks:

- Smart Money Concepts (SMC).
- Inner Circle Trader (ICT).
- Change in State of Delivery (CISD).
- Fair Value Gap (FVG).
- Multi-condition setup validation.
- Configurable trading modes.
- Integrated strategy backtesting.

The engine is designed to validate trading setups before they enter the AI confirmation stage.

3. Intelligent Risk Management

Risk management is integrated into the trading decision pipeline.

Capabilities:

- Manual Lot configuration.
- Automatic Lot calculation.
- Centralized Risk Engine.
- Trade validation before execution.
- Single Active Trade Cycle Lock.
- Persistent trade state management.
- Fail-Closed protection.

Important: The Single Active Trade Cycle Lock is a mandatory system-level protection and cannot be disabled.

4. MetaTrader 5 Integration

DBS TRADE connects to MetaTrader 5 through a dedicated Expert Advisor.

Execution capabilities:

- BUY_LIMIT orders only.
- SELL_LIMIT orders only.
- HMAC-SHA256 signed communication.
- Broker execution status verification.
- Pending order monitoring.
- Position monitoring.
- Trade closure verification.
- No market-order fallback.

DBS TRADE does not automatically convert failed pending orders into market orders.

5. Android Trading Control Center

A dedicated Android application built using native Kotlin and Jetpack Compose.

Technology:

- Kotlin.
- Jetpack Compose.
- Material 3.
- MVVM Architecture.
- Retrofit / OkHttp.
- WebSocket.
- Android Keystore.
- WorkManager.

Includes a 13-screen navigation architecture for managing the platform's trading functionality.

6. Secure Backend Infrastructure

Built with modern backend technologies:

- FastAPI.
- Pydantic.
- SQLAlchemy 2.0.
- Alembic Database Migration.
- PostgreSQL.
- Redis.
- JWT Authentication.
- Refresh Token Rotation.
- Background Worker.

Designed to support structured API communication, persistent trading state, authentication, and backend processing.

---

🛡️ Security & Trading Safety Architecture

DBS TRADE prioritizes execution integrity and controlled trading operations.

Five Core Safety Principles

1. Single Active Trade Cycle Lock

Only one active trading cycle is permitted at a time.

Trading sequence:

"IDLE → ANALYSIS → VALIDATION → AI CONFIRMATION → PENDING ORDER → OPEN POSITION → VERIFIED CLOSE → IDLE"

A new analysis cannot begin until the previous trade cycle has been verified as closed.

2. Pending Limit Orders Only

The execution engine supports BUY_LIMIT and SELL_LIMIT exclusively.

Market-order fallback is not permitted.

3. AI Is a Confirmation Layer

AI is not authorized to bypass local setup validation, modify Manual Lot, or override risk restrictions.

4. Fail-Closed Protection

If broker state becomes uncertain, the system enters "ERROR_LOCKED" rather than assuming that trading is safe to continue.

5. Live Trading Disabled by Default

Demo forward testing is required before enabling live trading. Live activation requires explicit confirmation.

---

🏗️ System Architecture

             ANDROID CONTROL CENTER
              Kotlin / Jetpack Compose
                       |
                       |
                 REST API / WS
                       |
                       v
              DBS TRADE BACKEND
                 FastAPI
                       |
          +------------+------------+
          |            |            |
          v            v            v
      AI CENTER    STRATEGY      RISK ENGINE
       BYOK        ENGINE        VALIDATION
          |        SMC/ICT       Manual/Auto
          |        CISD/FVG         Lot
          |            |            |
          +------------+------------+
                       |
                       v
              TRADE CYCLE LOCK
                       |
                       v
                MT5 EXECUTION
                 MQL5 EA
                       |
                       v
                BROKER / MT5
                       |
                       v
              EXECUTION VERIFICATION
                       |
                       v
                POSITION CLOSED
                       |
                       v
                 RELEASE LOCK

---

📱 Technology Stack

Layer| Technologies
Mobile| Kotlin, Jetpack Compose
UI Framework| Material 3
Architecture| MVVM
API| FastAPI, REST, WebSocket
Database| PostgreSQL
Cache| Redis
ORM| SQLAlchemy 2.0
Migration| Alembic
AI Integration| BYOK
Trading Strategy| SMC, ICT, CISD, FVG
Execution| MetaTrader 5, MQL5
Security| JWT, HMAC-SHA256, Android Keystore
Infrastructure| Docker Compose
Background Processing| Worker

---

📂 Project Structure

DBS-TRADE/
│
├── android-app/
│   └── Android Control Center
│
├── backend/
│   ├── API
│   ├── Authentication
│   ├── AI Center
│   ├── Strategy Engine
│   ├── Risk Engine
│   ├── Trade Cycle Manager
│   └── MT5 Bridge
│
├── mt5-ea/
│   ├── DBS_TRADE.mq5
│   └── Include/
│       └── 7 EA Modules
│
├── branding/
│   └── assets/
│
├── infrastructure/
│   ├── Docker Compose
│   ├── PostgreSQL Backup
│   ├── PostgreSQL Restore
│   └── VPS Firewall Hardening
│
└── docs/
    ├── Architecture
    ├── Database Schema
    ├── API Documentation
    ├── Security
    ├── Trade Cycle
    ├── Deployment Guide
    ├── VPS Setup
    └── MT5 Setup

---

⚙️ Installation & Deployment

DBS TRADE is designed for deployment using a modular infrastructure.

Main deployment requirements:

- Android device for the Control Center.
- Windows VPS for MetaTrader 5 and Expert Advisor.
- Backend server supporting Docker.
- PostgreSQL database.
- Redis service.
- MetaTrader 5 broker account.
- AI provider API key (BYOK), when AI features are enabled.

Refer to the "/docs" directory for detailed setup, configuration, and deployment instructions.

---

🎯 Development Philosophy

DBS TRADE follows these principles:

- Modular Architecture: Independent components with defined responsibilities.
- Execution Integrity: Broker state must be verified.
- AI-Assisted Decisions: AI supports analysis without bypassing system restrictions.
- Risk-First Design: Risk validation is part of the execution pipeline.
- Security by Design: Authentication, signed communication, and protected credentials.
- Operational Transparency: Trading states and failures must be handled explicitly.

---

⚠️ Risk Disclaimer

DBS TRADE is a trading automation and analytical software platform. It does not guarantee profits or eliminate financial risk.

Trading gold (XAUUSD), forex, and other financial instruments involves substantial risk, including the possibility of losing invested capital.

Past performance, strategy backtesting, and AI-generated analysis do not guarantee future results.

Users are responsible for their trading decisions, broker configuration, risk settings, and live-trading activation.

Always perform demo testing before using real funds.

---

👨‍💻 Project

DBS TRADE – Institutional AI Trading Automation Platform

GitHub Repository:
https://github.com/joashgevio-lab/dbs-trade

Official Website:
https://dbstrade.com

---

Built for Precision. Engineered for Control.

DBS TRADE
Intelligent Trading Technology. Controlled Execution. Institutional Architecture.
