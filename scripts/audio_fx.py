#!/usr/bin/env python3
"""
100% original, royalty-free sports broadcast music & sound-effects generator.
Uses only Python stdlib (wave, struct, math, random) — zero external downloads,
zero copyright risk, safe for monetized YouTube Shorts.
"""

from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path

SR = 48000


def _clamp(v: float) -> float:
    return max(-1.0, min(1.0, v))


def _write_stereo_wav(path: Path, samples_l: list[float], samples_r: list[float]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        buf = bytearray(len(samples_l) * 4)
        for i, (l, r) in enumerate(zip(samples_l, samples_r)):
            li = int(_clamp(l) * 32767)
            ri = int(_clamp(r) * 32767)
            struct.pack_into("<hh", buf, i * 4, li, ri)
        wf.writeframes(buf)


def generate_sports_music_bed(
    out_wav: Path,
    duration: float,
    bpm: int = 118,
    volume: float = 0.14,
) -> None:
    """
    Energetic modern cricket-broadcast electronic groove (118 BPM, D minor):
    - Punchy soft kick on beats 1, 2, 3, 4
    - Crisp filtered noise hi-hat ticks on off-beats
    - Driving warm synth bassline (D2 -> Bb1 -> C2 -> A1)
    - Subtle tension arp shimmer keeping retention high without masking speech
    """
    n = int(SR * duration)
    beat_sec = 60.0 / bpm
    bar_sec = beat_sec * 4.0
    bass_notes = [73.42, 58.27, 65.41, 55.00]  # D2, Bb1, C2, A1
    arp_notes = [293.66, 349.23, 440.00, 392.00]  # D4, F4, A4, G4
    rng = random.Random(2027)

    sl = [0.0] * n
    sr = [0.0] * n
    fade_in = int(SR * 0.45)
    fade_out = int(SR * 1.6)
    hat_lp = 0.0

    for i in range(n):
        t = i / SR
        beat_pos = (t % beat_sec) / beat_sec
        eighth_pos = (t % (beat_sec * 0.5)) / (beat_sec * 0.5)
        bar_idx = int(t // bar_sec) % 4
        sixteenth_idx = int(t // (beat_sec * 0.25)) % 4

        # Kick drum (punchy pitch-drop sine)
        kick_freq = 125.0 * math.exp(-beat_pos * 13.0) + 46.0
        kick_env = math.exp(-beat_pos * 9.5)
        kick = math.sin(math.tau * kick_freq * (t % beat_sec)) * kick_env * 0.72

        # Soft off-beat hi-hat tick
        raw_noise = rng.uniform(-1.0, 1.0)
        hat_lp = hat_lp * 0.55 + raw_noise * 0.45
        hat_hp = raw_noise - hat_lp
        off_phase = ((t + beat_sec * 0.5) % beat_sec) / beat_sec
        hat_env = math.exp(-off_phase * 42.0)
        hat = hat_hp * hat_env * 0.20

        # Warm pulsing synth bass (sidechained slightly away from kick)
        bf = bass_notes[bar_idx]
        sidechain = min(1.0, beat_pos * 3.2)
        bass_wave = (
            0.70 * math.sin(math.tau * bf * t)
            + 0.30 * math.sin(math.tau * bf * 2.0 * t)
        )
        bass = bass_wave * (0.45 + 0.55 * sidechain) * 0.50

        # Light tension broadcast pulse arp
        af = arp_notes[(bar_idx + sixteenth_idx) % 4]
        arp_env = math.exp(-eighth_pos * 10.0)
        arp = math.sin(math.tau * af * t) * arp_env * 0.14

        # Stereo spread on arp & hat
        mono = kick + bass
        l_val = mono + hat * 0.75 + arp * (0.9 if sixteenth_idx % 2 == 0 else 0.45)
        r_val = mono + hat * 1.15 + arp * (0.45 if sixteenth_idx % 2 == 0 else 0.9)

        # Master envelope
        env = 1.0
        if i < fade_in:
            env = i / max(1, fade_in)
        elif i > n - fade_out:
            env = max(0.0, (n - i) / max(1, fade_out))

        sl[i] = l_val * env * volume
        sr[i] = r_val * env * volume

    _write_stereo_wav(out_wav, sl, sr)


def generate_sfx_track(
    out_wav: Path,
    duration: float,
    transition_times: list[float],
    stat_pop_times: list[float],
    volume: float = 0.42,
) -> None:
    """
    Build a timed SFX track synced to scene cuts & key reveals:
    - t=0.05s: dramatic hook impact boom + sub drop
    - transition_times: crisp broadcast whoosh centered on each cut
    - stat_pop_times: subtle bright ping/pop on stat/climax reveals
    """
    n = int(SR * duration)
    sl = [0.0] * n
    sr = [0.0] * n
    rng = random.Random(77)

    # 1) Opening hook boom at t=0.04s
    boom_start = int(0.04 * SR)
    boom_len = min(int(0.65 * SR), n - boom_start)
    for k in range(max(0, boom_len)):
        dt = k / SR
        freq = 140.0 * math.exp(-dt * 6.5) + 38.0
        env = math.exp(-dt * 4.8) * (1.0 - math.exp(-dt * 140.0))
        hit = math.sin(math.tau * freq * dt) * env * 0.85
        punch = rng.uniform(-1.0, 1.0) * math.exp(-dt * 28.0) * 0.25
        idx = boom_start + k
        sl[idx] += (hit + punch) * volume
        sr[idx] += (hit + punch) * volume

    # 2) Fast broadcast whoosh at each scene cut
    whoosh_len = int(0.32 * SR)
    for ts in transition_times:
        start = max(0, int((ts - 0.16) * SR))
        end = min(n, start + whoosh_len)
        prev = 0.0
        for idx in range(start, end):
            u = (idx - start) / max(1, whoosh_len)
            env = math.sin(math.pi * u) ** 1.7
            # Band-swept filtered noise
            alpha = 0.08 + 0.36 * math.sin(math.pi * u)
            raw = rng.uniform(-1.0, 1.0)
            prev = prev * (1.0 - alpha) + raw * alpha
            pan_l = 1.0 - 0.45 * u
            pan_r = 0.55 + 0.45 * u
            val = prev * env * 0.55 * volume
            sl[idx] += val * pan_l
            sr[idx] += val * pan_r

    # 3) Subtle crisp stat/highlight chime
    pop_len = int(0.24 * SR)
    for ts in stat_pop_times:
        start = max(0, int(ts * SR))
        end = min(n, start + pop_len)
        for idx in range(start, end):
            dt = (idx - start) / SR
            env = math.exp(-dt * 16.0) * (1.0 - math.exp(-dt * 250.0))
            tone = (
                0.7 * math.sin(math.tau * 880.0 * dt)
                + 0.3 * math.sin(math.tau * 1318.5 * dt)
            ) * env * 0.22 * volume
            sl[idx] += tone
            sr[idx] += tone

    _write_stereo_wav(out_wav, sl, sr)
