# DBS TRADE — Brand Asset Inventory & Original Logo Preservation

## 1. Lokasi Aset Logo Asli di Repository

| Aset | Path Eksak di Repository | Format & Resolusi | Ukuran | Status |
|---|---|---|---|---|
| **Logo Referensi Asli (Master)** | `branding/assets/DBS_TRADE_App_Icon_Reference.png` | PNG RGBA, `1024×1024` | 734 KB | **ORIGINAL PERMANENT ASSET** |
| **Clean Badge Export (Tanpa Margin Luar)** | `branding/assets/exports/dbs_trade_icon_clean_1024.png` | PNG RGBA, `1024×1024` | 680 KB | Turunan bersih langsung dari referensi asli |
| **Web / High-Res Export** | `branding/assets/exports/dbs_trade_playstore_512.png` | PNG RGBA, `512×512` | 228 KB | Turunan 512px langsung dari referensi asli |
| **Android Splash Drawable** | `android-app/app/src/main/res/drawable/dbs_trade_splash_logo.png` | PNG RGBA, `512×512` | 228 KB | Terpasang di Android APK |
| **Android Adaptive & Legacy Mipmaps** | `android-app/app/src/main/res/mipmap-{mdpi..xxxhdpi}/ic_launcher*.png` | PNG RGBA | 23 files | Terpasang di Android APK |

## 2. Aturan Preservasi Logo pada Web App V2.0
1. File `branding/assets/exports/dbs_trade_playstore_512.png` (ekstraksi bersih langsung dari `DBS_TRADE_App_Icon_Reference.png` tanpa mengubah warna, tipografi, simbol, atau proporsi) disalin **apa adanya (bit-for-bit)** ke:
   - `web-app/public/brand/dbs-trade-logo.png`
   - `web-app/public/favicon.png`
2. Seluruh komponen (`SplashLogo`, `Sidebar`, `MobileHeader`, `LoginView`) WAJIB merender `<img src="/brand/dbs-trade-logo.png" alt="DBS TRADE" className="object-contain" />`.
3. Dilarang mengganti logo dengan SVG/CSS buatan, mengubah warna/teksnya, memotong, memutar, atau meregangkan rasio aspeknya. Efek *metallic gold light sweep* pada Splash Screen diterapkan pada overlay container saja, tidak memodifikasi artwork asli.
