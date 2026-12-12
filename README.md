---
title: CineDub Myanmar
emoji: 🎬
colorFrom: purple
colorTo: indigo
sdk: gradio
sdk_version: 6.31.0
python_version: "3.12"
app_file: app.py
pinned: false
license: mit
---

# 🎬 CineDub Myanmar

မြန်မာ ရုပ်ရှင် Recap / Dubbing / Subtitle ကိရိယာစုံ — a paid tool for
Myanmar movie recap & dubbing creators.

**Bring your own key:** every user logs in with an account issued by
the admin (`users.json`) and pastes their own Google Gemini API key.
Keys are never logged or stored.

## Features

- **Movie Subtitle** — video → Burmese SRT file + subtitle-burned MP4
- **Recap** — Burmese recap narration script + narrated video
- **Dubbing / Smart Dubbing** — Burmese voice-over, with or without the
  original audio mixed low underneath
- **Split** — cut a video into parts (no key needed)
- **Thumbnail** — 1280×720 thumbnail with title text (no key needed)
- **Voice Clone** — clone your own voice with Gemini Voice Replication
  (uses the same BYO Gemini key; Paid Tier project required for cloning)
- **Myanmar Baydin** — free Mahabote chart from date of birth plus the
  full Baydin tool set: daily/weekly/yearly readings + yadaya, Myanmar
  calendar, Gatha (6) + Paritta (11) with audio + tap counter, day-sign
  quick fortune, compatibility, name check + baby naming, trade
  best-days, lottery numbers + ကံစမ်း draw, dream meanings (56), number
  luck, career, travel, and a 1080×1080 reading card (traditional
  calculation for learning/fun only; no key needed, no paid readings,
  no guarantees)

**Powered by Google Gemini API** — every Gemini call in this app uses a
Gemini Pro model only (text/transcription/narration:
`gemini-3.1-pro-preview`; narration TTS: `gemini-2.5-pro-preview-tts`
with a `gemini-3.8-flash-tts` fallback after its 18 Dec 2026
retirement). Voice Replication uses `gemini-3.8-flash-tts` because
Google's Voices API accepts no other model — there is no Pro TTS for
replicated voices. No other provider is used anywhere.

See `DEPLOY.md` (Burmese) for setup, account management and how buyers
get their free Gemini key.
