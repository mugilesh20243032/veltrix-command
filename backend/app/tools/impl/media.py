"""Audio, music and image tools. Audio and MIDI are generated algorithmically from parameters in the request;
analysis tools read real files from the workspace or documents folder."""
import asyncio
import hashlib
import io
import math
import os
import re
import struct
import wave
from typing import Any, Dict, List, Optional

from backend.app.tools.impl._common import (
    ToolNeedsInput, ToolUnavailable, find_path_token, resolve_readable, save_document,
)

SAMPLE_RATE = 44100
MAX_SECONDS = 30
MAX_FREQS = 8


# ── audio synthesis ──────────────────────────────────────────────────────────────────────────────────────────

def parse_audio_request(query: str) -> Dict[str, Any]:
    freqs = [float(f) for f in re.findall(r"(\d+(?:\.\d+)?)\s*hz", query, re.I)][:MAX_FREQS]
    dur = re.search(r"(\d+(?:\.\d+)?)\s*(?:s\b|sec|seconds?)", query, re.I)
    shape = next((w for w in ("sine", "square", "sawtooth", "saw", "triangle", "noise") if w in query.lower()), "sine")
    return {"freqs": freqs, "seconds": min(float(dur.group(1)), MAX_SECONDS) if dur else None,
            "wave": "sawtooth" if shape == "saw" else shape, "sweep": bool(re.search(r"sweep|glide|chirp", query, re.I))}


def synth(freqs: List[float], seconds: float, shape: str, sweep: bool = False) -> "Any":
    import numpy as np
    t = np.linspace(0, seconds, int(SAMPLE_RATE * seconds), endpoint=False)
    if shape == "noise":
        rng = np.random.default_rng(7)
        signal = rng.uniform(-1, 1, t.shape)
    else:
        signal = np.zeros_like(t)
        for f in freqs:
            phase = 2 * np.pi * (np.cumsum(np.linspace(f, f * 2, t.size)) / SAMPLE_RATE if sweep else f * t)
            if shape == "square":
                signal += np.sign(np.sin(phase))
            elif shape == "sawtooth":
                signal += 2 * ((phase / (2 * np.pi)) % 1) - 1
            elif shape == "triangle":
                signal += 2 * np.abs(2 * ((phase / (2 * np.pi)) % 1) - 1) - 1
            else:
                signal += np.sin(phase)
        signal /= max(1, len(freqs))
    fade = int(0.01 * SAMPLE_RATE)
    if signal.size > 2 * fade:                       # avoid clicks at the edges
        signal[:fade] *= np.linspace(0, 1, fade)
        signal[-fade:] *= np.linspace(1, 0, fade)
    return (signal * 0.8 * 32767).astype("<i2")


def wav_bytes(samples) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(samples.tobytes())
    return buf.getvalue()


async def audio_synth_engine(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    req = parse_audio_request(query)
    if not req["freqs"] and req["wave"] != "noise":
        raise ToolNeedsInput("Say what to generate, e.g. 'a 440 Hz sine tone for 3 seconds' or 'a chord of 261 Hz, 329 Hz and 392 Hz'.")
    seconds = req["seconds"] or 2.0
    samples = await asyncio.to_thread(synth, req["freqs"], seconds, req["wave"], req["sweep"])
    saved = save_document(agent_key, "audio", "wav", wav_bytes(samples), subdir="audio")
    return {"status": "success", "tool": tool_name, "format": "wav", "sample_rate": SAMPLE_RATE, "channels": 1,
            "duration_seconds": round(samples.size / SAMPLE_RATE, 3), "waveform": req["wave"], "frequencies_hz": req["freqs"],
            "sweep": req["sweep"], "peak_amplitude": round(float(abs(samples).max()) / 32767, 3), **saved,
            "note": "Generated mathematically from the parameters above; it is a tone/noise generator, not a music or voice model."}


# ── MIDI composition ─────────────────────────────────────────────────────────────────────────────────────────

_NOTES = {"C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3, "E": 4, "F": 5, "F#": 6, "GB": 6, "G": 7, "G#": 8, "AB": 8, "A": 9, "A#": 10, "BB": 10, "B": 11}
_MAJOR, _MINOR = [0, 2, 4, 5, 7, 9, 11], [0, 2, 3, 5, 7, 8, 10]
_PROGRESSIONS = {"major": [[0, 4, 5, 3], [0, 3, 4, 0], [0, 5, 3, 4]], "minor": [[0, 5, 2, 6], [0, 3, 4, 0], [0, 6, 5, 4]]}
_MINOR_WORDS = ("sad", "dark", "melanchol", "moody", "tense", "minor", "somber", "eerie")
_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def parse_music_request(query: str) -> Dict[str, Any]:
    # The key must follow "in": "in A minor", "in F# major", "in c minor". A bare "a" is the article, never a note.
    key = re.search(r"\bin\s+(?:([A-G])([#b♯♭]?)\s*(major|minor|maj|min)?\b|([a-g])([#b♯♭]?)\s+(major|minor)\b)", query)
    bpm = re.search(r"(\d{2,3})\s*bpm", query, re.I)
    bars = re.search(r"(\d{1,2})\s*bars?", query, re.I)
    low = query.lower()
    minor = any(w in low for w in _MINOR_WORDS)
    tonic = 0
    if key:
        letter, acc, mode = (key.group(1), key.group(2), key.group(3)) if key.group(1) else (key.group(4), key.group(5), key.group(6))
        tonic = _NOTES.get((letter + acc.replace("♯", "#").replace("♭", "b")).upper(), 0)
        mode = (mode or "").lower()
        if mode in ("minor", "min"):
            minor = True
        elif mode in ("major", "maj"):
            minor = False
    return {"tonic": tonic, "minor": minor, "bpm": max(40, min(int(bpm.group(1)), 220)) if bpm else (72 if minor else 110),
            "bars": max(2, min(int(bars.group(1)), 32)) if bars else 8}


def _vlq(n: int) -> bytes:
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    return bytes(reversed(out))


def build_midi(tonic: int, minor: bool, bpm: int, bars: int, seed: str) -> Dict[str, Any]:
    """Format-0 MIDI: a chord pad and a simple melody on the scale. Deterministic for the same request."""
    ppq = 480
    scale = _MINOR if minor else _MAJOR
    rng = int(hashlib.sha256(seed.encode()).hexdigest(), 16)
    progression = _PROGRESSIONS["minor" if minor else "major"][rng % 3]
    events: List[tuple] = [(0, bytes([0xFF, 0x51, 0x03]) + struct.pack(">I", int(60_000_000 / bpm))[1:]), (0, bytes([0xC0, 4]))]
    chords_written: List[str] = []
    melody_rng = rng
    for bar in range(bars):
        degree = progression[bar % len(progression)]
        root = 48 + tonic + scale[degree]
        triad = [root, root + scale[(degree + 2) % 7] - scale[degree] + (12 if (degree + 2) >= 7 else 0), root + scale[(degree + 4) % 7] - scale[degree] + (12 if (degree + 4) >= 7 else 0)]
        tick = bar * 4 * ppq
        chords_written.append(_NAMES[root % 12] + ("m" if (triad[1] - triad[0]) == 3 else ""))
        for n in triad:
            events += [(tick, bytes([0x90, n, 64])), (tick + 4 * ppq - 10, bytes([0x80, n, 0]))]
        for beat in range(8):                                    # eight eighth-note melody steps per bar
            melody_rng = (melody_rng * 1103515245 + 12345) & 0x7FFFFFFF
            step = melody_rng % 7
            note = 72 + tonic + scale[step]
            events += [(tick + beat * ppq // 2, bytes([0x90, note, 80])), (tick + beat * ppq // 2 + ppq // 2 - 20, bytes([0x80, note, 0]))]
    events.sort(key=lambda e: (e[0], e[1][0] == 0x90))
    body, last = b"", 0
    for tick, data in events:
        body += _vlq(tick - last) + data
        last = tick
    body += _vlq(0) + bytes([0xFF, 0x2F, 0x00])
    data = b"MThd" + struct.pack(">IHHH", 6, 0, 1, ppq) + b"MTrk" + struct.pack(">I", len(body)) + body
    return {"bytes": data, "chords": chords_written, "progression_degrees": [d + 1 for d in progression]}


def read_midi_summary(data: bytes) -> Dict[str, Any]:
    """Minimal reader used to verify what was written: tempo and note-on count."""
    assert data[:4] == b"MThd"
    pos = 14
    assert data[pos:pos + 4] == b"MTrk"
    length = struct.unpack(">I", data[pos + 4:pos + 8])[0]
    track, i, notes, tempo = data[pos + 8:pos + 8 + length], 0, 0, None
    status = 0
    while i < len(track):
        while track[i] & 0x80:
            i += 1
        i += 1
        b = track[i]
        if b == 0xFF:
            kind, ln = track[i + 1], track[i + 2]
            if kind == 0x51:
                tempo = int.from_bytes(track[i + 3:i + 6], "big")
            i += 3 + ln
            continue
        if b & 0x80:
            status, i = b, i + 1
        i += 1 if (status & 0xF0) == 0xC0 else 2
        if (status & 0xF0) == 0x90 and track[i - 1] > 0:
            notes += 1
    return {"bpm": round(60_000_000 / tempo) if tempo else None, "notes": notes}


async def music_composition_synth(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    if len(query.split()) < 2:
        raise ToolNeedsInput("Describe the music, e.g. 'a sad piano loop in A minor at 80 bpm, 8 bars'.")
    p = parse_music_request(query)
    built = await asyncio.to_thread(build_midi, p["tonic"], p["minor"], p["bpm"], p["bars"], query)
    saved = save_document(agent_key, "composition", "mid", built["bytes"], subdir="music")
    check = read_midi_summary(built["bytes"])
    return {"status": "success", "tool": tool_name, "format": "midi", "key": f"{_NAMES[p['tonic']]} {'minor' if p['minor'] else 'major'}",
            "bpm": check["bpm"], "bars": p["bars"], "chords": built["chords"], "notes_written": check["notes"], **saved,
            "note": "Rule-based composition (chord pad + scale melody) written as a standard MIDI file you can open in any DAW."}


# ── analysis of real files ───────────────────────────────────────────────────────────────────────────────────

def analyze_wav(path: str) -> Dict[str, Any]:
    import numpy as np
    from scipy.signal import find_peaks
    with wave.open(path, "rb") as w:
        rate, channels, width, frames = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
        if width != 2:
            raise ToolUnavailable("Only 16-bit PCM WAV files can be analysed.")
        if frames > rate * 120:
            raise ToolUnavailable("The file is longer than 120 seconds; analyse a shorter clip.")
        raw = np.frombuffer(w.readframes(frames), dtype="<i2").astype(np.float64)
    if channels > 1:
        raw = raw.reshape(-1, channels).mean(axis=1)
    if raw.size < 256:
        raise ToolUnavailable("The audio is too short to analyse.")
    x = raw / 32768.0
    spectrum = np.abs(np.fft.rfft(x * np.hanning(x.size)))
    freqs = np.fft.rfftfreq(x.size, 1 / rate)
    peaks, props = find_peaks(spectrum, height=spectrum.max() * 0.2, distance=max(1, int(20 / (freqs[1] or 1))))
    top = sorted(peaks, key=lambda i: -spectrum[i])[:5]
    centroid = float((freqs * spectrum).sum() / spectrum.sum()) if spectrum.sum() else 0.0
    bands = {"sub_bass_20_60": (20, 60), "bass_60_250": (60, 250), "mid_250_2000": (250, 2000), "high_2000_8000": (2000, 8000)}
    power = spectrum ** 2
    total = power.sum() or 1.0
    return {"duration_seconds": round(x.size / rate, 3), "sample_rate": rate, "channels": channels,
            "rms": round(float(np.sqrt((x ** 2).mean())), 4), "peak": round(float(abs(x).max()), 4),
            "dominant_frequencies_hz": [round(float(freqs[i]), 1) for i in top],
            "spectral_centroid_hz": round(centroid, 1),
            "band_energy_pct": {n: round(float(power[(freqs >= lo) & (freqs < hi)].sum() / total * 100), 1) for n, (lo, hi) in bands.items()}}


async def frequency_analyzer(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    token = find_path_token(query)
    if not token or not token.lower().endswith(".wav"):
        raise ToolNeedsInput("Name a .wav file in the workspace or documents folder (for example one Sonic generated, like audio/…wav).")
    result = await asyncio.to_thread(analyze_wav, resolve_readable(token))
    return {"status": "success", "tool": tool_name, "file": os.path.basename(token), **result}


def analyze_image(path: str) -> Dict[str, Any]:
    from PIL import ExifTags, Image
    Image.MAX_IMAGE_PIXELS = 50_000_000
    size = os.path.getsize(path)
    with Image.open(path) as im:
        info = {"format": im.format, "width": im.width, "height": im.height, "mode": im.mode, "file_bytes": size,
                "megapixels": round(im.width * im.height / 1e6, 2), "has_transparency": im.mode in ("RGBA", "LA") or "transparency" in im.info}
        exif = {}
        try:
            for tag, value in (im.getexif() or {}).items():
                name = ExifTags.TAGS.get(tag, str(tag))
                if name in ("Make", "Model", "Software", "DateTime", "Orientation", "LensModel") and isinstance(value, (str, int)):
                    exif[name] = value
        except Exception:
            pass
        info["exif"] = exif
        small = im.convert("RGB").resize((64, 64))
        palette = small.quantize(colors=5).convert("RGB")
        counts = sorted(palette.getcolors(), reverse=True)
        total = sum(c for c, _ in counts)
        info["dominant_colors"] = [{"hex": "#%02x%02x%02x" % rgb, "share_pct": round(c / total * 100, 1)} for c, rgb in counts]
    return info


async def image_metadata_analyzer(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    token = find_path_token(query)
    if not token or not os.path.isfile(token) or not token.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tiff")):
        raise ToolNeedsInput("Name an image file (png, jpg, gif, webp…) in the workspace or documents folder.")
    try:
        result = await asyncio.to_thread(analyze_image, resolve_readable(token))
    except Exception as exc:  # noqa: BLE001
        raise ToolUnavailable(f"Could not read that image: {exc}") from exc
    return {"status": "success", "tool": tool_name, "file": os.path.basename(token), **result}
