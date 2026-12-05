---
name: test-at-every-junction
description: Always run a real end-to-end or integration test at every major implementation junction before moving ahead to the next module or phase.
---

# Test at Every Junction

Before moving from one major module, phase, or integration point to the next:

1. **Compile / Syntax Check**: Run `python3 -m py_compile` (or `tsc --noEmit` for TypeScript) on all modified files.
2. **Real Integration / Live Test**: Do not rely only on mocked unit tests when external tools (FFmpeg, `yt-dlp`, Supabase, RSS feeds, Instagram Graph API) are involved. Run a real test against the actual tool or endpoint (e.g., downloading a real clip, rendering a real 9:16 MP4, querying the live Supabase table) to prove it works in this environment, not just on paper.
3. **Fix Before Advancing**: If the live test fails (e.g., 429 rate-limit, missing binary, broken selector), fix it and re-test until it passes before starting the next phase.
