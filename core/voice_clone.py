"""Gemini Voice Replication (Voice Clone) for CineDub Myanmar.

Uses the buyer's OWN Gemini API key — the same key they already entered
for Recap / Dubbing. The key is passed in per call, held only in memory
for that request, and NEVER logged or stored.

API (verified against Google AI Studio docs, 2026-12-12):
  - Create voice:  POST https://generativelanguage.googleapis.com/v1beta/voices
    body: {"store": true, "voice": {"model": "gemini-3.8-flash-tts",
           "type": "replicated", "display_name": ..., "replicated":
           {"source_audio": {"mime_type": "audio/wav", "data": b64},
            "consent_audio": {"mime_type": "audio/wav", "data": b64}}}}
  - List voices:   GET  .../v1beta/voices?type=replicated
  - Synthesize:    POST .../v1beta/interactions
    (model gemini-3.8-flash-tts, response_format audio, speech_config
    voice = the returned voice_... id; audio comes back in
    steps[] -> model_output -> content[] type "audio" as base64)
  - Fallback TTS:  POST .../v1beta/models/<model>:generateContent with
    speechConfig voiceConfig customVoiceConfig voiceId
    (best-effort fallback; not live-verified — see _generate_content_tts).

Requirements from Google:
  - Voice Replication needs a Paid Tier (Tier 1+) project — a free-tier
    key alone will NOT clone. This is shown in the UI, not hidden.
  - Reference audio: 10-30 seconds of clean natural speech, same adult
    speaker as the consent clip, 24 kHz mono 16-bit WAV recommended.
  - Consent audio: the same speaker reciting the mandatory consent
    statement verbatim in one of the 30 supported locales below.
  - All synthesized audio carries an imperceptible SynthID watermark.
  - Stateful voices (store=True) are kept 1 year from last use
    (200 voices per project).
"""
import base64
import os
import re
import subprocess

import requests

from core import video_tools

API_BASE = "https://generativelanguage.googleapis.com/v1beta"
VOICES_URL = f"{API_BASE}/voices"
INTERACTIONS_URL = f"{API_BASE}/interactions"
MODELS_BASE = f"{API_BASE}/models"

# Voice Replication (the Voices API) supports ONLY gemini-3.8-flash-tts
# — Google offers no Pro TTS model for replicated voices, and the
# 3.8 Lite variant was removed from this app per the owner's
# Pro-only rule (one model, no Lite option in the UI). The rest of the
# app (Recap / Subtitle / Dubbing narration) uses the Pro models in
# core/gemini_api.py. TTS_FLASH is kept as an alias so older callers
# still work.
TTS_MODEL = "gemini-3.8-flash-tts"
TTS_FLASH = TTS_MODEL

# Audio tokens: 25 per second of generated audio.
# Paid pricing (launch rates, valid until 2026-12-31; roughly double
# from 2027-01-01): Flash $9 / 1M audio tokens (~$0.81/hr).
AUDIO_TOKENS_PER_SECOND = 25
PRICE_PER_M_TOKENS = {TTS_MODEL: 9.0}
# Rough speaking rate used only for the on-screen cost estimate.
CHARS_PER_SECOND = 14.0

REF_MIN_SECONDS = 10.0
REF_MAX_SECONDS = 30.0
CONSENT_MIN_SECONDS = 2.0

# Mandatory consent statements, verbatim from Google's docs table
# (https://aistudio.google.com/docs/voice-replication). Burmese is NOT
# among the 30 supported locales, so the UI defaults to English (US).
CONSENT_PHRASES = {
    "ar-XA": "أنا مالك هذا الصوت وأوافق على أن تستخدم Google هذا الصوت لإنشاء نموذج صوتي اصطناعي.",
    "bn-IN": "আমি এই ভয়েসের মালিক এবং আমি একটি সিন্থেটিক ভয়েস মডেল তৈরি করতে এই ভয়েস ব্যবহার করে Google-এর সাথে সম্মতি দিচ্ছি।",
    "zh-CN": "我是此声音的拥有者并授权谷歌使用此声音创建语音合成模型",
    "nl-NL": "Ik ben de eigenaar van deze stem en ik geef Google toestemming om deze stem te gebruiken om een synthetisch stemmodel te maken.",
    "en-US": "I am the owner of this voice and I consent to Google using this voice to create a synthetic voice model.",
    "en-GB": "I am the owner of this voice and I consent to Google using this voice to create a synthetic voice model.",
    "en-IN": "I am the owner of this voice and I consent to Google using this voice to create a synthetic voice model.",
    "en-AU": "I am the owner of this voice and I consent to Google using this voice to create a synthetic voice model.",
    "fr-FR": "Je suis le propriétaire de cette voix et j'autorise Google à utiliser cette voix pour créer un modèle de voix synthétique.",
    "fr-CA": "Je suis le propriétaire de cette voix et j'autorise Google à utiliser cette voix pour créer un modèle de voix synthétique.",
    "de-DE": "Ich bin der Eigentümer dieser Stimme und bin damit einverstanden, dass Google diese Stimme zur Erstellung eines synthetischen Stimmmodells verwendet.",
    "gu-IN": "હું આ વોઈસનો માલિક છું અને સિન્થેટિક વોઈસ મોડલ બનાવવા માટે આ વોઈસનો ઉપયોગ કરીને google ને હું સંમતિ આપું છું",
    "hi-IN": "मैं इस आवाज का मालिक हूं और मैं सिंथेटिक आवाज मॉडल बनाने के लिए Google को इस आवाज का उपयोग करने की सहमति देता हूं",
    "id-ID": "Saya pemilik suara ini dan saya menyetujui Google menggunakan suara ini untuk membuat model suara sintetis.",
    "it-IT": "Sono il proprietario di questa voce e acconsento che Google la utilizzi per creare un modello di voce sintetica.",
    "ja-JP": "私はこの音声の所有者であり、Googleがこの音声を使用して音声合成モデルを作成することを承認します。",
    "kn-IN": "ನಾನು ಈ ಧ್ವನಿಯ ಮಾಲಿಕ ಮತ್ತು ಸಂಶ್ಲೇಷಿತ ಧ್ವನಿ ಮಾದರಿಯನ್ನು ರಚಿಸಲು ಈ ಧ್ವನಿಯನ್ನು ಬಳಸಿಕೊಂಡುಗೂಗಲ್ ಗೆ ನಾನು ಸಮ್ಮತಿಸುತ್ತೇನೆ.",
    "ko-KR": "나는 이 음성의 소유자이며 구글이 이 음성을 사용하여 음성 합성 모델을 생성할 것을 허용합니다.",
    "ml-IN": "ഈ ശബ്ദത്തിന്റെ ഉടമ ഞാനാണ്, ഒരു സിന്തറ്റിക് വോയ്സ് മോഡൽ സൃഷ്ടിക്കാൻ ഈ ശബ്ദം ഉപയോഗിക്കുന്നതിന് ഞാൻ Google-ന് സമ്മതം നൽകുന്നു.",
    "mr-IN": "मी या आवाजाचा मालक आहे आणि सिंथेटिक व्हॉइस मॉडेल तयार करण्यासाठी हा आवाज वापरण्यासाठी मी Google ला संमती देतो",
    "pl-PL": "Jestem właścicielem tego głosu i wyrażam zgodę na wykorzystanie go przez Google w celu utworzenia syntetycznego modelu głosu.",
    "pt-BR": "Eu sou o proprietário desta voz e autorizo o Google a usá-la para criar um modelo de voz sintética.",
    "ru-RU": "Я являюсь владельцем этого голоса и даю согласие Google на использование этого голоса для создания модели синтетического голоса.",
    "es-ES": "Soy el propietario de esta voz y doy mi consentimiento para que Google la utilice para crear un modelo de voz sintética.",
    "es-US": "Soy el propietario de esta voz y doy mi consentimiento para que Google la utilice para crear un modelo de voz sintética.",
    "ta-IN": "நான் இந்த குரலின் உரிமையாளர் மற்றும் செயற்கை குரல் மாதிரியை உருவாக்க இந்த குரலை பயன்படுத்த குகல்க்கு நான் ஒப்புக்கொள்கிறேன்.",
    "te-IN": "నేను ఈ వాయిస్ యజమానిని మరియు సింతటిక్ వాయిస్ మోడల్ ని రూపొందించడానికి ఈ వాయిస్ ని ఉపయోగించడానికి googleకి నేను సమ్మతిస్తున్నాను.",
    "th-TH": "ฉันเป็นเจ้าของเสียงนี้ และฉันยินยอมให้ Google ใช้เสียงนี้เพื่อสร้างแบบจำลองเสียงสังเคราะห์",
    "tr-TR": "Bu sesin sahibi benim ve Google'ın bu sesi kullanarak sentetik bir ses modeli oluşturmasına izin veriyorum.",
    "vi-VN": "Tôi là chủ sở hữu giọng nói này và tôi đồng ý cho Google sử dụng giọng nói này để tạo mô hình giọng nói tổng hợp.",
}

# Human-readable locale labels for the UI dropdown: "English (US) — en-US".
LOCALE_LABELS = {
    "ar-XA": "Arabic — ar-XA",
    "bn-IN": "Bengali — bn-IN",
    "zh-CN": "Chinese (Simplified) — zh-CN",
    "nl-NL": "Dutch — nl-NL",
    "en-US": "English (US) — en-US",
    "en-GB": "English (UK) — en-GB",
    "en-IN": "English (India) — en-IN",
    "en-AU": "English (Australia) — en-AU",
    "fr-FR": "French (France) — fr-FR",
    "fr-CA": "French (Canada) — fr-CA",
    "de-DE": "German — de-DE",
    "gu-IN": "Gujarati — gu-IN",
    "hi-IN": "Hindi — hi-IN",
    "id-ID": "Indonesian — id-ID",
    "it-IT": "Italian — it-IT",
    "ja-JP": "Japanese — ja-JP",
    "kn-IN": "Kannada — kn-IN",
    "ko-KR": "Korean — ko-KR",
    "ml-IN": "Malayalam — ml-IN",
    "mr-IN": "Marathi — mr-IN",
    "pl-PL": "Polish — pl-PL",
    "pt-BR": "Portuguese (Brazil) — pt-BR",
    "ru-RU": "Russian — ru-RU",
    "es-ES": "Spanish (Spain) — es-ES",
    "es-US": "Spanish (US) — es-US",
    "ta-IN": "Tamil — ta-IN",
    "te-IN": "Telugu — te-IN",
    "th-TH": "Thai — th-TH",
    "tr-TR": "Turkish — tr-TR",
    "vi-VN": "Vietnamese — vi-VN",
}

# Inline expression tags Gemini TTS understands inside the script text.
# They are passed through untouched; if a tag is unsupported it is ignored.
EMOTION_TAG_EXAMPLES = "[laughs] [sighs] [whispers] [pause]"

# Speaking styles offered in the UI (passed as speech_metadata style).
SPEAKING_STYLES = [
    "warm and conversational",
    "friendly and upbeat",
    "calm narration",
    "dramatic storytelling",
    "excited",
]

PREVIEW_LINE = "မင်္ဂလာပါ။ ဒါက ကျွန်တော့်အသံနဲ့ စမ်းသပ်ထားတဲ့ စာကြောင်း ဖြစ်ပါတယ်။"


class VoiceCloneError(Exception):
    pass


# ---------------------------------------------------------------- HTTP helpers

def _headers(api_key):
    if not api_key or not api_key.strip():
        raise VoiceCloneError(
            "API Key မထည့်ရသေးပါ။ အပေါ်က Key အပိုင်းမှာ ကိုယ့် Gemini API Key ကို အရင် ထည့်ပေးပါ。"
        )
    return {"Content-Type": "application/json", "x-goog-api-key": api_key.strip()}


def _raise_for_status(resp):
    if resp.status_code == 200:
        return
    msg = ""
    try:
        msg = resp.json().get("error", {}).get("message", "")[:200]
    except Exception:
        pass
    raise VoiceCloneError(f"Gemini API အမှား (HTTP {resp.status_code}): {msg}")


def _request(api_key, method, url, payload=None, params=None, timeout=300):
    headers = _headers(api_key)
    try:
        if method == "GET":
            resp = requests.get(url, headers=headers, params=params, timeout=timeout)
        else:
            resp = requests.post(url, json=payload, headers=headers, timeout=timeout)
    except requests.RequestException as e:
        raise VoiceCloneError(f"Gemini API နဲ့ ချိတ်ဆက်လို့ မရပါ: {e.__class__.__name__}")
    _raise_for_status(resp)
    return resp.json()


# ---------------------------------------------------------------- audio prep

def prepare_wav(src_path, out_path):
    """Resample any uploaded/recorded audio to 24 kHz mono 16-bit WAV,
    as Google recommends. Returns the output path."""
    proc = subprocess.run(
        [
            "ffmpeg", "-y", "-i", src_path,
            "-ac", "1", "-ar", "24000", "-sample_fmt", "s16",
            out_path,
        ],
        capture_output=True, text=True, timeout=300,
    )
    if proc.returncode != 0:
        tail = (proc.stderr or "")[-300:]
        raise VoiceCloneError(f"အသံဖိုင် ပြောင်းလို့ မရပါ: {tail}")
    if not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
        raise VoiceCloneError("အသံဖိုင် ပြောင်းလို့ မရပါ (ဖိုင် အလွတ် ဖြစ်နေပါတယ်)။")
    return out_path


def audio_duration(path):
    """Duration in seconds (via ffprobe). Raises VoiceCloneError on failure."""
    try:
        return video_tools.probe_duration(path)
    except video_tools.VideoError as e:
        raise VoiceCloneError(f"အသံဖိုင် အရှည် ဖတ်လို့ မရပါ: {e}")


def validate_reference_duration(seconds):
    """Reference clip must be 10-30 s per Google's requirement."""
    if seconds < REF_MIN_SECONDS:
        raise VoiceCloneError(
            f"Reference အသံက {seconds:.1f} စက္ကန့်ပဲ ရှိပါတယ် — "
            f"အနည်းဆုံး {REF_MIN_SECONDS:.0f} စက္ကန့် လိုပါတယ်။"
        )
    if seconds > REF_MAX_SECONDS:
        raise VoiceCloneError(
            f"Reference အသံက {seconds:.1f} စက္ကန့် ရှိပါတယ် — "
            f"အများဆုံး {REF_MAX_SECONDS:.0f} စက္ကန့်ပဲ ရပါတယ်။"
        )


def validate_consent_duration(seconds):
    """Consent clip must be a real recitation, not a blip: at least 2 s.
    (Google states no exact length; the English phrase takes ~5 s.)"""
    if seconds < CONSENT_MIN_SECONDS:
        raise VoiceCloneError(
            f"Consent အသံက {seconds:.1f} စက္ကန့်ပဲ ရှိပါတယ် — "
            f"သတ်မှတ် စာသားကို အပြည့်အစုံ ဖတ်ထားတဲ့ အသံ (အနည်းဆုံး "
            f"{CONSENT_MIN_SECONDS:.0f} စက္ကန့်) လိုပါတယ်။"
        )


# ---------------------------------------------------------------- voices API

def parse_created_voice_id(data):
    """Extract the voice_... id from a POST /v1beta/voices response.
    The id lives under replicated_voice.id; fall back to top-level id
    or the trailing part of the resource name."""
    if not isinstance(data, dict):
        raise VoiceCloneError("Voice ဖန်တီးမှု အဖြေကို ဖတ်လို့ မရပါ။")
    # REST returns camelCase (replicatedVoice); the SDK uses snake_case.
    rep = data.get("replicated_voice") or data.get("replicatedVoice") or {}
    vid = rep.get("id") or data.get("id") or ""
    if not vid and data.get("name"):
        vid = str(data["name"]).rstrip("/").split("/")[-1]
    if not vid:
        raise VoiceCloneError("Voice ဖန်တီးမှု အဖြေမှာ Voice ID မပါပါ။")
    return vid


def create_replicated_voice(api_key, display_name, source_wav_path, consent_wav_path):
    """POST /v1beta/voices (store=True). Returns the new voice_... id."""
    with open(source_wav_path, "rb") as f:
        source_b64 = base64.b64encode(f.read()).decode("ascii")
    with open(consent_wav_path, "rb") as f:
        consent_b64 = base64.b64encode(f.read()).decode("ascii")
    payload = {
        "store": True,
        "voice": {
            "model": TTS_FLASH,
            "type": "replicated",
            "display_name": display_name or "ကျွန်တော့် အသံ",
            "replicated": {
                "source_audio": {"mime_type": "audio/wav", "data": source_b64},
                "consent_audio": {"mime_type": "audio/wav", "data": consent_b64},
            },
        },
    }
    data = _request(api_key, "POST", VOICES_URL, payload=payload)
    return parse_created_voice_id(data)


def parse_voices_list(data):
    """Parse GET /v1beta/voices into [{id, display_name, type}]."""
    voices = []
    if isinstance(data, dict):
        for v in data.get("voices", []) or []:
            if not isinstance(v, dict):
                continue
            vid = v.get("id") or ""
            if not vid and v.get("name"):
                vid = str(v["name"]).rstrip("/").split("/")[-1]
            if vid:
                voices.append(
                    {
                        "id": vid,
                        # REST uses displayName; SDK uses display_name.
                        "display_name": v.get("display_name") or v.get("displayName") or vid,
                        "type": v.get("type") or "",
                    }
                )
    return voices


def list_replicated_voices(api_key):
    """GET /v1beta/voices?type=replicated — saved voices in this project."""
    data = _request(api_key, "GET", VOICES_URL, params={"type": "replicated"})
    return parse_voices_list(data)


# ---------------------------------------------------------------- synthesis

def extract_interaction_audio(data):
    """Pull the base64 audio out of a POST /v1beta/interactions response:
    steps[] -> type model_output -> content[] type audio -> data.
    Returns (audio_bytes, is_wav)."""
    if not isinstance(data, dict):
        raise VoiceCloneError("TTS အဖြေကို ဖတ်လို့ မရပါ။")
    found = None
    # Top-level output_audio shape (SDK-style response) first.
    top = data.get("output_audio") or data.get("outputAudio") or {}
    if isinstance(top, dict) and top.get("data"):
        found = top["data"]
    for step in data.get("steps", []) or []:
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        for item in step.get("content", []) or []:
            if isinstance(item, dict) and item.get("type") == "audio" and item.get("data"):
                found = item["data"]
    if not found:
        raise VoiceCloneError("TTS အသံ ထုတ်မရပါ (Gemini က အသံ ပြန်မပို့ပါ)။")
    raw = base64.b64decode(found)
    return raw, raw[:4] == b"RIFF"


def synthesize_with_voice(api_key, voice_id, text, style=None, model=TTS_MODEL):
    """Synthesize text with a replicated voice via /v1beta/interactions.

    Uses the single Voice Replication model (TTS_MODEL), then a
    generateContent fallback. Returns (audio_bytes, is_wav, model_used).
    """
    payload = {
        "model": model,
        "input": [
            {
                "type": "user_input",
                "content": [
                    {
                        "type": "text",
                        "text": text,
                        "annotations": [
                            {
                                "type": "speech_metadata",
                                "style": style or "warm and conversational",
                            }
                        ],
                    }
                ],
            }
        ],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": voice_id}]},
    }
    last_err = None
    try:
        payload["model"] = model
        data = _request(api_key, "POST", INTERACTIONS_URL, payload=payload)
        audio, is_wav = extract_interaction_audio(data)
        return audio, is_wav, model
    except VoiceCloneError as e:
        last_err = e
    # Last resort: generateContent with a custom voice config.
    try:
        audio, is_wav = _generate_content_tts(api_key, model, text, voice_id, style)
        return audio, is_wav, model + " (generateContent)"
    except VoiceCloneError:
        raise last_err


def _generate_content_tts(api_key, model, text, voice_id, style=None):
    """Best-effort fallback: generateContent TTS with customVoiceConfig.
    Returns (raw_pcm_bytes, False). Not live-verified against a real key."""
    payload = {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {"customVoiceConfig": {"voiceId": voice_id}}
            },
        },
    }
    url = f"{MODELS_BASE}/{model}:generateContent"
    data = _request(api_key, "POST", url, payload=payload)
    try:
        parts = data["candidates"][0]["content"]["parts"]
        for p in parts:
            inline = p.get("inlineData") or p.get("inline_data")
            if inline and "data" in inline:
                return base64.b64decode(inline["data"]), False
    except (KeyError, IndexError, TypeError):
        pass
    raise VoiceCloneError("TTS အသံ ထုတ်မရပါ (Gemini TTS model က အသံ ပြန်မပို့ပါ)။")


def save_tts_audio(audio_bytes, is_wav, out_path):
    """Write TTS audio to a .wav file. Interactions audio is already WAV;
    raw PCM (24 kHz mono s16) is wrapped into WAV."""
    if is_wav:
        with open(out_path, "wb") as f:
            f.write(audio_bytes)
    else:
        video_tools.pcm_to_wav(audio_bytes, out_path)
    return out_path


# ---------------------------------------------------------------- cost estimate

def _clean_text_for_estimate(text):
    return re.sub(r"\[[^\]]*\]", "", text or "").strip()


def estimate_cost(text, model=TTS_MODEL):
    """Rough estimate only: (seconds, usd) for the given text + model."""
    clean = _clean_text_for_estimate(text)
    seconds = max(1.0, len(clean) / CHARS_PER_SECOND)
    tokens = seconds * AUDIO_TOKENS_PER_SECOND
    usd = tokens * PRICE_PER_M_TOKENS.get(model, PRICE_PER_M_TOKENS[TTS_MODEL]) / 1_000_000
    return seconds, usd


def estimate_cost_text(text, model=TTS_MODEL):
    """Burmese one-line estimate for the UI."""
    if not (text or "").strip():
        return "စာရိုက်လိုက်ရင် ခန့်မှန်း အချိန်နဲ့ ကုန်ကျစရိတ် ဒီမှာ ပြပါမယ်။"
    seconds, usd = estimate_cost(text, model)
    return (
        f"ခန့်မှန်း ~{seconds:.0f} စက္ကန့် · ~${usd:.4f} · "
        f"ဈေးနှုန်း 2026-12-31 အထိ — 2027-01-01 ကနေ ၂ ဆ တက်ပါမယ်"
    )
