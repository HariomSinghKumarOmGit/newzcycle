"""Auto-Music Selector + Broadcast Bed Generator + 9:16 Reel MP4 Builder.

Cycles through custom tracks in worker/music/<pillar>/ (if provided), or
automatically synthesizes mood-matched royalty-free broadcast audio beds
(pure Python + ffmpeg) so Instagram Reels always ship with rich, copyright-safe
background music in the cloud without manual intervention.
"""

from __future__ import annotations

import logging
import math
import shutil
import struct
import subprocess
import wave
from pathlib import Path
from typing import Any

log = logging.getLogger("ignews.reel")

DEFAULT_FFMPEG = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".aac", ".ogg")

MOOD_PRESETS: dict[str, dict[str, Any]] = {
    "politics": {"name": "Broadcast Tension Pulse", "bpm": 112, "freqs": (110.0, 164.81, 196.0, 220.0), "pulse_hz": 3.73},
    "breaking": {"name": "Urgent Newsroom Synth", "bpm": 124, "freqs": (130.81, 155.56, 196.0, 261.63), "pulse_hz": 4.13},
    "finance": {"name": "Clean Market Groove", "bpm": 106, "freqs": (146.83, 220.0, 261.63, 293.66), "pulse_hz": 3.53},
    "global": {"name": "Cinematic Geopolitics Pad", "bpm": 96, "freqs": (98.0, 146.83, 174.61, 220.0), "pulse_hz": 1.6},
    "viral": {"name": "Modern Editorial Beat", "bpm": 116, "freqs": (123.47, 185.0, 246.94, 293.66), "pulse_hz": 3.86},
}


def _synthesize_wav_bed(out_wav: Path, mood: str, duration: float = 12.0, sample_rate: int = 44100) -> Path:
    """Synthesize a clean, warm stereo editorial newsroom music bed (no external assets needed)."""
    preset = MOOD_PRESETS.get(mood, MOOD_PRESETS["politics"])
    freqs: tuple[float, ...] = preset["freqs"]
    pulse_hz: float = float(preset["pulse_hz"])
    total_frames = int(duration * sample_rate)

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    tmp_wav = out_wav.with_suffix(".tmp.wav")

    two_pi = 2.0 * math.pi
    with wave.open(str(tmp_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)

        chunk = bytearray()
        for i in range(total_frames):
            t = i / sample_rate
            # Sub-bass + harmonic pad
            pad_l = (
                0.32 * math.sin(two_pi * freqs[0] * t)
                + 0.20 * math.sin(two_pi * freqs[1] * t + 0.3)
                + 0.14 * math.sin(two_pi * freqs[2] * t)
                + 0.08 * math.sin(two_pi * freqs[3] * t + math.sin(two_pi * 0.25 * t))
            )
            pad_r = (
                0.32 * math.sin(two_pi * freqs[0] * t + 0.15)
                + 0.20 * math.sin(two_pi * freqs[1] * t)
                + 0.14 * math.sin(two_pi * freqs[2] * t + 0.4)
                + 0.08 * math.sin(two_pi * freqs[3] * t - math.sin(two_pi * 0.25 * t))
            )

            # Rhythmic newsroom pulse gate + subtle soft tick
            beat_phase = (t * pulse_hz) % 1.0
            gate = 0.62 + 0.38 * math.exp(-beat_phase * 5.0)
            tick = 0.10 * math.exp(-beat_phase * 42.0) * math.sin(two_pi * 880.0 * t)

            # Smooth overall envelope
            env = 1.0
            if t < 0.35:
                env = t / 0.35
            elif t > duration - 0.8:
                env = max(0.0, (duration - t) / 0.8)

            l_val = max(-0.92, min(0.92, (pad_l * gate + tick) * env * 0.55))
            r_val = max(-0.92, min(0.92, (pad_r * gate + tick * 0.85) * env * 0.55))
            chunk.extend(struct.pack("<hh", int(l_val * 32767), int(r_val * 32767)))

            if len(chunk) >= 65536:
                wf.writeframes(bytes(chunk))
                chunk.clear()

        if chunk:
            wf.writeframes(bytes(chunk))

    tmp_wav.replace(out_wav)
    return out_wav


MOOD_KEYS = ("politics", "breaking", "finance", "global", "viral")


def ensure_music_bank(music_dir: Path) -> list[Path]:
    """Ensure all 5 distinct royalty-free music beds exist in music_dir/generated."""
    gen_dir = music_dir / "generated"
    paths: list[Path] = []
    for mood in MOOD_KEYS:
        wav_path = gen_dir / f"bed_{mood}.wav"
        if not wav_path.exists() or wav_path.stat().st_size < 10000:
            log.info("Generating copyright-safe music bed for mood '%s'...", mood)
            _synthesize_wav_bed(wav_path, mood=mood, duration=14.0)
        paths.append(wav_path)
    return paths


def select_music_track(music_dir: Path, pillar: str, cycle_index: int = 0) -> tuple[Path, str]:
    """Shift sequentially between 4-5 custom tracks or the 5 generated editorial music beds."""
    custom_candidates: list[Path] = []
    if music_dir.exists() and music_dir.is_dir():
        for p in sorted(music_dir.iterdir()):
            if p.is_file() and p.suffix.lower() in AUDIO_EXTS and not p.name.startswith("."):
                custom_candidates.append(p)
        for mood in MOOD_KEYS:
            sub = music_dir / mood
            if sub.exists() and sub.is_dir():
                for p in sorted(sub.iterdir()):
                    if p.is_file() and p.suffix.lower() in AUDIO_EXTS and not p.name.startswith("."):
                        custom_candidates.append(p)

    if custom_candidates:
        # Rotate through up to 5 custom tracks in sequence
        pool = custom_candidates[:5]
        chosen = pool[cycle_index % len(pool)]
        return chosen, chosen.stem

    ensure_music_bank(music_dir)
    mood = MOOD_KEYS[cycle_index % len(MOOD_KEYS)]
    wav_path = music_dir / "generated" / f"bed_{mood}.wav"
    return wav_path, MOOD_PRESETS[mood]["name"]


def build_reel_mp4(
    frame_png: Path,
    music_dir: Path,
    out_mp4: Path,
    pillar: str,
    cycle_index: int = 0,
    duration_seconds: float = 8.0,
    ffmpeg_path: str = DEFAULT_FFMPEG,
) -> dict[str, Any]:
    """Render a crisp 1080x1920 H.264 + AAC MP4 Reel with subtle motion & auto-mixed music."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    dur = max(4.0, min(30.0, float(duration_seconds)))
    music_path, track_name = select_music_track(music_dir, pillar, cycle_index=cycle_index)

    tmp_mp4 = out_mp4.with_suffix(".tmp.mp4")
    total_frames = int(dur * 30)

    # Subtle cinematic zoom-in (1.0 -> 1.055) while keeping crisp 1080x1920 framing
    vf = (
        f"scale=1160:2062:flags=lanczos,"
        f"zoompan=z='min(1.06,1+0.0007*on)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={total_frames}:s=1080x1920:fps=30,"
        f"setsar=1,format=yuv420p"
    )
    fade_out_start = max(0.5, dur - 0.85)
    af = f"afade=t=in:st=0:d=0.35,afade=t=out:st={fade_out_start:.2f}:d=0.85,volume=0.85"

    cmd = [
        ffmpeg_path,
        "-y",
        "-loop", "1",
        "-i", str(frame_png),
        "-stream_loop", "-1",
        "-i", str(music_path),
        "-t", f"{dur:.2f}",
        "-vf", vf,
        "-af", af,
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "20",
        "-c:a", "aac",
        "-b:a", "160k",
        "-ar", "44100",
        "-shortest",
        "-movflags", "+faststart",
        str(tmp_mp4),
    ]

    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0 or not tmp_mp4.exists() or tmp_mp4.stat().st_size < 10000:
        tmp_mp4.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg failed creating Reel {out_mp4.name}: {res.stderr[-400:]}")

    tmp_mp4.replace(out_mp4)
    return {
        "reel_mp4": out_mp4,
        "music_track": track_name,
        "duration_seconds": dur,
    }
