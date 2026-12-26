# DBS TRADE — Panduan AI BYOK, Risk Management & Keselamatan Trading

## 1. Pengaturan AI Provider (BYOK — Bring Your Own Key)
1. Buka layar **AI Center** di aplikasi Android **DBS TRADE** (atau endpoint `/api/v1/ai/credentials`).
2. Pilih salah satu dari 6 provider yang didukung:
   - **OpenAI**, **Google Gemini**, **Anthropic Claude**, **DeepSeek**, **OpenRouter**, atau **Custom OpenAI-Compatible**.
3. Masukkan API Key milik Anda sendiri. Kunci dienkripsi di backend (*at rest*) dan hanya ditampilkan dalam bentuk *masked* (`xxxx...yyyy`). Kunci tidak pernah disimpan di APK atau EA MT5.
4. Tekan **Test Connection**, lalu lakukan **Refresh Model Catalog** (`POST /api/v1/ai/models/refresh`) untuk menarik daftar model terbaru dari provider.
5. Pilih **satu provider dan satu model aktif**. Automatic fallback nonaktif secara default.
6. Tetapkan batas **Token Optimizer & Cost Control**:
   - `max_input_tokens`, `max_output_tokens`, `daily_request_limit`, `daily_token_limit`, `monthly_budget_usd`, dan pastikan `hard_stop_on_budget = true`.
   - Bila anggaran habis, timeout, error, atau respons JSON tidak valid, sistem otomatis menghasilkan **`WAIT / NO TRADE`**.

## 2. Pengaturan Risk Engine & Lot (Wajib Sebelum Start)
Sistem menolak mengaktifkan Auto Trading sebelum Anda secara eksplisit mengisi dan mengonfirmasi:
1. **Risk Settings**: Stop Loss wajib (tidak dapat dinonaktifkan), Minimum Risk/Reward, Max Risk per Trade %, Max Daily/Weekly Loss %, Max Drawdown %, Max Consecutive Losses, Max Spread, Max Margin Usage %, Min Margin Level %.
2. **Lot Settings**:
   - **Manual Lot**: Anda menentukan lot eksak (mis. 0.01, 0.02, 0.05, 0.10, atau custom). AI & Strategy Engine **tidak pernah** mengubahnya. Jika tidak sesuai `volume_min/max/step` broker, order ditolak (tidak dibulatkan diam-diam).
   - **Auto Lot**: Dihitung dari Balance/Equity, Risk %, jarak Entry–SL, serta `tick_size`, `tick_value`, `contract_size`, dan `volume_step` aktual dari MT5.

## 3. Aturan Keselamatan Inti (Tidak Dapat Dinonaktifkan)
- **Single Active Trade Cycle Lock**: Maksimal 1 pending limit order aktif ATAU 1 posisi aktif pada satu waktu. Tidak ada martingale, grid, atau stacking.
- **Pending Limit Only**: Hanya `BUY_LIMIT` dan `SELL_LIMIT`. Market order dinonaktifkan secara permanen di backend, EA, dan UI Android.
- **Demo Forward Test Wajib**: Live trading nonaktif secara default. Aktivasi Live membutuhkan konfirmasi risiko eksplisit dengan frasa `ENABLE LIVE DBS TRADE`.
- **Fail-Closed**: Jika status broker tidak diketahui atau terjadi ketidaksesuaian rekonsiliasi, siklus masuk status `ERROR_LOCKED` hingga rekonsiliasi MT5 bersih.
