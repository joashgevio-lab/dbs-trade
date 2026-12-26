# DBS TRADE — Development Setup Guide

## 1. Prasyarat
- **Backend**: Python 3.11+ (direkomendasikan 3.12), PostgreSQL 16 (atau SQLite untuk pengujian cepat), Redis 7.
- **Android**: JDK 17, Android SDK Platform 35, Build Tools 35.0.0, Gradle 8.10+.
- **MetaTrader 5**: MetaTrader 5 Desktop (Windows) + MetaEditor untuk mengompilasi `mt5-ea/DBS_TRADE.mq5`.

## 2. Menjalankan Backend Secara Lokal
```bash
cd DBS-TRADE/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
# Edit .env dan isi DBS_JWT_SECRET_KEY serta DBS_SECRET_ENCRYPTION_KEY
alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
Dokumentasi OpenAPI tersedia di: `http://127.0.0.1:8000/api/v1/docs` dan `docs/api/openapi.json`.

## 3. Menjalankan Automated Tests, Linter & Type Checks
```bash
cd DBS-TRADE/backend
pytest -v
ruff check app tests
mypy app
```

## 4. Mem-build Aplikasi Android DBS TRADE
```bash
cd DBS-TRADE/android-app
# Pastikan ANDROID_HOME dan JAVA_HOME (JDK 17) terpasang
gradle assembleDebug
gradle assembleRelease
```
APK hasil build berada di `android-app/app/build/outputs/apk/debug/` dan `release/`.
Untuk menandatangani Release APK, set environment variables:
`DBS_KEYSTORE_PATH`, `DBS_KEYSTORE_PASSWORD`, `DBS_KEY_ALIAS`, `DBS_KEY_PASSWORD`.

## 5. Regenerasi Ikon Resmi DBS TRADE
Sumber: `branding/assets/DBS_TRADE_App_Icon_Reference.png`.
```bash
python3 branding/assets/generate_icons.py
```
Lihat panduan lengkap di `branding/assets/ICON_ASSETS_GUIDE.md`.
