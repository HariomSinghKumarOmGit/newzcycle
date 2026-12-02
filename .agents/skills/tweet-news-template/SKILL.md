---
name: tweet-news-template
description: >-
  Clean, minimal 9:16 (1080x1920) tweet/quote news template featuring a simple
  tweet card over the subject's portrait with a soft grey/light-shade fade.
  Use this skill when turning a tweet, X post, or public statement into an IG post or Reel.
---

# Tweet News Template (Minimal Portrait + Card)

Inspired by `RAW/tamplete in which i want news to appere/tweet.jpeg`, refined to be **simpler, cleaner, and more modern** on a **9:16 (`1080 × 1920 px`)** canvas.

---

## 1. Visual Identity & Rules

- **Tone**: Clean, high-credibility, uncluttered. Let the person's portrait and the exact quote/tweet speak for themselves.
- **Ratio**: `1080 × 1920 px` (9:16), Reel-ready.
- **Background Portrait Treatment**:
  - Full-bleed photo of the person who tweeted (or the subject of the statement) in the upper/middle background.
  - Desaturated / soft grayscale (`grayscale(100%)` or `saturate(15%)`) with **no harsh contrast**.
  - Apply a **soft grey / light-shade gradient fade** over the lower half and edges (e.g., `linear-gradient(180deg, rgba(242,242,245,0.12) 0%, rgba(235,235,238,0.65) 55%, rgba(228,228,232,0.96) 100%)`) so the tweet card sits cleanly without visual noise.

---

## 2. Typography (High-Readability EN & HI)

- **Brand Mark (Top-Right)**:
  - `ZEN` (small sans/serif, `22 px`) over `NEWS` (`Playfair Display` Bold, `52 px`) with a crisp `5 px` accent underline (`#B01C1C` crimson or `#18181B` charcoal).
- **Tweet / Quote Body**:
  - `Helvetica` / `Inter` / `Noto Sans Devanagari` Regular, **`42–46 px` EN / `40–44 px` HI**, line-height `1.44`, color `#18181B`. Keep to `18–45 words` for instant readability.
- **Author Name**:
  - `Oswald` / `Noto Sans Devanagari` Bold Uppercase, **`36–38 px`**, color `#B01C1C` (or `#111111`).
- **Handle / Role**:
  - `Open Sans` / `Noto Sans Devanagari` Medium, **`26–28 px`**, color `#52525B` (e.g., `@handle  •  Role / Title`).

---

## 3. 9:16 Layout Structure (`1080 × 1920 px`)

```text
+------------------------------------------+  y = 0
|         [Top IG Safe Zone: 220px]        |
+------------------------------------------+  y = 220
|                                 ZENNEWS  |  Top-right brand mark
|                                 -------  |  with thin red underline
|                                          |
|        (Soft Greyscale Portrait          |  Subject's face framed
|         of the Person Tweeting,          |  clearly in upper-mid
|         fading into light grey shade)    |  region (y = 280..950)
|                                          |
|      +----------------------------+      |  y ≈ 920..1500
|      |                     ====== |      |  Top-right accent bar
|      |  "Clean, concise tweet or  |      |  Simple off-white card
|      |   statement text goes      |      |  (#FFFFFF / #F4F4F5)
|      |   here with generous       |      |  with soft shadow
|      |   whitespace."             |      |
|      |                            |      |
|      |  AUTHOR NAME  @handle      |      |
|      +----------------------------+      |
|                                          |
+------------------------------------------+  y = 1580
|       [Bottom IG Safe Zone: 340px]       |  (Soft light-grey fade
|                                          |   continues cleanly)
+------------------------------------------+  y = 1920
```

---

## 4. Card Styling & Reel Conversion

- **Card**: `880–940 px` wide, centered or slightly right-offset, `padding: 52px 48px`, `background: rgba(255, 255, 255, 0.94)`, `border-radius: 12px` (or sharp `2px` editorial corners), subtle drop shadow `0 20px 50px rgba(0, 0, 0, 0.08)`, and a `8px` crimson top-right accent bar (`width: 45%`).
- **Optional X/Twitter Cue**: Keep it minimal—a small verified dot or `@handle` next to the author name; avoid cluttered like/retweet counters.
- **Single Post -> Reel**: Slow zoom (`1.00 -> 1.03`) on the background portrait while the tweet card fades/slides up `18px` into place.
