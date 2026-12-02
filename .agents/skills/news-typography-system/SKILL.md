---
name: news-typography-system
description: >-
  Typography, font pairing rules, color palettes, and 9:16 Instagram/Reels safe-zone
  standards for ZENNEWS posts. Use this skill whenever designing, rendering, or updating
  any news post, carousel, or Reel template in this workspace.
---

# ZENNEWS Typography & 9:16 Canvas System

All ZENNEWS visual assets are built on a **9:16 vertical canvas** (`1080 × 1920 px`) so every single post can be published directly as a Story, Carousel slide, or automatically converted into an Instagram Reel.

---

## 1. 9:16 Canvas & Reels Safe Zones (`1080 × 1920 px`)

- **Total Canvas**: `1080 × 1920 px` (aspect ratio `9:16`).
- **Top Safe Margin**: `220 px` (keeps mastheads and badges clear of the IG Story/Reels top bar).
- **Bottom Safe Margin**: `340 px` (keeps headlines, credits, and footers clear of the IG Reels caption, audio ticker, and action buttons).
- **Side Safe Margins**: `64 px` left and right (`952 px` active content width).
- **Active Safe Content Box**: `x: 64..1016`, `y: 220..1580` (`952 × 1360 px`).
- **Reel Conversion Rule**: Keep background photos/textures full-bleed (`1080 × 1920 px`) so subtle Ken Burns zoom/pan motion works cleanly without exposing edges, while locking all critical text inside the Active Safe Content Box.

---

## 2. Approved Typeface Library (from `RAW/` Reference)

Use these high-impact display, serif, and sans-serif families (or their closest Google Fonts / system equivalents when rendering in HTML/CSS):

| Font Family | Category | Weights / Styles | Best Used For |
| :--- | :--- | :--- | :--- |
| **Playfair Display** | High-contrast Serif | Regular–Black, Italic | Morning broadsheet headlines, editorial subheads |
| **Emberly** / **Merchant** | Editorial Serif | 9 Weights | Formal mastheads (`ZENNEWS`), feature titles |
| **Meshed Display** / **Moniqa** | Display Serif | 9 Weights | Dramatic regular-news cover headlines |
| **Delight** / **Nohemi** | Geometric Sans | 9 Weights | Modern regular-news titles, clean body & bullets |
| **Humane** / **Morganite** / **Thunder** | Super/Condensed Sans | 9 Weights | High-impact bold cover statements, Reel hooks |
| **Mango Grotesque** / **Oswald** | Condensed Sans | 9 Weights | Punchy news labels, category tags, attributions |
| **Proxima Nova** / **Montserrat** | Clean Sans | Regular–Bold | Subtitles, metadata bars, tweet body text |
| **Lora** | Readable Serif | Regular, Italic | Multi-column broadsheet body copy |
| **Helvetica** / **Open Sans** | Neutral Sans | Regular–Bold | Clean UI-style cards, tweet copy, footers |
| **Autography** | Script Accent | Regular | Subtle editorial callouts (never paired with another script) |

---

## 3. Approved Font Pairings (Use These)

1. **Classic Editorial (Morning Default)**:
   - **Headline**: `Playfair Display` (Bold) or `Emberly`
   - **Subhead / Metadata**: `Montserrat` (Medium/Uppercase) + `Lora` (Italic/Regular for body)
2. **Modern Clean (Best for Regular News)**:
   - **Headline**: `Proxima Nova` / `Nohemi` (Bold/Light contrast)
   - **Body / Accent**: `Lora Regular` or `Open Sans`
3. **Punchy Condensed (Breaking / High-Impact Regular News)**:
   - **Headline**: `Oswald` / `Thunder` / `Morganite` (All-caps condensed)
   - **Accent**: `Autography` (sparingly) or `Montserrat`
4. **Minimalist UI (Best for Tweet Cards)**:
   - **Headline / Card Copy**: `Helvetica` / `Inter` / `Open Sans`
   - **Masthead**: `Playfair Display` (Bold Serif)

### Pairings to AVOID
- **Never** pair **Script + Script** (e.g., *Sloop Script + Petit Formal*) or **Comic Sans + Papyrus**.
- **Never** pair **Monospaced + Serif** (e.g., *Courier + Ovo Regular*).
- **Never** mix more than **2 font families** (plus at most 1 masthead brand font) on a single 9:16 frame.

---

## 3B. Mandatory 10 Typography Rules (from `RAW/.../test rules.jpeg`)

1. **Hierarchy**: Maintain clear visual order (`Main Heading -> Subheading -> Section Title -> Body Text -> Footer`).
2. **Contrast**: Pair `BOLD vs. light`, `LARGE vs. small`, `Serif vs. Sans-serif`, and `UPPERCASE vs. lowercase`.
3. **Alignment**: Keep body copy **left-aligned** (`text-align: left`) for effortless screen reading; use centered/right alignment sparingly for headings.
4. **Readability**: Generous font sizes (`26–34 px` minimum for carousel body text on `1080×1920`), comfortable line lengths, and `1.38–1.46` line-height.
5. **Font Pairing**: Stick to proven pairs (`Playfair Display + Montserrat`, `Lora + Open Sans`, `Oswald + Inter`, `Poppins + Lato`, plus `Noto Sans Devanagari` for Hindi).
6. **Whitespace**: Preserve clean breathing room between text, images, and edges—never crowded.
7. **Consistency**: Keep font families, weights, accent colors, and margins uniform across all slides of a carousel.
8. **Limit Font Styles**: Max **2 font families** (with 2–3 weights) per template/carousel.
9. **Color Contrast**: Always enforce accessible, high-contrast ink (`#111111` on light `#F7F7F6`/`#FAFAFA`, `#FFFFFF`/`#FFD400` on dark).
10. **Purpose & Tone**: Match typeface to story tone (Formal Newspaper -> Serif; Modern Magazine Style 1 -> Geometric Sans; Punchy Editorial Style 2 -> Condensed Bold + Clean Sans).

---

## 4. Color System

- **Morning Formal (Broadsheet)**:
  - Paper Canvas: `#F8F6F1` (warm off-white newsprint) or `#FFFFFF`
  - Ink Black: `#111111`
  - Muted Rule / Meta: `#4A4A4A` / `#D4D0C8`
  - Optional Accent (Capetown variant): Burnt Terracotta `#C0520A`
- **Regular News (Dynamic)**:
  - Neutral Base: `#F5F5F5` (clean studio off-white) with `#1A1A1A` dark text
  - Dynamic Category Accents (rotate per topic):
    - Tech / Economy / Spotlight: `#FFD400` (Vibrant Yellow)
    - Politics / Urgent: `#C81E1E` (Crimson Red)
    - Global / Science: `#1D4ED8` (Cobalt Blue)
    - Environment / Health: `#15803D` (Emerald Green)
- **Tweet Card**:
  - Background: Grayscale/desaturated portrait with soft light-grey gradient fade (`rgba(240, 240, 242, 0.88)` to `rgba(225, 225, 228, 0.45)`)
  - Card Surface: `#FFFFFF` or `#F4F4F5` with subtle shadow
  - Brand Accent: `#B01C1C` (Crimson Red) or `#111111`
