"""Higher-level pipelines shared by the Gradio tabs."""
import os
import subprocess

from . import gemini_api, srt_tools, video_tools

CHUNK_SECONDS = 300  # ~5-minute audio chunks


def transcribe_video(api_key, video_path, workdir):
    """Video -> merged Burmese SRT entries.

    Returns (entries, srt_path, failed_chunks) where failed_chunks is a
    list of 1-based chunk numbers that failed after one retry.
    Raises gemini_api.GeminiError if the key is missing, video_tools.VideoError
    on ffmpeg problems.
    """
    if not api_key or not api_key.strip():
        raise gemini_api.GeminiError(
            "API Key မထည့်ရသေးပါ။ အပေါ်က Key အပိုင်းမှာ ကိုယ့် Gemini API Key ကို အရင် ထည့်ပေးပါ။"
        )
    audio = os.path.join(workdir, "audio.mp3")
    video_tools.extract_audio(video_path, audio)
    chunks = video_tools.split_audio_chunks(audio, workdir, CHUNK_SECONDS)
    all_entries = []
    failed = []
    for i, chunk in enumerate(chunks):
        offset = i * CHUNK_SECONDS
        entries = None
        for _attempt in range(2):  # initial try + one retry
            try:
                raw = gemini_api.transcribe_audio_chunk_to_srt(api_key, chunk)
                parsed = srt_tools.parse_srt(raw)
                if parsed:
                    entries = parsed
                    break
            except gemini_api.GeminiError:
                entries = None
        if entries is None:
            failed.append(i + 1)
            continue
        all_entries.extend(srt_tools.offset_entries(entries, offset))
    all_entries.sort(key=lambda e: e["start"])
    srt_path = os.path.join(workdir, "subtitles.srt")
    with open(srt_path, "w", encoding="utf-8") as f:
        f.write(srt_tools.entries_to_srt(all_entries))
    return all_entries, srt_path, failed


def _fit_clip_to_window(clip_wav, fitted_wav, window_seconds):
    """Speed up (atempo, capped 1.4x) and/or trim a TTS clip so it fits
    its subtitle window. Slows down slightly (min 0.7x) only if the clip
    is marginally short — otherwise leaves short clips as-is."""
    dur = video_tools.probe_duration(clip_wav)
    filters = []
    out_dur = dur
    if dur > window_seconds and window_seconds > 0:
        speed = dur / window_seconds
        if speed > 1.4:
            speed = 1.4
        filters.append(f"atempo={speed:.3f}")
        out_dur = dur / speed
    elif dur < window_seconds * 0.6 and dur > 0:
        # very short clip in a long window: leave as-is (silence follows)
        pass
    af = ",".join(filters) if filters else "anull"
    cmd = ["ffmpeg", "-y", "-i", clip_wav, "-filter:a", af,
           "-ar", "44100", "-ac", "1"]
    if out_dur > window_seconds and window_seconds > 0:
        cmd += ["-t", f"{window_seconds:.2f}"]
    cmd.append(fitted_wav)
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        raise video_tools.VideoError("TTS အသံပိုင်း ညှိလို့ မရပါ။")
    return fitted_wav


def build_dubbed_video(api_key, video_path, entries, workdir, smart=False):
    """TTS every SRT entry one at a time and assemble a dubbed video.

    smart=False -> Dubbing (original audio removed)
    smart=True  -> Smart Dubbing (original audio at ~10% under the dub)
    Returns (out_mp4_path, failed_segments_count)
    """
    total_dur = video_tools.probe_duration(video_path)
    fitted = []  # (path, start_seconds)
    failed = 0
    n = len(entries)
    for idx, e in enumerate(entries):
        text = e["text"].strip()
        if not text:
            continue
        window_end = entries[idx + 1]["start"] if idx + 1 < n else total_dur
        window = max(0.5, window_end - e["start"])
        try:
            pcm = gemini_api.tts_segment_pcm(api_key, text)  # sequential, one at a time
        except gemini_api.GeminiError:
            failed += 1
            continue
        raw_wav = os.path.join(workdir, f"seg_{idx:04d}.wav")
        fit_wav = os.path.join(workdir, f"fit_{idx:04d}.wav")
        video_tools.pcm_to_wav(pcm, raw_wav)
        _fit_clip_to_window(raw_wav, fit_wav, window)
        fitted.append((fit_wav, e["start"]))
    if not fitted:
        raise gemini_api.GeminiError("Dubbing အသံ တစ်ခုမှ ထုတ်မရပါ။ Key ကို ပြန်စစ်ပါ။")

    # Build filter graph: delay each fitted clip to its start, mix.
    cmd = ["ffmpeg", "-y", "-i", video_path]
    for path, _ in fitted:
        cmd += ["-i", path]
    fc = []
    labels = []
    for j, (_, start) in enumerate(fitted):
        ms = int(start * 1000)
        fc.append(f"[{j + 1}:a]adelay={ms}|{ms}[d{j}]")
        labels.append(f"[d{j}]")
    if smart:
        fc.append("[0:a]volume=0.1[orig]")
        labels.append("[orig]")
    fc.append(
        f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=longest,"
        f"atrim=0:{total_dur:.2f}[aout]"
    )
    out_path = os.path.join(workdir, "dubbed.mp4")
    cmd += [
        "-filter_complex", ";".join(fc),
        "-map", "0:v:0", "-map", "[aout]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
        "-t", f"{total_dur:.2f}", out_path,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    if proc.returncode != 0:
        raise video_tools.VideoError(
            f"Dubbed ဗီဒီယို တပ်ဆင်လို့ မရပါ: {(proc.stderr or '')[-300:]}"
        )
    return out_path, failed
