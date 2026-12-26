# DBS TRADE — Panduan Aset Ikon & Branding

## 1. Sumber Referensi Resmi
- **File Referensi Utama**: `branding/assets/DBS_TRADE_App_Icon_Reference.png` (1024×1024 PNG RGBA)
- **Identitas Visual**:
  - Bidang: *rounded-square* navy/dark blue (`#1D3252` → `#0B1528`)
  - Simbol: Huruf "D" dengan grafik panah naik cyan/turquoise/green
  - Tipografi: `"DBS"` berwarna putih, `"TRADE"` berwarna cyan

## 2. Daftar File Hasil Ekspor

### A. Folder `branding/assets/exports/`
| File | Ukuran | Fungsi |
|---|---|---|
| `dbs_trade_icon_clean_1024.png` | 1024×1024 | Artwork badge bersih tanpa area luar berlebih |
| `dbs_trade_playstore_512.png` | 512×512 | Aset katalog / Play Store high-res |
| `ic_launcher_background_432.png` | 432×432 | Master layer background adaptive icon (full-bleed navy gradient) |
| `ic_launcher_foreground_432.png` | 432×432 | Master layer foreground adaptive icon (safe zone 66/108 dipatuhi) |
| `preview_adaptive_circle_256.png` | 256×256 | Pratinjau pemotongan mask lingkaran Android launcher |

### B. Resource Android (`android-app/app/src/main/res/`)
- `mipmap-anydpi-v26/ic_launcher.xml` & `ic_launcher_round.xml` (Adaptive Icon XML)
- `mipmap-{mdpi,hdpi,xhdpi,xxhdpi,xxxhdpi}/ic_launcher.png` (48, 72, 96, 144, 192 px)
- `mipmap-{mdpi,hdpi,xhdpi,xxhdpi,xxxhdpi}/ic_launcher_round.png` (48, 72, 96, 144, 192 px)
- `mipmap-{mdpi,hdpi,xhdpi,xxhdpi,xxxhdpi}/ic_launcher_background.png` (108, 162, 216, 324, 432 px)
- `mipmap-{mdpi,hdpi,xhdpi,xxhdpi,xxxhdpi}/ic_launcher_foreground.png` (108, 162, 216, 324, 432 px)
- `drawable/dbs_trade_splash_logo.png` (512×512 untuk splash screen & login header)

## 3. Cara Mengganti atau Regenerasi Aset Ikon
1. Ganti `branding/assets/DBS_TRADE_App_Icon_Reference.png` dengan file PNG resolusi minimal 1024×1024.
2. Jalankan skrip generator:
   ```bash
   python3 branding/assets/generate_icons.py
   ```
3. Periksa `branding/assets/exports/preview_adaptive_circle_256.png` untuk memastikan simbol dan teks `DBS TRADE` berada sepenuhnya di dalam *safe zone* 66dp/108dp.
4. Build ulang aplikasi Android (`./gradlew assembleDebug` / `assembleRelease`) dan verifikasi tampilan launcher pada perangkat/emulator.
