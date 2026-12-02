---
name: morning-news-template
description: >-
  Fixed formal morning broadsheet newspaper template (ZENNEWS style) in 9:16
  (1080x1920) for single posts and automatic Reels conversion. Use this skill
  when generating or designing morning news posts.
---

# Morning News Template (`ZENNEWS` Broadsheet)

Based on the **CITY NEWS** broadsheet layout in `RAW/tamplete in which i want news to appere/Morinig news single tampleat/WhatsApp Image 2026-12-02 at 01.08.12 (2).jpeg`, adapted to **9:16 (`1080 × 1920 px`)** with a fixed formal morning identity and flexible image positioning.

---

## 1. Visual Identity & Rules

- **Tone**: Fixed, formal, authoritative morning newspaper.
- **Masthead**: Replace `"CITY NEWS"` with **`ZENNEWS`** (or configured brand title) in bold, wide-tracked Serif uppercase.
- **Ratio**: `1080 × 1920 px` (9:16), Reel-ready.
- **Palette**:
  - Background: `#F8F6F1` (clean warm newsprint) or `#FFFFFF`
  - Primary Ink: `#111111`
  - Hairline Dividers: `#111111` (double top rule `4px + 2px`, section rules `1.5px`)
  - Secondary Meta Text: `#3F3F46`

---

## 2. Typography (High-Readability EN & HI Sizes)

- **Masthead (`ZENNEWS`)**: `Playfair Display` or `Emberly` Bold, Uppercase, `100–108 px`, tight leading, generous letter-spacing (`0.08em`).
- **Date & Metadata Bar**: `Lora` or `Montserrat` Regular, `21–23 px`, separated by `•` bullets (e.g., `02 DECEMBER, 2026  •  @zennews.daily  •  MORNING EDITION`).
- **Lead Story Headline**: `Playfair Display` Bold (`56–62 px` EN) / `Noto Sans Devanagari` ExtraBold (`50–56 px` HI), line-height `1.08–1.18`.
- **Italic Subheadline**: `Lora` Italic (`27–30 px` EN) / `Noto Sans Devanagari` SemiBold (`25–28 px` HI), color `#27272A`.
- **Body Copy**: `Lora` Regular (`24–26 px` EN) / `Noto Sans Devanagari` Regular (`23–25 px` HI), line-height `1.44`, clean left/justified columns.
- **Second Story Headline**: `44–48 px` EN / `40–44 px` HI.
- **Bottom Strip (1/3 International 1-Liner + 2/3 Shayari)**: Title `18–20 px`, body `22–24 px` in both EN & HI.
- **Page / Edition Tag**: `Montserrat` SemiBold, `19 px`, bottom-right (`Morning Brief • Page 01`).

---

## 3. 9:16 Layout Structure (`1080 × 1920 px`)

```text
+------------------------------------------+  y = 0
|         [Top IG Safe Zone: 220px]        |
+------------------------------------------+  y = 220
|  ======================================  |  Double black top rule
|                ZENNEWS                   |  Bold Serif Masthead
|  --------------------------------------  |
|  Date  •  @zennews  •  Morning Edition   |  Metadata bar
|  --------------------------------------  |
|                                          |
|  LEAD STORY HEADLINE      +-----------+  |  Flexible Image Slot:
|  Italic Subheadline       |  Story    |  |  - Right-side inset
|                           |  Photo    |  |  - Left-side inset
|  Concise 2-3 sentence     +-----------+  |  - Full-width banner
|  lead summary...                         |
|  --------------------------------------  |  Section Divider
|  SECOND BRIEF HEADLINE                   |
|  Short subheadline                       |
|  +----------+  Col 1 text... Col 2 text..|  Bottom-left 2nd photo
|  | Photo 2  |  ...                       |  + 1-2 columns of text
|  | (bottom  |                            |  alongside it
|  |  left)   |                            |
|  +----------+                            |
|  --------------------------------------  |  Bottom Broadsheet Strip (1fr : 2fr):
|  INT'L 1-LINE  |  FAMOUS SHAYARI (2/3)  |  1/3 top world news 1-liner,
|                              Page 01     |  2/3 famous Indian Shayari
+------------------------------------------+  y = 1580
|       [Bottom IG Safe Zone: 340px]       |  (Clean newsprint bg
|     (Safe for Reels captions/UI)         |   or subtle footer)
+------------------------------------------+  y = 1920
```

---

## 4. Flexible Image Positioning Rules

The image position is **not locked to one spot**—choose the layout variant that best fits the story's photo orientation:
1. **Top-Right Split (Default)**: Headline + subhead on left (`54%` width), square/portrait photo on right (`42%` width).
2. **Full-Width Editorial Banner**: Full-width (`952 px`) horizontal photo directly below the metadata bar, with headline + 2-column summary underneath.
3. **Left-Inset + Multi-Column**: Small vertical/square photo on the left or right of the second story, wrapped cleanly alongside 2 columns of text.
4. **Photo Treatment**: Natural editorial color or high-contrast B&W (`grayscale(100%) contrast(1.08)`) with crisp `0px` or `2px` sharp corners—no rounded bubbles.

---

## 5. Carousel & Reel Adaptation

- **Single Post -> Reel**: Render the 9:16 PNG, then animate with a subtle `1.00 -> 1.04` slow zoom or gentle vertical newsprint reveal + ambient news bed audio.
- **Morning Carousel (Optional)**: Slide 1 uses the full `ZENNEWS` masthead + Lead Story; Slides 2+ keep a compact `ZENNEWS • MORNING BRIEF` top bar and expand each story with larger photos.
