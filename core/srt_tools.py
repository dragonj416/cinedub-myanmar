"""SRT parsing / formatting helpers for CineDub Myanmar.

Pure functions, no external dependencies — unit-testable.
"""
import re

_TS_RE = re.compile(
    r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})"
)


def ts_to_seconds(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def seconds_to_ts(sec):
    """Format seconds as SRT timestamp HH:MM:SS,mmm"""
    if sec < 0:
        sec = 0
    total_ms = int(round(sec * 1000))
    h, rem = divmod(total_ms, 3600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def parse_srt(text):
    """Parse SRT text into a list of entries.

    Each entry: {"start": float_seconds, "end": float_seconds, "text": str}
    Returns [] if nothing parseable is found. Tolerates markdown code
    fences and extra blank lines, which LLMs often add.
    """
    if not text:
        return []
    # Strip markdown code fences if present
    text = re.sub(r"```[a-zA-Z]*", "", text)
    text = text.replace("\r\n", "\n")
    entries = []
    # Split into blocks on blank lines, but also handle blocks without
    # index numbers by scanning for timestamp lines directly.
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        m = _TS_RE.search(lines[i])
        if not m:
            i += 1
            continue
        g = m.groups()
        start = ts_to_seconds(g[0], g[1], g[2], g[3].ljust(3, "0"))
        end = ts_to_seconds(g[4], g[5], g[6], g[7].ljust(3, "0"))
        i += 1
        text_lines = []
        while i < len(lines) and lines[i].strip() != "":
            # stop if next timestamp block starts (index line followed by ts)
            if _TS_RE.search(lines[i]):
                break
            text_lines.append(lines[i].strip())
            i += 1
        body = " ".join(t for t in text_lines if t and not t.isdigit()).strip()
        if body and end > start:
            entries.append({"start": start, "end": end, "text": body})
    entries.sort(key=lambda e: e["start"])
    return entries


def offset_entries(entries, offset_seconds):
    """Return a new list with all timestamps shifted by offset_seconds."""
    return [
        {
            "start": e["start"] + offset_seconds,
            "end": e["end"] + offset_seconds,
            "text": e["text"],
        }
        for e in entries
    ]


def entries_to_srt(entries):
    """Render entries back to valid SRT text with fresh numbering."""
    out = []
    for idx, e in enumerate(entries, start=1):
        out.append(str(idx))
        out.append(f"{seconds_to_ts(e['start'])} --> {seconds_to_ts(e['end'])}")
        out.append(e["text"])
        out.append("")
    return "\n".join(out)


def validate_srt(text):
    """True if the text parses to at least one entry."""
    return len(parse_srt(text)) > 0
