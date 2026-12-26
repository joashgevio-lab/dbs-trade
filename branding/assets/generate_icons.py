"""Generate official DBS TRADE Android adaptive, legacy, and splash icons from reference artwork.

Source reference: DBS_TRADE_App_Icon_Reference.png
Preserves original proportions, typography ("DBS" white, "TRADE" cyan), navy rounded-square
palette, and cyan/turquoise/green upward-arrow emblem without redesigning the logo.
"""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
BRANDING_DIR = ROOT / "branding" / "assets"
EXPORT_DIR = BRANDING_DIR / "exports"
ANDROID_RES = ROOT / "android-app" / "app" / "src" / "main" / "res"
REF_PATH = BRANDING_DIR / "DBS_TRADE_App_Icon_Reference.png"

LEGACY_DENSITIES = {
    "mdpi": 48,
    "hdpi": 72,
    "xhdpi": 96,
    "xxhdpi": 144,
    "xxxhdpi": 192,
}

ADAPTIVE_DENSITIES = {
    "mdpi": 108,
    "hdpi": 162,
    "xhdpi": 216,
    "xxhdpi": 324,
    "xxxhdpi": 432,
}


def make_navy_gradient_bg(size: int) -> Image.Image:
    """Create clean full-bleed navy gradient matching the reference icon interior."""
    bg = Image.new("RGBA", (size, size))
    px = bg.load()
    cx, cy = size * 0.5, size * 0.38
    max_r = size * 0.78
    # Reference interior tones: center-top (#1D3252) -> edges/bottom (#0B1528)
    c_in = (29, 50, 82)
    c_out = (11, 21, 40)
    for y in range(size):
        for x in range(size):
            dist = math.hypot(x - cx, y - cy) / max_r
            t = min(1.0, max(0.0, dist ** 1.15))
            r = int(c_in[0] + (c_out[0] - c_in[0]) * t)
            g = int(c_in[1] + (c_out[1] - c_in[1]) * t)
            b = int(c_in[2] + (c_out[2] - c_in[2]) * t)
            px[x, y] = (r, g, b, 255)
    return bg


def extract_clean_badge(ref: Image.Image) -> Image.Image:
    """Crop the clean rounded-square icon badge removing exterior transparent padding."""
    # Reference icon badge sits inside (145, 136, 878, 887). Crop cleanly to square centered on badge.
    w, h = ref.size
    px = ref.load()
    minx, miny, maxx, maxy = w, h, 0, 0
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a > 60:
                if x < minx:
                    minx = x
                if y < miny:
                    miny = y
                if x > maxx:
                    maxx = x
                if y > maxy:
                    maxy = y
    bw = maxx - minx + 1
    bh = maxy - miny + 1
    side = max(bw, bh)
    cx = (minx + maxx) / 2.0
    cy = (miny + maxy) / 2.0
    left = max(0, int(round(cx - side / 2.0)))
    top = max(0, int(round(cy - side / 2.0)))
    right = min(w, left + side)
    bottom = min(h, top + side)
    cropped = ref.crop((left, top, right, bottom))
    canvas = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    resized = cropped.resize((960, 960), Image.Resampling.LANCZOS)
    canvas.paste(resized, (32, 32), resized)
    return canvas


def extract_foreground_artwork(ref: Image.Image, target_size: int = 432) -> Image.Image:
    """Extract the central emblem + DBS TRADE typography into an adaptive icon safe zone (66/108)."""
    # Interior region containing emblem ("D" + arrow) and "DBS" / "TRADE" text, excluding outer bezel
    # Measured on 1024x1024 reference: content lies roughly inside x:[245..780], y:[210..815]
    interior = ref.crop((235, 200, 789, 825)).convert("RGBA")
    iw, ih = interior.size

    # Softly fade dark navy background pixels near edges so foreground blends cleanly over navy background
    px = interior.load()
    # Compute interior bounding mask where logo/text pixels stand out from dark navy background
    bg_ref = (20, 35, 58)
    alpha_mask = Image.new("L", (iw, ih), 0)
    am = alpha_mask.load()
    edge_margin = 24
    for y in range(ih):
        for x in range(iw):
            r, g, b, a = px[x, y]
            if a < 40:
                am[x, y] = 0
                continue
            dr = r - bg_ref[0]
            dg = g - bg_ref[1]
            db = b - bg_ref[2]
            dist = math.sqrt(dr * dr + dg * dg + db * db)
            if dist > 52:
                val = 255
            elif dist > 26:
                val = int(((dist - 26) / 26.0) * 255)
            else:
                val = 0
            # Soft feather near crop rectangle edges to eliminate any subtle seam
            ex = min(x, iw - 1 - x)
            ey = min(y, ih - 1 - y)
            edge_factor = min(1.0, min(ex, ey) / float(edge_margin))
            am[x, y] = int(val * edge_factor)

    # Slightly dilate & smooth mask to preserve soft outer glow around emblem and typography
    alpha_mask = alpha_mask.filter(ImageFilter.MaxFilter(5))
    alpha_mask = alpha_mask.filter(ImageFilter.GaussianBlur(radius=2.5))

    fg_cut = Image.new("RGBA", (iw, ih), (0, 0, 0, 0))
    fg_cut.paste(interior, (0, 0), alpha_mask)

    # Fit comfortably inside Android Adaptive Icon safe zone (66/108 = 61.1%), use 56/108 for crisp padding
    safe_box = int(round(target_size * (56.0 / 108.0)))
    scale = min(safe_box / iw, safe_box / ih)
    nw = max(1, int(round(iw * scale)))
    nh = max(1, int(round(ih * scale)))
    fg_resized = fg_cut.resize((nw, nh), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))
    ox = (target_size - nw) // 2
    oy = (target_size - nh) // 2
    canvas.paste(fg_resized, (ox, oy), fg_resized)
    return canvas


def make_round_icon(bg: Image.Image, fg: Image.Image, size: int) -> Image.Image:
    """Compose circular legacy launcher icon matching adaptive icon composition."""
    base = bg.resize((size, size), Image.Resampling.LANCZOS)
    # Adaptive icons display central 72/108 = 66.7% circle; crop 72/108 from 108 canvas to fill circle
    fg_full = fg.copy()
    w, h = fg_full.size
    margin = int(round(w * (18.0 / 108.0)))
    fg_crop = fg_full.crop((margin, margin, w - margin, h - margin)).resize(
        (size, size), Image.Resampling.LANCZOS
    )
    composed = Image.alpha_composite(base, fg_crop)
    # Anti-aliased circle mask (4x supersampled)
    mask_hi = Image.new("L", (size * 4, size * 4), 0)
    draw = ImageDraw.Draw(mask_hi)
    draw.ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    mask = mask_hi.resize((size, size), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(composed, (0, 0), mask)
    return out


def main() -> None:
    if not REF_PATH.exists():
        raise FileNotFoundError(f"Reference icon not found: {REF_PATH}")

    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    ref = Image.open(REF_PATH).convert("RGBA")

    # 1. Clean badge & splash artwork
    clean_badge = extract_clean_badge(ref)
    clean_badge.save(EXPORT_DIR / "dbs_trade_icon_clean_1024.png")
    clean_badge.resize((512, 512), Image.Resampling.LANCZOS).save(
        EXPORT_DIR / "dbs_trade_playstore_512.png"
    )

    # Splash drawable (512x512 crisp badge without outer mockup)
    drawable_dir = ANDROID_RES / "drawable"
    drawable_dir.mkdir(parents=True, exist_ok=True)
    clean_badge.resize((512, 512), Image.Resampling.LANCZOS).save(
        drawable_dir / "dbs_trade_splash_logo.png"
    )

    # 2. Adaptive icon master layers (432x432 xxxhdpi)
    bg_432 = make_navy_gradient_bg(432)
    fg_432 = extract_foreground_artwork(ref, 432)
    bg_432.save(EXPORT_DIR / "ic_launcher_background_432.png")
    fg_432.save(EXPORT_DIR / "ic_launcher_foreground_432.png")

    # Preview adaptive compositions (circle + squircle) for visual verification
    preview_circle = make_round_icon(bg_432, fg_432, 256)
    preview_circle.save(EXPORT_DIR / "preview_adaptive_circle_256.png")

    # 3. Export all Android mipmap densities
    for density, size in LEGACY_DENSITIES.items():
        mip_dir = ANDROID_RES / f"mipmap-{density}"
        mip_dir.mkdir(parents=True, exist_ok=True)

        # Legacy square/rounded-square launcher icon
        legacy_sq = clean_badge.resize((size, size), Image.Resampling.LANCZOS)
        legacy_sq.save(mip_dir / "ic_launcher.png")

        # Legacy round launcher icon
        legacy_rd = make_round_icon(bg_432, fg_432, size)
        legacy_rd.save(mip_dir / "ic_launcher_round.png")

        # Adaptive layers per density
        a_size = ADAPTIVE_DENSITIES[density]
        bg_432.resize((a_size, a_size), Image.Resampling.LANCZOS).save(
            mip_dir / "ic_launcher_background.png"
        )
        fg_432.resize((a_size, a_size), Image.Resampling.LANCZOS).save(
            mip_dir / "ic_launcher_foreground.png"
        )

    print("Successfully generated all DBS TRADE Android icon assets.")


if __name__ == "__main__":
    main()
