---
name: carousel-news-template
description: >-
  Complete 9:16 (1080x1920) magazine-spread multi-slide carousel and breaking spotlight
  template system for ZENNEWS, supporting the exact 6-slide ordered Style 1 (Travel-Guide
  Minimalist) and 6-slide ordered Style 2 (Yellow-Framed B&W Editorial) sequences from RAW.
  Use whenever building multi-slide carousels or magazine explainers in English or Hindi.
---

# Magazine-Style Carousel Templates (`Style 1` & `Style 2` — 9:16 ZENNEWS)

Built directly from the ordered `1.jpeg`..`6.jpeg` sequences in `RAW/tamplete in which i want news to appere/carousel tampleats/1 style/` and `2 style/`, strictly following the **10 Typography Rules** in `RAW/tamplete in which i want news to appere/test rules.jpeg`.

---

## Style 1: Clean Gallery Magazine (`1 style` — Exact Order 1 → 6)

- **Palette & Fonts**: Crisp gallery white `#FAFAFA`, `#111111` ink, `#A1A1AA` muted numerals; `Montserrat` (Bold/Light contrast) + `Inter` / `Noto Sans Devanagari` (left-aligned body `26–30 px`).
- **Ordered 6-Slide Sequence**:
  1. `style1_p1` (**1.jpeg**): Small bold eyebrow over hairline + wide-tracked large title (`STORIES`), top-right hero photo, bottom-left inset photo + caption beside readable body copy (`P/01`).
  2. `style1_p2` (**2.jpeg**): Top-left banner photo with 2 overlapping thumbnail frames, giant thin `02` numeral at top-right, 2 concise story paragraphs, vertical side note, and bold stat callout (`96/100 IMPACT`) between hairlines (`P/02`).
  3. `style1_p3` (**3.jpeg**): Left column clean stacked title + circular portrait badge straddling a soft `#F1F5F9` bordered context card; right half (`48%`) full-height vertical photo (`P/03`).
  4. `style1_p4` (**4.jpeg**): Left half (`48%`) full-height vertical photo; right half giant `03` + subtitle, crisp editorial breakdown, and bottom-right landscape photo (`P/04`).
  5. `style1_p5` (**5.jpeg**): Top-right wide photo, middle **`1  2  3` numbered columns** with large light numerals above bold takeaways, and bottom circular inset + summary bar (`P/05`).
  6. `style1_p6` (**6.jpeg**): Left tall photo above giant `04 / 06` closing label; right top inset photo + final context + oversized **`“`** pull-quote / debate CTA (`P/06`).

---

## Style 2: Yellow-Framed B&W Editorial (`2 style` — Exact Order 1 → 6)

- **Palette & Fonts**: Crisp light paper `#F7F7F6`, high-contrast B&W grayscale photos, bold golden yellow **`#E6CE19`** frames/accents, `#111111` ink; `Oswald` (condensed underlined headers) + `Inter` / `Noto Sans Devanagari` (left-aligned body `27–32 px`).
- **Ordered 6-Slide Sequence**:
  1. `style2_p1` (**1.jpeg**): Top-right **underlined stacked condensed headline**, deck summary, mid-left small B&W inset portrait beside body copy, and **2 B&W photos side-by-side** across bottom (`01` yellow square).
  2. `style2_p2` (**2.jpeg**): Left column narrative + **thick yellow-framed B&W portrait** at bottom-left; right column **yellow-bordered pull-quote box** at top-right + readable body copy below (`02` yellow square).
  3. `style2_p3` (**3.jpeg**): Top **yellow-highlighted underlined condensed headline**, clean multi-paragraph analysis, bottom-left B&W portrait, and **yellow-bordered vertical photo docked at the right edge** (`03` yellow square).
  4. `style2_p4` (**4.jpeg**): Large **yellow-framed B&W close-up** on left, clean right column text above, and an **overlapping yellow-bordered white pull-quote box** spanning the lower-right (`04` yellow square).
  5. `style2_p5` (**5.jpeg**): Large **yellow-framed B&W photo** with a **translucent yellow vertical overlay strip** on its right edge holding text, plus a **yellow-bordered quote card** at bottom-right (`05` yellow square).
  6. `style2_p6` (**6.jpeg**): Left stacked B&W photos; right **solid yellow header band** behind an **underlined condensed closing headline** + crisp final takeaway & debate CTA (`06` yellow square).

---

## Usage

- **Style 1 Carousel (6 slides)**: `python3 worker/pipeline.py --lang all --carousel --carousel-style style1 --no-publish`
- **Style 2 Carousel (6 slides)**: `python3 worker/pipeline.py --lang all --carousel --carousel-style style2 --no-publish`
- Also includes `magazine` (5-page *Ceramica + Stampo + Travel*) and `classic` carousel styles, plus `breaking_spotlight`.
