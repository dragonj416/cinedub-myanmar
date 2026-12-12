"""ffmpeg / ffprobe helpers for CineDub Myanmar (subprocess only)."""
import os
import subprocess

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS_DIR = os.path.join(BASE_DIR, "assets", "fonts")


class VideoError(Exception):
    pass


def _run(cmd, timeout=3600):
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        tail = (proc.stderr or "")[-400:]
        raise VideoError(f"ffmpeg အမှား: {tail}")
    return proc


def probe_duration(path):
    proc = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", path,
        ],
        capture_output=True, text=True, timeout=120,
    )
    try:
        return float(proc.stdout.strip())
    except (ValueError, AttributeError):
        raise VideoError("ဗီဒီယို အရှည် (duration) ဖတ်လို့ မရပါ။")


def extract_audio(video_path, out_mp3):
    """Extract audio as 64k mono mp3 (16 kHz) for the Gemini API."""
    _run([
        "ffmpeg", "-y", "-i", video_path,
        "-vn", "-ac", "1", "-ar", "16000", "-b:a", "64k", out_mp3,
    ])
    return out_mp3


def split_audio_chunks(audio_path, workdir, chunk_seconds=300):
    """Split audio into ~chunk_seconds parts. Returns sorted file list."""
    pattern = os.path.join(workdir, "chunk_%03d.mp3")
    _run([
        "ffmpeg", "-y", "-i", audio_path,
        "-f", "segment", "-segment_time", str(chunk_seconds),
        "-c", "copy", pattern,
    ])
    files = sorted(
        os.path.join(workdir, f)
        for f in os.listdir(workdir)
        if f.startswith("chunk_") and f.endswith(".mp3")
    )
    if not files:
        raise VideoError("အသံကို အပိုင်းခွဲလို့ မရပါ။")
    return files


def burn_subtitles(video_path, srt_path, out_path):
    """Burn an SRT into the video with a Myanmar-capable font."""
    # subtitles filter path escaping for ':' and "'"
    esc = srt_path.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    vf = (
        f"subtitles='{esc}':fontsdir='{FONTS_DIR}':"
        "force_style='FontName=Noto Sans Myanmar,FontSize=20,"
        "PrimaryColour=&HFFFFFF,OutlineColour=&H80000000,BorderStyle=1,Outline=1'"
    )
    _run([
        "ffmpeg", "-y", "-i", video_path,
        "-vf", vf, "-c:a", "copy",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        out_path,
    ])
    return out_path


def split_video(video_path, workdir, minutes_per_part):
    """Split a video into parts of ~minutes_per_part minutes (stream copy)."""
    seconds = max(10, int(float(minutes_per_part) * 60))
    pattern = os.path.join(workdir, "part_%03d.mp4")
    _run([
        "ffmpeg", "-y", "-i", video_path,
        "-f", "segment", "-segment_time", str(seconds),
        "-reset_timestamps", "1", "-c", "copy", pattern,
    ])
    files = sorted(
        os.path.join(workdir, f)
        for f in os.listdir(workdir)
        if f.startswith("part_") and f.endswith(".mp4")
    )
    if not files:
        raise VideoError("ဗီဒီယို ပိုင်းလို့ မရပါ။")
    return files


def extract_frame(video_path, timestamp, out_jpg):
    _run([
        "ffmpeg", "-y", "-ss", str(float(timestamp)), "-i", video_path,
        "-frames:v", "1", "-q:v", "2", out_jpg,
    ])
    return out_jpg


def pcm_to_wav(pcm_bytes, out_wav, sample_rate=24000):
    """Wrap raw PCM s16le (Gemini TTS output) into a WAV file."""
    import wave

    with wave.open(out_wav, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return out_wav


def concat_wavs(wav_paths, out_wav):
    """Concatenate same-format WAV files via the ffmpeg concat demuxer."""
    list_path = out_wav + ".txt"
    with open(list_path, "w") as f:
        for p in wav_paths:
            f.write(f"file '{p}'\n")
    _run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_path,
        "-c", "copy", out_wav,
    ])
    return out_wav


def replace_video_audio(video_path, audio_path, out_path, audio_duration):
    """Loop/trim the original video to the narration length and replace
    its audio track with the narration."""
    _run([
        "ffmpeg", "-y",
        "-stream_loop", "-1", "-i", video_path,
        "-i", audio_path,
        "-map", "0:v:0", "-map", "1:a:0",
        "-t", f"{audio_duration:.2f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-c:a", "aac", "-b:a", "128k", "-shortest",
        out_path,
    ])
    return out_path
