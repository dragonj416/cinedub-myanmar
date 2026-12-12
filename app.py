"""CineDub Myanmar — Phase 1

Gradio app for Myanmar movie recap / dubbing creators.
Bring-your-own-key model: each buyer logs in with an account from
users.json and pastes their OWN Google Gemini API key. Keys are held
in memory only for the request that uses them — never logged, never
stored on disk.
"""
import json
import os
import shutil
import uuid
from datetime import date

import gradio as gr
from PIL import Image, ImageDraw, ImageFont

from core import baydin, baydin_tools, gemini_api, pipeline, srt_tools, video_tools, voice_clone

# Visible credit for the API this app runs on (owner's instruction).
# Every Gemini-using section also shows this line under its title.
GEMINI_CREDIT = "⚡ Powered by Google Gemini API · Gemini API ဖြင့် အလုပ်လုပ်ပါသည် — ကိုယ့် API Key ဖြင့်"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WORK_DIR = os.path.join(BASE_DIR, "work")
FONTS_DIR = os.path.join(BASE_DIR, "assets", "fonts")
os.makedirs(WORK_DIR, exist_ok=True)

BRAND = "CineDub Myanmar"

# ---------------------------------------------------------------- users / auth

def _load_users():
    """Load users from users.json (falls back to users.example.json)."""
    for name in ("users.json", "users.example.json"):
        path = os.path.join(BASE_DIR, name)
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                return data.get("users", [])
            except Exception:
                return []
    return []


def check_auth(username, password):
    """Gradio auth callable: valid credentials AND not expired."""
    today = date.today().isoformat()
    for u in _load_users():
        if u.get("username") == username and u.get("password") == password:
            expiry = str(u.get("expiry", "9999-12-31"))
            return today <= expiry
    return False


def user_is_expired(username):
    """Helper (also used by tests): True if the user's expiry has passed."""
    today = date.today().isoformat()
    for u in _load_users():
        if u.get("username") == username:
            return today > str(u.get("expiry", "9999-12-31"))
    return True


# ---------------------------------------------------------------- helpers

def _new_job_dir():
    d = os.path.join(WORK_DIR, uuid.uuid4().hex[:12])
    os.makedirs(d, exist_ok=True)
    return d


def _copy_in(src, job_dir, name):
    dst = os.path.join(job_dir, name)
    shutil.copy(src, dst)
    return dst


def _no_key_msg():
    return "⚠️ API Key မထည့်ရသေးပါ။ အပေါ်က Key အပိုင်းမှာ ကိုယ့် Gemini API Key ကို အရင် ထည့်ပေးပါ။"


# ---------------------------------------------------------------- Key tab logic

def on_test_key(api_key):
    if not api_key or not api_key.strip():
        return _no_key_msg()
    ok, msg = gemini_api.test_key(api_key)
    return msg


# ---------------------------------------------------------------- Movie Subtitle

def do_subtitle(api_key, video):
    if video is None:
        return None, None, "⚠️ ဗီဒီယို အရင် တင်ပေးပါ။"
    if not api_key or not api_key.strip():
        return None, None, _no_key_msg()
    job = _new_job_dir()
    try:
        src = _copy_in(video, job, "input.mp4")
        entries, srt_path, failed = pipeline.transcribe_video(api_key, src, job)
        if not entries:
            return None, None, (
                "❌ Subtitle ထုတ်မရပါ။ ဗီဒီယိုထဲမှာ စကားပြောသံ မရှိတာ (သို့) "
                "Key quota ကုန်တာ ဖြစ်နိုင်ပါတယ်။"
            )
        out_mp4 = os.path.join(job, "subtitled.mp4")
        video_tools.burn_subtitles(src, srt_path, out_mp4)
        msg = f"✅ ပြီးပါပြီ — Subtitle {len(entries)} ကြောင်း ရပါတယ်။"
        if failed:
            msg += f"\n⚠️ အပိုင်းနံပါတ် {', '.join(str(x) for x in failed)} တွေ မအောင်မြင်လို့ ကျော်ခဲ့ပါတယ်။ အဲဒီ အပိုင်းတွေ subtitle ပျောက်နေနိုင်ပါတယ်။"
        return srt_path, out_mp4, msg
    except (gemini_api.GeminiError, video_tools.VideoError) as e:
        return None, None, f"❌ {e}"


# ---------------------------------------------------------------- Recap

def do_recap(api_key, video):
    if video is None:
        return None, None, None, "⚠️ ဗီဒီယို အရင် တင်ပေးပါ။"
    if not api_key or not api_key.strip():
        return None, None, None, _no_key_msg()
    job = _new_job_dir()
    try:
        src = _copy_in(video, job, "input.mp4")
        entries, srt_path, failed = pipeline.transcribe_video(api_key, src, job)
        if not entries:
            return None, None, None, "❌ စာသား ထုတ်မရလို့ Recap လုပ်မရပါ။"
        transcript = " ".join(e["text"] for e in entries)
        segments = gemini_api.write_recap_script(api_key, transcript)
        script_path = os.path.join(job, "recap_script.txt")
        with open(script_path, "w", encoding="utf-8") as f:
            for i, s in enumerate(segments, 1):
                f.write(f"{i}. {s}\n")
        # TTS one segment at a time, sequentially
        wavs = []
        tts_failed = False
        for i, seg in enumerate(segments):
            try:
                pcm = gemini_api.tts_segment_pcm(api_key, seg)
            except gemini_api.GeminiError:
                tts_failed = True
                break
            wav = os.path.join(job, f"tts_{i:03d}.wav")
            video_tools.pcm_to_wav(pcm, wav)
            wavs.append(wav)
        if tts_failed or not wavs:
            return None, script_path, srt_path, (
                "⚠️ Recap script ရေးပြီးပါပြီ၊ ဒါပေမယ့် အသံသွင်းတာ (TTS) မအောင်မြင်ပါ။ "
                "Script နဲ့ SRT ဖိုင်ကို ဒေါင်းလုပ်ယူနိုင်ပါတယ်။ Key ကို စစ်ပြီး နောက်တစ်ခါ ပြန်စမ်းပါ။"
            )
        narration = os.path.join(job, "narration.wav")
        video_tools.concat_wavs(wavs, narration)
        dur = video_tools.probe_duration(narration)
        out_mp4 = os.path.join(job, "recap.mp4")
        video_tools.replace_video_audio(src, narration, out_mp4, dur)
        msg = f"✅ Recap ဗီဒီယို ပြီးပါပြီ (အပိုင်း {len(segments)} ပိုင်း)။"
        if failed:
            msg += f"\n⚠️ အသံထုတ် အပိုင်းနံပါတ် {', '.join(str(x) for x in failed)} မအောင်မြင်ခဲ့ပါ။"
        return out_mp4, script_path, srt_path, msg
    except (gemini_api.GeminiError, video_tools.VideoError) as e:
        return None, None, None, f"❌ {e}"


# ---------------------------------------------------------------- Dubbing

def do_dubbing(api_key, video, mode):
    if video is None:
        return None, "⚠️ ဗီဒီယို အရင် တင်ပေးပါ။"
    if not api_key or not api_key.strip():
        return None, _no_key_msg()
    job = _new_job_dir()
    try:
        src = _copy_in(video, job, "input.mp4")
        entries, _srt_path, failed_chunks = pipeline.transcribe_video(api_key, src, job)
        if not entries:
            return None, "❌ စာသား ထုတ်မရလို့ Dubbing လုပ်မရပါ။"
        smart = (mode == "Smart Dubbing")
        out_mp4, failed_segs = pipeline.build_dubbed_video(
            api_key, src, entries, job, smart=smart
        )
        msg = f"✅ {'Smart Dubbing' if smart else 'Dubbing'} ပြီးပါပြီ (စာကြောင်း {len(entries)} ကြောင်း)။"
        if failed_segs:
            msg += f"\n⚠️ စာကြောင်း {failed_segs} ကြောင်း အသံသွင်း မအောင်မြင်လို့ ကျော်ခဲ့ပါတယ်။"
        if failed_chunks:
            msg += f"\n⚠️ အသံထုတ် အပိုင်းနံပါတ် {', '.join(str(x) for x in failed_chunks)} မအောင်မြင်ခဲ့ပါ။"
        return out_mp4, msg
    except (gemini_api.GeminiError, video_tools.VideoError) as e:
        return None, f"❌ {e}"


# ---------------------------------------------------------------- Voice Clone

def vc_on_lang_change(lang_label):
    """Fill the consent phrase textbox for the chosen locale."""
    locale = "en-US"
    for code, label in voice_clone.LOCALE_LABELS.items():
        if label == lang_label:
            locale = code
            break
    return voice_clone.CONSENT_PHRASES.get(locale, voice_clone.CONSENT_PHRASES["en-US"])


def do_create_voice(api_key, name, ref_audio, consent_audio, lang_label, consent_ok):
    if not api_key or not api_key.strip():
        return _no_key_msg(), ""
    if not consent_ok:
        return (
            "⚠️ ကိုယ့်အသံ ဖြစ်ကြောင်း အတည်ပြုတဲ့ အကွက် (checkbox) ကို အရင် အမှန်ခြစ်ပေးပါ — "
            "သူများအသံကို ခွင့်ပြုချက်မရှိ clone လုပ်လို့ မရပါ။",
            "",
        )
    if ref_audio is None:
        return "⚠️ Reference အသံ (10–30 စက္ကန့်) အရင် တင်ပေးပါ။", ""
    if consent_audio is None:
        return "⚠️ Consent အသံ (သတ်မှတ် စာသားကို ဖတ်ထားတာ) အရင် တင်ပေးပါ။", ""
    job = _new_job_dir()
    try:
        ref_wav = voice_clone.prepare_wav(ref_audio, os.path.join(job, "reference.wav"))
        consent_wav = voice_clone.prepare_wav(
            consent_audio, os.path.join(job, "consent.wav")
        )
        dur = voice_clone.audio_duration(ref_wav)
        voice_clone.validate_reference_duration(dur)
        consent_dur = voice_clone.audio_duration(consent_wav)
        voice_clone.validate_consent_duration(consent_dur)
        voice_id = voice_clone.create_replicated_voice(
            api_key, (name or "").strip() or "ကျွန်တော့် အသံ", ref_wav, consent_wav
        )
        return (
            f"✅ Voice Clone ပြီးပါပြီ!\n"
            f"Voice ID: {voice_id}\n"
            f"⚠️ ဒီ Voice ကို Google project မှာ ၁ နှစ်သိမ်းထားပါမယ် "
            f"(အသုံးပြုတိုင်း သက်တမ်း ပြန်တိုးပါတယ်)။ "
            f"ထုတ်တဲ့ အသံတိုင်းမှာ SynthID watermark ပါပါမယ်။",
            voice_id,
        )
    except voice_clone.VoiceCloneError as e:
        return f"❌ {e}", ""
    except Exception as e:
        return f"❌ မမျှော်လင့်တဲ့ အမှား ဖြစ်ပါတယ်: {e.__class__.__name__}", ""


def do_list_voices(api_key):
    if not api_key or not api_key.strip():
        return gr.update(choices=[]), _no_key_msg()
    try:
        voices = voice_clone.list_replicated_voices(api_key)
    except voice_clone.VoiceCloneError as e:
        return gr.update(choices=[]), f"❌ {e}"
    if not voices:
        return gr.update(choices=[]), "ℹ️ ဒီ project မှာ သိမ်းထားတဲ့ Voice Clone တစ်သံမှ မရှိသေးပါ။"
    lines = "\n".join(f"• {v['display_name']} — {v['id']}" for v in voices)
    return (
        gr.update(choices=[v["id"] for v in voices]),
        f"✅ Voice {len(voices)} သံ တွေ့ပါတယ်:\n{lines}",
    )


def vc_estimate(text):
    return voice_clone.estimate_cost_text(text, voice_clone.TTS_MODEL)


def do_clone_tts(api_key, voice_id, text, style, preview):
    if not api_key or not api_key.strip():
        return None, None, _no_key_msg()
    if not voice_id or not voice_id.strip():
        return None, None, "⚠️ Voice ID မရှိသေးပါ — အပေါ်က Clone လုပ်ပြီး ရတဲ့ Voice ID ကို ထည့်ပါ (သို့) My Voices ကနေ ရွေးပါ။"
    if preview:
        text = voice_clone.PREVIEW_LINE
    if not text or not text.strip():
        return None, None, "⚠️ အသံထွက်စေချင်တဲ့ စာသား အရင် ရိုက်ပေးပါ။"
    model = voice_clone.TTS_MODEL
    job = _new_job_dir()
    try:
        audio, is_wav, used = voice_clone.synthesize_with_voice(
            api_key, voice_id.strip(), text, style=style, model=model
        )
        out = os.path.join(job, "voice_clone.wav")
        voice_clone.save_tts_audio(audio, is_wav, out)
        seconds, usd = voice_clone.estimate_cost(text, used.replace(" (generateContent)", ""))
        return out, out, (
            f"✅ အသံ ထွက်ပြီးပါပြီ ({used}) — ခန့်မှန်း {seconds:.0f} စက္ကန့် · ~${usd:.4f}။ "
            f"⚠️ ဒီအသံမှာ SynthID watermark ပါပါတယ်။"
        )
    except voice_clone.VoiceCloneError as e:
        return None, None, f"❌ {e}"
    except Exception as e:
        return None, None, f"❌ မမျှော်လင့်တဲ့ အမှား ဖြစ်ပါတယ်: {e.__class__.__name__}"


# ---------------------------------------------------------------- Myanmar Baydin (no key)

# Default date of birth pre-filled in the Baydin tab (owner's instruction).
DEFAULT_BAYDIN_DOB = "1992-08-19"


def do_baydin(dob_text, period, name):
    """Free traditional Mahabote calculation — pure math, no API key."""
    try:
        return baydin.baydin_reading(dob_text, period or "morning", name=name or "")
    except baydin.BaydinError as e:
        return f"⚠️ {e}"
    except Exception as e:
        return f"❌ မမျှော်လင့်တဲ့ အမှား ဖြစ်ပါတယ်: {e.__class__.__name__}"


def _baydin_person(dob_text, period):
    """Parse DOB + period into a verified person dict, or raise."""
    return baydin.make_person(baydin.parse_dob(dob_text), period or "morning")


def _baydin_guard(fn):
    """Wrap a Baydin handler: BaydinError -> warning, anything else ->
    a friendly error instead of a Gradio crash."""
    def wrapped(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except baydin.BaydinError as e:
            return f"⚠️ {e}"
        except Exception as e:
            return f"❌ မမျှော်လင့်တဲ့ အမှား ဖြစ်ပါတယ်: {e.__class__.__name__}"
    return wrapped


def do_baydin_reading(dob_text, period, name, reading_type):
    def _run():
        person = _baydin_person(dob_text, period)
        chart = baydin.baydin_reading(dob_text, period or "morning", name=name or "")
        reading = baydin_tools.reading_text(person, reading_type)
        lucky = baydin_tools.daily_lucky_text(person)
        return f"{chart}\n\n---\n\n{lucky}\n\n---\n\n{reading}"
    return _baydin_guard(_run)()


def do_baydin_card(dob_text, period, name, reading_type):
    try:
        person = _baydin_person(dob_text, period)
        path = baydin_tools.reading_card(
            person, name or "ဧည့်သည်", reading_type)
        return path, path, "✅ ဟောစာတမ်း ကတ် ပြီးပါပြီ — ပုံကို ဒေါင်းလုပ်လို့ ရပါတယ်။"
    except baydin.BaydinError as e:
        return None, None, f"⚠️ {e}"
    except Exception as e:
        return None, None, f"❌ မမျှော်လင့်တဲ့ အမှား ဖြစ်ပါတယ်: {e.__class__.__name__}"


def do_calendar(year, month, selected_text):
    try:
        year = int(year or 0)
        month = int(month or 0)
        if not (1900 <= year <= 2200) or not (1 <= month <= 12):
            return "⚠️ နှစ် (1900–2200) နဲ့ လ (1–12) မှန်အောင် ထည့်ပေးပါ။", ""
        selected = None
        if (selected_text or "").strip():
            d = baydin.parse_dob(selected_text)
            selected = baydin.g2j(d.year, d.month, d.day)
        return baydin_tools.calendar_month(year, month, selected=selected)
    except baydin.BaydinError as e:
        return f"⚠️ {e}", ""
    except (ValueError, TypeError):
        return "⚠️ နှစ် / လ ကို ဂဏန်းနဲ့ ထည့်ပေးပါ။", ""
    except Exception as e:
        return f"❌ မမျှော်လင့်တဲ့ အမှား ဖြစ်ပါတယ်: {e.__class__.__name__}", ""


def do_strip(sign_label):
    key = "r" if "ရာဟု" in (sign_label or "") else None
    if key is None:
        for i, d in enumerate(baydin.DAYDATA):
            if d["name"] in (sign_label or ""):
                key = i
                break
    if key is None:
        return "⚠️ နေ့နံ ရွေးပေးပါ။"
    return _baydin_guard(lambda: baydin_tools.strip_result(key))()


def do_compat(dob_a, period_a, dob_b, period_b):
    return _baydin_guard(
        lambda: baydin_tools.compat_result(dob_a, period_a, dob_b, period_b))()


def do_name_check(name, day_label):
    key = None
    for k, g in baydin_tools.data.LETTER_GROUPS.items():
        if g["day"] in (day_label or ""):
            key = k
            break
    if key is None:
        return "⚠️ မွေးနေ့ ရွေးပေးပါ။"
    return _baydin_guard(lambda: baydin_tools.name_check(name, key))()


def do_baby_names(dob_text, period):
    return _baydin_guard(
        lambda: baydin_tools.baby_names_text(dob_text, period))()


def do_trade(dob_text, period, category_label, action_label, land_dir):
    person = _baydin_person(dob_text, period)
    category = {"အိမ်": "house", "ကား": "car", "မြေကွက်": "land"}.get(
        category_label, "house")
    action = "buy" if "ဝယ်" in (action_label or "") else "sell"
    return _baydin_guard(
        lambda: baydin_tools.trade_result(
            person, category, action,
            land_dir if category == "land" else None))()


def do_lottery(dob_text, period):
    return _baydin_guard(
        lambda: baydin_tools.lottery_text(_baydin_person(dob_text, period)))()


def do_lottery_draw(dob_text, period):
    return _baydin_guard(
        lambda: baydin_tools.lottery_draw_text(_baydin_person(dob_text, period)))()


def do_dream_search(query):
    results = baydin_tools.dream_search(query)
    if not results:
        return gr.update(choices=[]), "ဒီအကြောင်း အိပ်မက် မတွေ့ပါ — တခြား စကားလုံး ရှာကြည့်ပါ။"
    choices = [
        (f"{s} {'✨' if g else '⚠️'}", i) for i, s, g in results
    ]
    first = baydin_tools.dream_detail(results[0][0])
    return gr.update(choices=choices, value=results[0][0]), first


def do_dream_detail(idx):
    if idx is None:
        return "အိပ်မက် ရွေးပေးပါ။"
    try:
        return baydin_tools.dream_detail(int(idx))
    except (IndexError, ValueError, TypeError):
        return "⚠️ အိပ်မက် မတွေ့ပါ။"


def do_number_luck(digits, dob_text, period):
    person = None
    if (dob_text or "").strip():
        try:
            person = _baydin_person(dob_text, period)
        except baydin.BaydinError:
            person = None
    return _baydin_guard(lambda: baydin_tools.number_luck(digits, person))()


def do_career(dob_text, period):
    return _baydin_guard(
        lambda: baydin_tools.career_text(_baydin_person(dob_text, period)))()


def do_travel(dob_text, period):
    return _baydin_guard(
        lambda: baydin_tools.travel_text(_baydin_person(dob_text, period)))()


def do_gatha(gid):
    try:
        text, audio = baydin_tools.gatha_detail(gid)
        return text, audio
    except baydin.BaydinError as e:
        return f"⚠️ {e}", None
    except Exception as e:
        return f"❌ မမျှော်လင့်တဲ့ အမှား ဖြစ်ပါတယ်: {e.__class__.__name__}", None


def do_paritta(pid):
    try:
        text, audio = baydin_tools.paritta_detail(pid)
        return text, audio
    except baydin.BaydinError as e:
        return f"⚠️ {e}", None
    except Exception as e:
        return f"❌ မမျှော်လင့်တဲ့ အမှား ဖြစ်ပါတယ်: {e.__class__.__name__}", None


def do_paritta_extra(xid):
    try:
        text, _audio = baydin_tools.paritta_extra_detail(xid)
        return text, None
    except baydin.BaydinError as e:
        return f"⚠️ {e}", None
    except Exception as e:
        return f"❌ မမျှော်လင့်တဲ့ အမှား ဖြစ်ပါတယ်: {e.__class__.__name__}", None


def do_gatha_tap(count, target):
    try:
        return baydin_tools.gatha_counter_tap(count, target)
    except Exception as e:
        return count, f"❌ {e.__class__.__name__}"


# ---------------------------------------------------------------- Split (no key)

def do_split(video, minutes_per_part):
    if video is None:
        return None, "⚠️ ဗီဒီယို အရင် တင်ပေးပါ။"
    job = _new_job_dir()
    try:
        src = _copy_in(video, job, "input.mp4")
        parts = video_tools.split_video(src, job, minutes_per_part or 10)
        return parts, f"✅ ဗီဒီယို {len(parts)} ပိုင်း ခွဲပြီးပါပြီ။"
    except video_tools.VideoError as e:
        return None, f"❌ {e}"


# ---------------------------------------------------------------- Thumbnail (no key)

def _fit_font(draw, text, max_width, start_size=90):
    size = start_size
    while size > 24:
        font = ImageFont.truetype(os.path.join(FONTS_DIR, "NotoSansMyanmar-Bold.ttf"), size)
        if draw.textlength(text, font=font) <= max_width:
            return font
        size -= 6
    return ImageFont.truetype(os.path.join(FONTS_DIR, "NotoSansMyanmar-Bold.ttf"), size)


def _wrap_text(draw, text, font, max_width):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if draw.textlength(trial, font=font) <= max_width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines[:3]


def do_thumbnail(image, video, timestamp, title_text):
    job = _new_job_dir()
    try:
        if image is not None:
            img = Image.open(image).convert("RGB")
        elif video is not None:
            frame = os.path.join(job, "frame.jpg")
            video_tools.extract_frame(video, timestamp or 5, frame)
            img = Image.open(frame).convert("RGB")
        else:
            return None, "⚠️ ပုံ (သို့) ဗီဒီယို တစ်ခု တင်ပေးပါ။"
        # normalize to 1280x720 (center crop)
        target_w, target_h = 1280, 720
        scale = max(target_w / img.width, target_h / img.height)
        img = img.resize((int(img.width * scale), int(img.height * scale)))
        x = (img.width - target_w) // 2
        y = (img.height - target_h) // 2
        img = img.crop((x, y, x + target_w, y + target_h))
        title = (title_text or "").strip()
        if title:
            overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
            od = ImageDraw.Draw(overlay)
            band_h = 200
            od.rectangle([0, target_h - band_h, target_w, target_h], fill=(0, 0, 0, 190))
            img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
            draw = ImageDraw.Draw(img)
            font = _fit_font(draw, title, target_w - 80)
            lines = _wrap_text(draw, title, font, target_w - 80)
            line_h = font.size + 14
            total_h = line_h * len(lines)
            ty = target_h - band_h + (band_h - total_h) // 2
            for line in lines:
                w = draw.textlength(line, font=font)
                draw.text(((target_w - w) / 2, ty), line, font=font, fill=(255, 230, 0))
                ty += line_h
        out = os.path.join(job, "thumbnail.jpg")
        img.save(out, quality=92)
        return out, "✅ Thumbnail ပြီးပါပြီ (1280×720)။"
    except video_tools.VideoError as e:
        return None, f"❌ {e}"
    except Exception as e:
        return None, f"❌ Thumbnail လုပ်မရပါ: {e.__class__.__name__}"


# ---------------------------------------------------------------- UI

with gr.Blocks(title=BRAND) as demo:
    gr.Markdown(
        f"# 🎬 {BRAND}\n"
        "ရုပ်ရှင် Recap / Dubbing / မြန်မာ Subtitle / Voice Clone / မြန်မာ ဗေဒင် လုပ်ရန် ကိရိယာစုံ\n\n"
        f"{GEMINI_CREDIT}\n\n"
        "⚠️ **အသုံးမပြုမီ:** အောက်က Key အပိုင်းမှာ ကိုယ့် Gemini API Key ကိုယ်တိုင် "
        "ထည့်ရပါမယ်။ Key ကို ကျွန်ုပ်တို့ သိမ်းထား / မှတ်ထား တာ မရှိပါ — "
        "သုံးတဲ့ အချိန်မှာပဲ Google ဆီ တိုက်ရိုက် ပို့တာပါ။"
    )
    with gr.Group():
        gr.Markdown("## 🔑 Key — ကိုယ့် Gemini API Key ထည့်ရန်")
        api_key_box = gr.Textbox(
            label="Gemini API Key", type="password",
            placeholder="AIza... နဲ့ စတဲ့ ကိုယ့် Key ကို ဒီမှာ ထည့်ပါ",
        )
        test_btn = gr.Button("Key စမ်းရန်", variant="primary")
        test_out = gr.Textbox(label="Key စမ်းချက်", interactive=False)
        test_btn.click(on_test_key, inputs=api_key_box, outputs=test_out)

    with gr.Tabs():
        with gr.Tab("🎞️ Movie Subtitle — မြန်မာ စာတန်းထိုး"):
            gr.Markdown(
                "ဗီဒီယို တင်လိုက်ရင် အသံကို မြန်မာ Subtitle (SRT) အဖြစ် ပြောင်းပေးပြီး "
                "စာတန်းထိုးထားတဲ့ ဗီဒီယိုပါ ထုတ်ပေးပါတယ်။ ဇာတ်ကား ရှည်ရင် အချိန် ကြာနိုင်ပါတယ်။\n\n"
                f"{GEMINI_CREDIT}"
            )
            sub_video = gr.Video(label="ဗီဒီယို တင်ရန်")
            sub_btn = gr.Button("Subtitle စတင် လုပ်ရန်", variant="primary")
            sub_status = gr.Textbox(label="အခြေအနေ", interactive=False)
            sub_srt = gr.File(label="SRT ဖိုင် ဒေါင်းလုပ်ရန်")
            sub_mp4 = gr.Video(label="စာတန်းထိုးပြီး ဗီဒီယို")
            sub_btn.click(
                do_subtitle,
                inputs=[api_key_box, sub_video],
                outputs=[sub_srt, sub_mp4, sub_status],
            )

        with gr.Tab("🎙️ Recap — အကျဉ်းချုပ် ပြန်ပြော"):
            gr.Markdown(
                "ဇာတ်လမ်းကို မြန်မာ Recap script ရေးပြီး အသံသွင်း၍ မူရင်း ဗီဒီယိုပေါ် "
                "အသံ အစားထိုး တပ်ပေးပါတယ်။ Script ဖိုင်ပါ ရပါမယ်။\n\n"
                f"{GEMINI_CREDIT}"
            )
            rec_video = gr.Video(label="ဗီဒီယို တင်ရန်")
            rec_btn = gr.Button("Recap စတင် လုပ်ရန်", variant="primary")
            rec_status = gr.Textbox(label="အခြေအနေ", interactive=False)
            rec_mp4 = gr.Video(label="Recap ဗီဒီယို")
            rec_script = gr.File(label="Recap Script (.txt)")
            rec_srt = gr.File(label="Subtitle (.srt)")
            rec_btn.click(
                do_recap,
                inputs=[api_key_box, rec_video],
                outputs=[rec_mp4, rec_script, rec_srt, rec_status],
            )

        with gr.Tab("🔊 Dubbing — အသံပြောင်း"):
            gr.Markdown(
                "**Dubbing** = မူရင်း အသံ ဖယ်ပြီး မြန်မာ အသံချည်း။ "
                "**Smart Dubbing** = မူရင်း အသံကို အတိုး (10%) ထားပြီး မြန်မာ အသံ အပေါ်က တပ်တာ။\n\n"
                f"{GEMINI_CREDIT}"
            )
            dub_video = gr.Video(label="ဗီဒီယို တင်ရန်")
            dub_mode = gr.Radio(
                choices=["Dubbing", "Smart Dubbing"], value="Dubbing",
                label="Dubbing ပုံစံ",
            )
            dub_btn = gr.Button("Dubbing စတင် လုပ်ရန်", variant="primary")
            dub_status = gr.Textbox(label="အခြေအနေ", interactive=False)
            dub_mp4 = gr.Video(label="Dubbed ဗီဒီယို")
            dub_btn.click(
                do_dubbing,
                inputs=[api_key_box, dub_video, dub_mode],
                outputs=[dub_mp4, dub_status],
            )

        with gr.Tab("🎤 Voice Clone — ကိုယ့်အသံ ပွားရန်"):
            gr.Markdown(
                f"{GEMINI_CREDIT}\n\n"
                "ကိုယ့်အသံကို Gemini နဲ့ clone လုပ်ပြီး စာသားကို ကိုယ့်အသံနဲ့ ပြောခိုင်းလို့ ရပါတယ်။\n\n"
                "⚠️ **သတိပြုရန်:**\n"
                "- **ကိုယ့်အသံပဲ** clone လုပ်ပါ — သူများအသံကို ခွင့်ပြုချက်မရှိ လုပ်လို့ မရပါ။\n"
                "- Voice Clone လုပ်ဖို့ **Paid Tier (Tier 1+) project** လိုပါတယ် — "
                "အခမဲ့ Key သက်သက်နဲ့ clone လုပ်မရပါ (Key စမ်းချက်အောင်ရင်တောင်)။\n"
                "- Clone လုပ်ထားတဲ့ Voice ကို Google project မှာ **၁ နှစ်** သိမ်းထားပါမယ်။ "
                "ထုတ်တဲ့ အသံတိုင်းမှာ **SynthID watermark** ပါပါတယ်။\n"
                "- Key က အပေါ်က Key အပိုင်းမှာ ထည့်ထားတဲ့ ကိုယ့် Gemini API Key အတူတူပဲ — "
                "ထပ်ထည့်စရာ မလိုပါ။"
            )
            gr.Markdown("### အဆင့် ၁ — Voice Clone ဖန်တီးရန်")
            vc_name = gr.Textbox(
                label="Voice နာမည်", value="ကျွန်တော့် အသံ",
                placeholder="ဥပမာ: ကျွန်တော့် အသံ",
            )
            vc_ref = gr.Audio(
                label="Reference အသံ — ကိုယ့်အသံ သန့်သန့် 10–30 စက္ကန့် (တိတ်ဆိတ်တဲ့နေရာမှာ ရိုက်ပါ)",
                sources=["microphone", "upload"], type="filepath",
            )
            vc_lang = gr.Dropdown(
                label="Consent စာသား ဘာသာစကား",
                choices=list(voice_clone.LOCALE_LABELS.values()),
                value=voice_clone.LOCALE_LABELS["en-US"],
            )
            vc_consent_text = gr.Textbox(
                label="Consent စာသား — အောက်က အသံမှာ ဒီစာသားကို အတိအကျ ဖတ်ရပါမယ် (မြန်မာလို မရပါ)",
                value=voice_clone.CONSENT_PHRASES["en-US"],
                interactive=False,
            )
            vc_consent = gr.Audio(
                label="Consent အသံ — အပေါ်က စာသားကို အတိအကျ ဖတ်ထားတဲ့ အသံ",
                sources=["microphone", "upload"], type="filepath",
            )
            vc_check = gr.Checkbox(
                label="✅ ဒီအသံက ကိုယ့်အသံ ဖြစ်ကြောင်း၊ Google က ဒီအသံကို သုံးပြီး synthetic voice model ဖန်တီးတာကို သဘောတူကြောင်း အတည်ပြုပါတယ်",
                value=False,
            )
            vc_create_btn = gr.Button("🎤 Voice Clone ဖန်တီးရန်", variant="primary")
            vc_create_status = gr.Textbox(label="အခြေအနေ", interactive=False)
            vc_voice_id = gr.Textbox(
                label="Voice ID (voice_...)", interactive=False,
                placeholder="Clone လုပ်ပြီးရင် ဒီမှာ Voice ID ပေါ်ပါမယ်",
            )
            vc_lang.change(vc_on_lang_change, inputs=vc_lang, outputs=vc_consent_text)
            vc_create_btn.click(
                do_create_voice,
                inputs=[api_key_box, vc_name, vc_ref, vc_consent, vc_lang, vc_check],
                outputs=[vc_create_status, vc_voice_id],
            )

            gr.Markdown("### အဆင့် ၂ — သိမ်းထားတဲ့ Voices များ")
            vc_list_btn = gr.Button("My Voices ကြည့်ရန်")
            vc_list_status = gr.Textbox(label="My Voices", interactive=False)
            vc_pick = gr.Dropdown(
                label="Voice ရွေးရန် (ရွေးလိုက်ရင် Voice ID အကွက်ထဲ အလိုအလျောက် ဖြည့်ပေးပါမယ်)",
                choices=[], interactive=True,
            )
            vc_list_btn.click(
                do_list_voices, inputs=api_key_box,
                outputs=[vc_pick, vc_list_status],
            )
            vc_pick.change(lambda v: v or "", inputs=vc_pick, outputs=vc_voice_id)

            gr.Markdown("### အဆင့် ၃ — စာသားကို ကိုယ့်အသံနဲ့ ပြောခိုင်းရန်")
            gr.Markdown(
                f"Model — `{voice_clone.TTS_MODEL}` "
                "(Voice Replication အတွက် Google က သတ်မှတ်ထားတဲ့ model ဖြစ်ပါတယ်။)"
            )
            vc_style = gr.Dropdown(
                label="ပြောဟန် (style)", choices=voice_clone.SPEAKING_STYLES,
                value=voice_clone.SPEAKING_STYLES[0],
            )
            vc_text = gr.Textbox(
                label="စာသား",
                placeholder="ဥပမာ: မင်္ဂလာပါ။ ဒီနေ့ ဇာတ်ကားလေးအကြောင်း ပြောပြပေးပါမယ်။",
                lines=4,
            )
            vc_estimate_box = gr.Textbox(
                label="ခန့်မှန်း ကုန်ကျစရိတ်", interactive=False,
                value=voice_clone.estimate_cost_text("", voice_clone.TTS_MODEL),
            )
            vc_text.change(vc_estimate, inputs=[vc_text], outputs=vc_estimate_box)
            gr.Markdown(
                "Emotion tag ဥပမာ (စာသားထဲ တိုက်ရိုက် ထည့်လို့ ရပါတယ်): "
                f"`{voice_clone.EMOTION_TAG_EXAMPLES}`"
            )
            with gr.Row():
                vc_preview_btn = gr.Button("▶️ အတို စမ်းသံ နားထောင်ရန်")
                vc_gen_btn = gr.Button("🔊 အသံ ထုတ်ရန်", variant="primary")
            vc_tts_status = gr.Textbox(label="အခြေအနေ", interactive=False)
            vc_audio = gr.Audio(label="အသံ နားထောင်ရန်")
            vc_file = gr.File(label="အသံဖိုင် ဒေါင်းလုပ်ရန် (.wav)")
            vc_preview_btn.click(
                lambda k, v, s: do_clone_tts(k, v, "", s, True),
                inputs=[api_key_box, vc_voice_id, vc_style],
                outputs=[vc_audio, vc_file, vc_tts_status],
            )
            vc_gen_btn.click(
                lambda k, v, t, s: do_clone_tts(k, v, t, s, False),
                inputs=[api_key_box, vc_voice_id, vc_text, vc_style],
                outputs=[vc_audio, vc_file, vc_tts_status],
            )

        with gr.Tab("✂️ Split — ပိုင်းရန်"):
            gr.Markdown("Key မလိုပါ။ ဗီဒီယိုကို မိနစ်အလိုက် အပိုင်းတွေ ခွဲပေးပါတယ်။")
            split_video = gr.Video(label="ဗီဒီယို တင်ရန်")
            split_minutes = gr.Number(label="တစ်ပိုင်းလျှင် မိနစ်", value=10, precision=0)
            split_btn = gr.Button("ပိုင်းရန်", variant="primary")
            split_status = gr.Textbox(label="အခြေအနေ", interactive=False)
            split_files = gr.File(label="ပိုင်းပြီး ဖိုင်များ", file_count="multiple")
            split_btn.click(
                do_split,
                inputs=[split_video, split_minutes],
                outputs=[split_files, split_status],
            )

        with gr.Tab("🖼️ Thumbnail"):
            gr.Markdown(
                "Key မလိုပါ။ ပုံ တိုက်ရိုက် တင်လို့ရသလို ဗီဒီယို တင်ပြီး စက္ကန့် ရေးပေးရင်လည်း "
                "အဲဒီ frame ကို ယူပေးပါတယ်။ ခေါင်းစဉ် စာသားကို အောက်ခြေမှာ ကြီးကြီး ထည့်ပေးပါတယ်။"
            )
            th_image = gr.Image(label="ပုံ တင်ရန် (ရှိရင်)", type="filepath")
            th_video = gr.Video(label="ဗီဒီယို တင်ရန် (ပုံ မရှိရင်)")
            th_ts = gr.Number(label="ဗီဒီယိုမှ frame ယူမည့် စက္ကန့်", value=5)
            th_title = gr.Textbox(label="ခေါင်းစဉ် စာသား", placeholder="ဥပမာ: ဇာတ်ကား အမည် အပိုင်း ၁")
            th_btn = gr.Button("Thumbnail လုပ်ရန်", variant="primary")
            th_status = gr.Textbox(label="အခြေအနေ", interactive=False)
            th_out = gr.Image(label="Thumbnail အပြီး")
            th_btn.click(
                do_thumbnail,
                inputs=[th_image, th_video, th_ts, th_title],
                outputs=[th_out, th_status],
            )

        with gr.Tab("🔮 မြန်မာ ဗေဒင် — မဟာဘုတ် ဇာတာ"):
            gr.Markdown(
                "မွေးရက် ထည့်လိုက်ရုံဖြင့် **မွေးနေ့နံ၊ မြန်မာ မွေးသက္ကရာဇ်နဲ့ မဟာဘုတ် ဖွားဇာတာ** ကို "
                "တွက်ချက်ပေးပါတယ်။\n\n"
                "⚠️ **အခမဲ့ သင်ယူလေ့လာရန် / အပျော်တမ်း ဇာတာ ဖြစ်ပါတယ်** — အနာဂတ်ကို အာမခံချက် "
                "ပေးတာ မဟုတ်ပါ။ ဒီမှာ ဗေဒင် အခကြေးငွေ ဟောစာတမ်း မရောင်းပါ၊ ကျွန်ုပ်တို့က "
                "ပရော်ဖက်ရှင်နယ် ဗေဒင်ဆရာ မဟုတ်ပါ။ API Key လည်း မလိုပါ — တွက်ချက်မှုသက်သက်ပါ။"
            )
            bd_name = gr.Textbox(
                label="အမည် (မထည့်လဲ ရပါတယ်)", placeholder="ဥပမာ: မောင်မောင်",
            )
            bd_dob = gr.Textbox(
                label="မွေးရက် (YYYY-MM-DD)",
                placeholder="ဥပမာ: 1991-09-19",
                value=DEFAULT_BAYDIN_DOB,
            )
            bd_period = gr.Dropdown(
                label="မွေးချိန် ကာလ",
                choices=baydin.PERIOD_CHOICES,
                value="morning",
            )

            with gr.Tabs():
                with gr.Tab("🔮 ဇာတာ + ဟောစာတမ်း"):
                    bd_reading_type = gr.Radio(
                        label="ဟောစာတမ်း အမျိုးအစား",
                        choices=[("နေ့စဉ်", "daily"), ("အပတ်စဉ်", "weekly"),
                                 ("နှစ်စဉ်", "yearly"), ("ယတြာ", "yadaya")],
                        value="daily",
                    )
                    bd_btn = gr.Button("🔮 ဇာတာ တွက်ရန်", variant="primary")
                    bd_out = gr.Markdown(label="မဟာဘုတ် ဇာတာ")
                    bd_btn.click(
                        do_baydin_reading,
                        inputs=[bd_dob, bd_period, bd_name, bd_reading_type],
                        outputs=bd_out,
                    )
                    gr.Markdown("### ဟောစာတမ်း ကတ် (ပုံ) ထုတ်ရန်")
                    bd_card_btn = gr.Button("🖼️ ကတ် ထုတ်ရန်")
                    bd_card_status = gr.Textbox(label="အခြေအနေ", interactive=False)
                    bd_card_img = gr.Image(label="ဟောစာတမ်း ကတ်")
                    bd_card_file = gr.File(label="ကတ် ဒေါင်းလုပ်ရန် (.png)")
                    bd_card_btn.click(
                        do_baydin_card,
                        inputs=[bd_dob, bd_period, bd_name, bd_reading_type],
                        outputs=[bd_card_img, bd_card_file, bd_card_status],
                    )
                    # Pre-filled default DOB: calculate its chart as
                    # soon as the app opens, so the user sees it.
                    demo.load(
                        do_baydin_reading,
                        inputs=[bd_dob, bd_period, bd_name, bd_reading_type],
                        outputs=bd_out,
                    )
                    gr.Markdown("### ⭐ နေ့နံ အလိုက် ယနေ့ ကံ (အမြန် ကြည့်ရန်)")
                    strip_pick = gr.Dropdown(
                        label="မွေးနေ့နံ ရွေးရန်",
                        choices=[d["name"] for d in baydin.DAYDATA]
                        + ["ဗုဒ္ဓဟူး ညနေ (ရာဟု)"],
                        value="ဗုဒ္ဓဟူး",
                    )
                    strip_btn = gr.Button("⭐ ယနေ့ ကံ ကြည့်ရန်")
                    strip_out = gr.Markdown(label="နေ့နံ ယနေ့ ကံ")
                    strip_btn.click(
                        do_strip, inputs=strip_pick, outputs=strip_out,
                    )

                with gr.Tab("📅 ပြက္ခဒိန်"):
                    with gr.Row():
                        import datetime as _dt
                        _today = _dt.date.today()
                        cal_year = gr.Number(label="နှစ်", value=_today.year, precision=0)
                        cal_month = gr.Number(label="လ (1–12)", value=_today.month, precision=0)
                        cal_sel = gr.Textbox(
                            label="ရွေးမည့် ရက် (YYYY-MM-DD, မထည့်လဲ ရပါတယ်)",
                            placeholder="ဥပမာ: 2026-12-12",
                        )
                    cal_btn = gr.Button("📅 ပြက္ခဒိန် ကြည့်ရန်", variant="primary")
                    cal_grid = gr.Markdown(label="ပြက္ခဒိန်")
                    cal_detail = gr.Markdown(label="ရွေးထားတဲ့ ရက်")
                    cal_btn.click(
                        do_calendar,
                        inputs=[cal_year, cal_month, cal_sel],
                        outputs=[cal_grid, cal_detail],
                    )

                with gr.Tab("📿 ဂါထာ · ပရိတ်"):
                    gr.Markdown(
                        "ဂါထာ ၆ ပုဒ် နှင့် ပရိတ် ၁၁ ပုဒ် — ပါဠိတော်၊ အဓိပ္ပါယ်၊ "
                        "အကျိုးကျေးဇူးများနှင့် အသံ ဖွင့်လို့ ရပါတယ်။ အသံဖိုင်များကို "
                        "ဒီ app ထဲမှာ ပါဝင်ပါတယ်။"
                    )
                    gatha_pick = gr.Dropdown(
                        label="ဂါထာ ရွေးရန်",
                        choices=[(g["title"], g["id"]) for g in baydin_tools.data.GATHAS],
                        value="edu",
                    )
                    gatha_btn = gr.Button("📿 ဂါထာ ကြည့်ရန်")
                    paritta_pick = gr.Dropdown(
                        label="ပရိတ် ရွေးရန်",
                        choices=[(p["name"], p["id"]) for p in baydin_tools.data.PARITTAS],
                        value="p-mangala",
                    )
                    paritta_btn = gr.Button("📖 ပရိတ် ကြည့်ရန်")
                    extra_pick = gr.Dropdown(
                        label="မေတ္တာပို့ · အမျှဝေ စတဲ့ ပရိတ် အပိုများ",
                        choices=[(e["name"], e["id"]) for e in baydin_tools.data.PARITTA_EXTRA],
                        value="x-metta-amya",
                    )
                    extra_btn = gr.Button("📖 ပရိတ် အပို ကြည့်ရန်")
                    gatha_out = gr.Markdown(label="ဂါထာ / ပရိတ်")
                    gatha_audio = gr.Audio(label="အသံ နားထောင်ရန်", type="filepath")
                    with gr.Row():
                        gatha_count = gr.Number(label="ရွတ်ဆိုပြီး အကြိမ်", value=0, precision=0)
                        gatha_target = gr.Radio(
                            label="ပစ်မှတ် အကြိမ်", choices=[9, 27, 108], value=108,
                        )
                    with gr.Row():
                        gatha_tap_btn = gr.Button("🙏 ရွတ်ဆိုပြီး နှိပ်ရန် (၁ ကြိမ် တိုး)")
                        gatha_reset_btn = gr.Button("↺ ပြန်စရန်")
                    gatha_count_status = gr.Textbox(label="အခြေအနေ", interactive=False)
                    gatha_btn.click(
                        do_gatha, inputs=gatha_pick, outputs=[gatha_out, gatha_audio],
                    )
                    paritta_btn.click(
                        do_paritta, inputs=paritta_pick, outputs=[gatha_out, gatha_audio],
                    )
                    extra_btn.click(
                        do_paritta_extra, inputs=extra_pick, outputs=[gatha_out, gatha_audio],
                    )
                    gatha_tap_btn.click(
                        do_gatha_tap,
                        inputs=[gatha_count, gatha_target],
                        outputs=[gatha_count, gatha_count_status],
                    )
                    gatha_reset_btn.click(
                        lambda: (0, "ပြန်စပါပြီ။"),
                        outputs=[gatha_count, gatha_count_status],
                    )

                with gr.Tab("💕 ကိုက်ညီမှု"):
                    gr.Markdown(
                        "နှစ်ဦးရဲ့ မွေးရက်ကို ထည့်ပြီး ဇာတာချင်း ကိုက်ညီမှုကို "
                        "တွက်ချက်ပေးပါတယ်။"
                    )
                    with gr.Row():
                        comp_dob_a = gr.Textbox(
                            label="က (ပထမလူ) မွေးရက် (YYYY-MM-DD)",
                            value="1991-09-19",
                        )
                        comp_period_a = gr.Dropdown(
                            label="က မွေးချိန် ကာလ",
                            choices=baydin.PERIOD_CHOICES, value="afternoon",
                        )
                    with gr.Row():
                        comp_dob_b = gr.Textbox(
                            label="ခ (ဒုတိယလူ) မွေးရက် (YYYY-MM-DD)",
                            value="1992-08-19",
                        )
                        comp_period_b = gr.Dropdown(
                            label="ခ မွေးချိန် ကာလ",
                            choices=baydin.PERIOD_CHOICES, value="morning",
                        )
                    comp_btn = gr.Button("💕 ကိုက်ညီမှု တွက်ရန်", variant="primary")
                    comp_out = gr.Markdown(label="ကိုက်ညီမှု")
                    comp_btn.click(
                        do_compat,
                        inputs=[comp_dob_a, comp_period_a, comp_dob_b, comp_period_b],
                        outputs=comp_out,
                    )

                with gr.Tab("📛 နာမည်"):
                    gr.Markdown("### နာမည် ကိုက်ညီမှု စစ်ရန်")
                    name_in = gr.Textbox(label="အမည်", placeholder="ဥပမာ: မောင်မောင်")
                    name_day = gr.Dropdown(
                        label="မွေးနေ့",
                        choices=[g["day"] for g in baydin_tools.data.LETTER_GROUPS.values()],
                        value="ကြာသပတေး",
                    )
                    name_btn = gr.Button("📛 နာမည် စစ်ရန်", variant="primary")
                    name_out = gr.Markdown(label="နာမည် စစ်ဆေးချက်")
                    name_btn.click(
                        do_name_check, inputs=[name_in, name_day], outputs=name_out,
                    )
                    gr.Markdown("### 👶 ကလေး နာမည် ပေးရန် (အပေါ်က မွေးရက် + မွေးချိန် ကာလ ကို သုံးပါတယ်)")
                    baby_btn = gr.Button("👶 ကလေး နာမည် ကြည့်ရန်", variant="primary")
                    baby_out = gr.Markdown(label="ကလေး နာမည်")
                    baby_btn.click(
                        do_baby_names, inputs=[bd_dob, bd_period], outputs=baby_out,
                    )

                with gr.Tab("🤝 အရောင်းအဝယ်"):
                    gr.Markdown(
                        "အပေါ်က မွေးရက် ကို သုံးပြီး နောက် ရက် ၃၀ အတွင်း "
                        "အရောင်းအဝယ် လုပ်ရန် အကောင်းဆုံး ရက်များကို ပြပေးပါတယ်။"
                    )
                    trade_cat = gr.Radio(
                        label="အမျိုးအစား", choices=["အိမ်", "ကား", "မြေကွက်"],
                        value="အိမ်",
                    )
                    trade_action = gr.Radio(
                        label="လုပ်ဆောင်ချက်", choices=["ဝယ်မည်", "ရောင်းမည်"],
                        value="ဝယ်မည်",
                    )
                    trade_dir = gr.Dropdown(
                        label="မြေကွက် အဝင်ဝ အရပ် (မြေကွက် ရွေးရင် သာ)",
                        choices=list(baydin_tools.TRADE_LAND_DIRS.values()),
                        value="အရှေ့",
                    )
                    trade_btn = gr.Button("🤝 အကောင်းဆုံး ရက် ကြည့်ရန်", variant="primary")
                    trade_out = gr.Markdown(label="အရောင်းအဝယ်")
                    trade_btn.click(
                        do_trade,
                        inputs=[bd_dob, bd_period, trade_cat, trade_action, trade_dir],
                        outputs=trade_out,
                    )

                with gr.Tab("🎰 ထီ ကံ"):
                    gr.Markdown(
                        "အပေါ်က မွေးရက် ကို သုံးပြီး ဇာတာ ဂဏန်းများ (၂/၃/၆ လုံးတွဲ) "
                        "နှင့် အကောင်းဆုံး ရက်များကို ပြပေးပါတယ်။"
                    )
                    lot_btn = gr.Button("🎰 ထီ ဂဏန်း ကြည့်ရန်", variant="primary")
                    lot_out = gr.Markdown(label="ထီ ဂဏန်းများ")
                    lot_btn.click(
                        do_lottery, inputs=[bd_dob, bd_period], outputs=lot_out,
                    )
                    draw_btn = gr.Button("🎲 ကံစမ်း ထိုးရန်")
                    draw_out = gr.Markdown(label="ကံစမ်း ထိုးချက်")
                    draw_btn.click(
                        do_lottery_draw, inputs=[bd_dob, bd_period], outputs=draw_out,
                    )

                with gr.Tab("💭 အိပ်မက်"):
                    gr.Markdown("အိပ်မက် အကြောင်း ရှာပြီး အဓိပ္ပါယ် ကြည့်နိုင်ပါတယ်။")
                    dream_q = gr.Textbox(
                        label="အိပ်မက်ထဲက အရာ / အကြောင်း", placeholder="ဥပမာ: မြွေ",
                    )
                    dream_btn = gr.Button("💭 ရှာရန်", variant="primary")
                    dream_pick = gr.Dropdown(label="တွေ့တဲ့ အိပ်မက်များ", choices=[])
                    dream_out = gr.Markdown(label="အိပ်မက် အဓိပ္ပါယ်")
                    dream_btn.click(
                        do_dream_search, inputs=dream_q, outputs=[dream_pick, dream_out],
                    )
                    dream_pick.change(do_dream_detail, inputs=dream_pick, outputs=dream_out)

                with gr.Tab("🔢 နံပါတ် ကံ"):
                    gr.Markdown(
                        "ဂဏန်းများ ထည့်ပြီး ကံကောင်း / သတိထားရန် အိမ်ကို စစ်ပေးပါတယ်။ "
                        "အပေါ်က မွေးရက် ထည့်ထားရင် သင့်ဇာတာနဲ့ ဆက်စပ်မှုပါ ပြပေးပါတယ်။"
                    )
                    num_in = gr.Textbox(
                        label="နံပါတ်", placeholder="ဥပမာ: 12345 (မြန်မာ ဂဏန်းလဲ ရပါတယ်)",
                    )
                    num_btn = gr.Button("🔢 နံပါတ် ကံ စစ်ရန်", variant="primary")
                    num_out = gr.Markdown(label="နံပါတ် ကံ")
                    num_btn.click(
                        do_number_luck,
                        inputs=[num_in, bd_dob, bd_period],
                        outputs=num_out,
                    )

                with gr.Tab("💼 အလုပ်"):
                    gr.Markdown(
                        "အပေါ်က မွေးရက် ကို သုံးပြီး မွေးနေ့နံ နှင့် ဖွားဇာတာ အလိုက် "
                        "သင့်တော်သော အလုပ်များကို အကြံပြုပေးပါတယ်။"
                    )
                    career_btn = gr.Button("💼 အလုပ် အကြံပြုချက် ကြည့်ရန်", variant="primary")
                    career_out = gr.Markdown(label="အလုပ် အကြံပြုချက်")
                    career_btn.click(
                        do_career, inputs=[bd_dob, bd_period], outputs=career_out,
                    )

                with gr.Tab("✈️ ခရီး"):
                    gr.Markdown(
                        "အပေါ်က မွေးရက် ကို သုံးပြီး ယနေ့ ခရီးသွားကံ နှင့် "
                        "နောက် ရက် ၃၀ အတွင်း ခရီးသွားရန် အကောင်းဆုံး ရက်များကို ပြပေးပါတယ်။"
                    )
                    travel_btn = gr.Button("✈️ ခရီး ကံ ကြည့်ရန်", variant="primary")
                    travel_out = gr.Markdown(label="ခရီး ကံ")
                    travel_btn.click(
                        do_travel, inputs=[bd_dob, bd_period], outputs=travel_out,
                    )

    gr.Markdown(
        "---\n"
        f"{BRAND} · {GEMINI_CREDIT} · အခက်အခဲ ရှိရင် ဆက်သွယ်ပါ။ Key က ကိုယ့်ဘာသာ "
        "Google AI Studio ကနေ အခမဲ့ ယူထားတာပါ — သူများကို မမျှပါနဲ့။"
    )


if __name__ == "__main__":
    demo.launch(
        auth=check_auth,
        auth_message="CineDub Myanmar — ကိုယ့် အကောင့်နဲ့ Login ဝင်ပါ။ သက်တမ်းကုန်တဲ့ အကောင့်တွေ ဝင်လို့ မရပါ။",
        server_name="0.0.0.0",
        server_port=int(os.environ.get("PORT", "7860")),
    )
