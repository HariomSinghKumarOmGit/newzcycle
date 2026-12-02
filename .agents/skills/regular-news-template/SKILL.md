---
name: regular-news-template
description: >-
  Dynamic later-in-the-day regular news template in 9:16 (1080x1920) for
  single posts (Reel-ready) and 2-3 day carousels. Uses varied typography
  mixtures and bold graphic accents from the RAW design references.
---

# Regular News Template (Dynamic Editorial / Graphic)

Based on the **COLOR PSYCHOLOGY** and **YELLOW** templates in `RAW/tamplete in which i want news to appere/regular news tampleat/`, adapted to **9:16 (`1080 × 1920 px`)**. Used for regular news updates throughout the day—primarily as **single 9:16 posts** (auto-convertible to Reels) and **every 2–3 days as a multi-slide 9:16 carousel**.

---

## 1. Visual Identity & Rules

- **Tone**: Modern, punchy, scroll-stopping graphic design—unlike the fixed formal morning newspaper, regular posts **vary their typography mixtures and accent colors**.
- **Ratio**: `1080 × 1920 px` (9:16).
- **Canvas Background**: Clean studio off-white `#F5F5F5` (or crisp `#FFFFFF`) with high-contrast `#18181B` typography.
- **Graphic Signatures**:
  - Bold geometric accent shape behind the subject (e.g., large circle `#FFD400`, pill, or diagonal block).
  - Minimalist hand-drawn/vector accent line (e.g., thin black loop or arrow) for editorial flair.
  - Subject/object cutout overlapping the accent shape or bleeding in from the left/bottom edge with a soft drop shadow.

---

## 2. Typography Mixtures (Rotate Across Posts — Larger Mobile Sizes)

Pick one of these approved mixtures from `news-typography-system` per post so the feed feels dynamic and effortless to read in both **English** and **Hindi**:

1. **Weight-Contrast Geometric (Default — "Color Psychology" style)**:
   - Line 1 (Keyword): `Nohemi` / `Montserrat` **ExtraBold** (`104–116 px` EN / `98–108 px` HI, uppercase)
   - Line 2–3 (Topic): `Nohemi` / `Montserrat` **Light/SemiBold** (`76–84 px` EN / `72–78 px` HI)
   - Bottom News Headline: **ExtraBold `48–52 px` EN / `46–50 px` HI**
   - Bottom Detail Copy: **Medium `29–32 px` EN / `28–31 px` HI**
   - Category Tag: `Oswald` / `Noto Sans Devanagari` Bold (`28 px`)
2. **Super-Condensed Impact**:
   - Headline: `Thunder` / `Morganite` / `Oswald` **Bold** (`112–128 px`, uppercase, tight leading `0.95`)
   - Bottom News Headline & Bullets: `Proxima Nova` / `Open Sans` / `Noto Sans Devanagari` (`46–50 px` head, `30 px` detail)
3. **Editorial Serif + Clean Sans**:
   - Headline: `Meshed Display` / `Moniqa` / `Playfair Display` (`90–102 px`)
   - Body / Key Points: `Montserrat` / `Noto Sans Devanagari` (`46–48 px` head, `29–31 px` detail)

---

## 3. 9:16 Layouts (Single Post & Carousel)

### Mode A: Single Post (Default — Reel-Ready)
```text
+------------------------------------------+  y = 0
|         [Top IG Safe Zone: 220px]        |
+------------------------------------------+  y = 220
|  (subtle loop)    BIG BOLD               |  Top-right / Top-center
|                   HEADLINE               |  2-3 line stacked title
|                   SUB-LINE               |
|                                          |
|   +-------------------+  +------------+  |  2-Image Dynamic Collage
|   |  Primary Photo    |  | Secondary  |  |  overlapping bold color
|   |  (main story)     |  | Inset Img  |  |  circle/shape behind it
|   +-------------------+  +------------+  |
|  [CATEGORY PILL]                         |
|  LARGE, EASY-TO-READ BOTTOM NEWS         |  42-46px bold takeaway
|  HEADLINE / SUMMARY (2-3 lines)          |  filling lower space
|  @zennews                                |
+------------------------------------------+  y = 1580
|       [Bottom IG Safe Zone: 340px]       |
+------------------------------------------+  y = 1920
```

### Mode B: Carousel (Every 2–3 Days)
- **Slide 1 (Cover)**: Uses Mode A above with a clear `Swipe →` indicator at bottom-right of the safe zone (`y ≈ 1500`).
- **Slides 2–N (Detail Slides — "YELLOW" style)**:
  - Top-right/center **Large Colored Uppercase Header** (`96 px`, matching the post's accent color, e.g., `#EAB308`, `#DC2626`, `#2563EB`).
  - **Left-edge cutout / vertical photo** bleeding in from `x = 0` with a soft drop shadow.
  - **Right-aligned clean sans-serif bullet list** or 3–4 short takeaway lines (`34–40 px`, generous line spacing `1.6`).
  - Bottom brand bar + `>` arrow on intermediate slides.

---

## 4. Single Post -> Reel Conversion

- Keep the background `#F5F5F5` static or subtly textured.
- Animate the **accent circle** (scale `0.85 -> 1.0`) and **subject cutout** (gentle slide-in / float) with staggered text reveal for a native motion-graphic Reel.
