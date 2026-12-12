"""Gemini REST API calls for CineDub Myanmar — plain `requests` only.

Bring-your-own-key model: the buyer's API key is passed in per call,
held only in memory for that request, and NEVER logged or stored.
"""
import base64

import requests

BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
# Gemini Pro ONLY (owner's rule). All text / transcription / narration
# calls in this app use the Pro model. The 2.5 Pro/Flash models were
# deprecated by Google on 1 Dec 2026 (2.5 Pro now routes to 3.8 Flash),
# so the live Pro model is gemini-3.1-pro-preview.
TEXT_MODEL = "gemini-3.1-pro-preview"
# Narration TTS: Gemini 3.1 Pro has no TTS variant, so the Pro TTS
# preview is used. It retires on 18 Dec 2026 per Google's deprecation
# notice; TTS_FALLBACK_MODEL (3.8 Flash TTS) keeps narration working
# after that date. See core/voice_clone.py for the Voice Replication
# exception (the Voices API only accepts 3.8 Flash TTS).
TTS_MODEL = "gemini-2.5-pro-preview-tts"
TTS_FALLBACK_MODEL = "gemini-3.8-flash-tts"
TTS_VOICE = "Puck"
TIMEOUT = 300


class GeminiError(Exception):
    pass


def _post(api_key, model, payload):
    if not api_key or not api_key.strip():
        raise GeminiError("API Key မထည့်ရသေးပါ။ Key အပိုင်းမှာ ကိုယ့် Gemini API Key ကို အရင် ထည့်ပေးပါ။")
    url = f"{BASE_URL}/{model}:generateContent"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key.strip(),
    }
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=TIMEOUT)
    except requests.RequestException as e:
        raise GeminiError(f"Gemini API နဲ့ ချိတ်ဆက်လို့ မရပါ: {e.__class__.__name__}")
    if resp.status_code != 200:
        # Do not include the key; only the status + short server message.
        msg = ""
        try:
            msg = resp.json().get("error", {}).get("message", "")[:200]
        except Exception:
            pass
        raise GeminiError(f"Gemini API အမှား (HTTP {resp.status_code}): {msg}")
    return resp.json()


def _extract_text(data):
    try:
        parts = data["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError, TypeError):
        raise GeminiError("Gemini က ပြန်ပို့တဲ့ အဖြေကို ဖတ်လို့ မရပါ။")
    texts = [p["text"] for p in parts if isinstance(p, dict) and "text" in p]
    if not texts:
        raise GeminiError("Gemini က စာသား ပြန်မပို့ပါ။")
    return "".join(texts)


def test_key(api_key):
    """One minimal call to check a buyer's key. Returns (ok, message)."""
    try:
        data = _post(
            api_key,
            TEXT_MODEL,
            {"contents": [{"parts": [{"text": "Reply with the single word: OK"}]}]},
        )
        _extract_text(data)
        return True, "✅ Key အလုပ်လုပ်ပါတယ်။ စတင် အသုံးပြုနိုင်ပါပြီ။"
    except GeminiError as e:
        return False, f"❌ Key မအောင်မြင်ပါ — {e}"


def transcribe_audio_chunk_to_srt(api_key, audio_path, mime_type="audio/mpeg"):
    """Send one audio chunk to Gemini and ask for Burmese SRT only."""
    with open(audio_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    prompt = (
        "You are a professional subtitle translator. Listen to this audio "
        "chunk (part of a movie). Transcribe the speech and translate it "
        "into Burmese (Myanmar language). Output ONLY valid SRT subtitle "
        "format, nothing else — no explanations, no markdown fences. "
        "Timestamps must be relative to the START of this audio chunk "
        "(starting at 00:00:00,000). Keep each subtitle line short "
        "(max ~40 characters), one or two lines per entry, with natural "
        "timing. If there is no speech, output nothing."
    )
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": mime_type, "data": b64}},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.2},
    }
    data = _post(api_key, TEXT_MODEL, payload)
    return _extract_text(data)


def generate_text(api_key, prompt):
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.7},
    }
    data = _post(api_key, TEXT_MODEL, payload)
    return _extract_text(data)


def write_recap_script(api_key, transcript_text):
    """Ask Gemini to write a Burmese recap narration script.

    Returns a list of segment strings (numbered segments of 2-3 sentences).
    """
    prompt = (
        "သင်သည် မြန်မာ ရုပ်ရှင် Recap ပြောပြသူ (narrator) တစ်ဦး ဖြစ်သည်။ "
        "အောက်ပါ ရုပ်ရှင် subtitle စာသားကို အခြေခံပြီး ကြည့်ရှုသူ စိတ်ဝင်စားအောင် "
        "ဒရာမာ ဆန်ဆန်၊ စိတ်လှုပ်ရှားဖွယ် လေသံဖြင့် ပြန်ပြောပြမည့် Recap စကားပြော "
        "script ကို မြန်မာဘာသာဖြင့် ရေးပါ။\n"
        "စည်းကမ်း:\n"
        "- အပိုင်း (segment) တစ်ခုလျှင် စာကြောင်း ၂-၃ ကြောင်းသာ ပါပါစေ\n"
        "- အပိုင်းတိုင်းကို နံပါတ်တပ်ပါ (ဥပမာ: 1. ... နောက်တစ်ကြောင်းတွင် 2. ...)\n"
        "- နံပါတ်နှင့် စာသားမှလွဲ၍ မည်သည့် ရှင်းလင်းချက်၊ ခေါင်းစဉ်မျှ မထည့်ပါနှင့်\n"
        "- ဇာတ်လမ်း အစအဆုံး အတိုင်းအတာ လိုက်နာပါ\n\n"
        f"Subtitle စာသား:\n{transcript_text[:30000]}"
    )
    raw = generate_text(api_key, prompt)
    segments = []
    for line in raw.split("\n"):
        line = line.strip()
        if not line:
            continue
        # strip leading numbering like "1." or "1)"
        import re

        m = re.match(r"^\d+[\.\)]\s*(.*)$", line)
        if m:
            segments.append(m.group(1).strip())
        elif segments:
            segments[-1] += " " + line
        else:
            segments.append(line)
    return [s for s in segments if s]


def tts_segment_pcm(api_key, text):
    """Gemini TTS for one segment. Returns raw PCM bytes
    (16-bit, 24 kHz, mono) as documented for the preview TTS model."""
    payload = {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {"voiceName": TTS_VOICE}
                }
            },
        },
    }
    # Pro TTS first; fall back to 3.8 Flash TTS if the Pro TTS preview
    # is retired / unavailable (it retires on 18 Dec 2026).
    last_error = None
    for model in (TTS_MODEL, TTS_FALLBACK_MODEL):
        try:
            data = _post(api_key, model, payload)
        except GeminiError as e:
            last_error = e
            continue
        try:
            parts = data["candidates"][0]["content"]["parts"]
            for p in parts:
                inline = p.get("inlineData") or p.get("inline_data")
                if inline and "data" in inline:
                    return base64.b64decode(inline["data"])
        except (KeyError, IndexError, TypeError):
            pass
        last_error = GeminiError(
            "TTS အသံ ထုတ်မရပါ (Gemini TTS model က အသံ ပြန်မပို့ပါ)။")
    raise last_error
