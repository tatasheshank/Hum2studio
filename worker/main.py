# worker/main.py
# FastAPI audio analysis + FluidSynth stem rendering worker for Hum2Studio.
# Endpoints:
#   GET  /health
#   POST /api/analyze/hum         -> Basic Pitch hum-to-MIDI (with librosa.pyin fallback)
#   POST /api/analyze/beatbox     -> Onset detection + 16-step drum grid classification
#   POST /api/render              -> Queue multi-track WAV / stem / MIDI render job
#   GET  /api/render/{job_id}     -> Poll render status & download URLs
#   GET  /api/files/{job_id}/{fn} -> Serve rendered artifacts locally (fallback when no S3/R2)

import os
import uuid
import shutil
import subprocess
import tempfile
from typing import List, Dict, Any, Optional

import numpy as np
import librosa
from fastapi import FastAPI, File, Form, UploadFile, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

try:
    from basic_pitch.inference import predict
    from basic_pitch import ICASSP_2022_MODEL_PATH
    HAS_BASIC_PITCH = True
except Exception:
    HAS_BASIC_PITCH = False

try:
    import mido
    HAS_MIDO = True
except Exception:
    HAS_MIDO = False

app = FastAPI(title="Hum2Studio Audio & Render Worker", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("ALLOWED_ORIGINS", "*").split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

RENDER_DIR = os.getenv("RENDER_DIR", os.path.join(tempfile.gettempdir(), "hum2studio_renders"))
os.makedirs(RENDER_DIR, exist_ok=True)
SOUNDFONT_PATH = os.getenv("SOUNDFONT_PATH", "/usr/share/sounds/sf2/FluidR3_GM.sf2")
# Override specific instruments with custom licensed regional .sf2 banks when mounted on the worker
REGIONAL_SOUNDFONT_MAP: Dict[str, str] = {
    "Bansuri (Bamboo Flute)": os.getenv("SF2_BANSURI", SOUNDFONT_PATH),
    "Sitar": os.getenv("SF2_SITAR", SOUNDFONT_PATH),
    "Tabla / Percussion": os.getenv("SF2_TABLA", SOUNDFONT_PATH),
    "Dholak / Tabla Kit": os.getenv("SF2_TABLA", SOUNDFONT_PATH),
}
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")
# The worker is public: cap recording uploads
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "10")) * 1024 * 1024

JOBS: Dict[str, Dict[str, Any]] = {}

KEY_ROOTS = {
    "C Major": 0, "C# Major": 1, "D Major": 2, "Eb Major": 3, "E Major": 4, "F Major": 5, "F# Major": 6, "G Major": 7, "Ab Major": 8, "A Major": 9, "Bb Major": 10, "B Major": 11,
    "C Minor": 0, "C# Minor": 1, "D Minor": 2, "Eb Minor": 3, "E Minor": 4, "F Minor": 5, "F# Minor": 6, "G Minor": 7, "Ab Minor": 8, "A Minor": 9, "Bb Minor": 10, "B Minor": 11,
}
MAJOR_SCALE = {0, 2, 4, 5, 7, 9, 11}
MINOR_SCALE = {0, 2, 3, 5, 7, 8, 10}

# Map frontend instrument names to GM program numbers (0-indexed)
GM_PROGRAM_MAP: Dict[str, int] = {
    "Grand Piano": 0, "Warm Piano": 1, "Warm Rhodes": 4, "Electric Organ": 16,
    "Clavinet": 7, "Harpsichord": 6, "Lo-Fi Felt Piano": 0, "Music Box": 10,
    "Marimba / Kalimba": 12, "Acoustic Guitar": 25, "Nylon Classical Guitar": 24,
    "Clean Electric Guitar": 27, "Overdriven Lead Guitar": 29, "Ukulele": 24,
    "Fingered Bass": 33, "Sub Bass": 33, "Synth Bass": 38,
    "Cinematic Strings": 48, "Solo Violin": 40, "Solo Cello": 42,
    "Pizzicato Strings": 45, "Harp": 46, "Solo Flute": 73,
    "Bansuri (Bamboo Flute)": 73, "Pan Flute": 75, "Saxophone": 65,
    "Trumpet": 56, "French Horn": 60, "Harmonica": 22,
    "Sitar": 104, "Veena": 104, "Santoor": 15, "Shehnai": 68,
    "Analog Synth": 81, "Warm Pad": 89, "Pluck Synth": 82, "Arp Synth": 80,
    "Choir Pad": 52, "8-Bit Chiptune": 80, "Rhodes Bed": 4, "Deep String Pad": 48,
}


async def read_capped(upload: UploadFile) -> bytes:
    data = await upload.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Recording is too large")
    return data


def snap_midi_to_key(midi_note: float, key_name: str) -> int:
    root = KEY_ROOTS.get(key_name, 2)
    scale = MINOR_SCALE if "Minor" in key_name else MAJOR_SCALE
    best = int(round(midi_note))
    min_diff = 99.0
    for m in range(int(np.floor(midi_note)) - 2, int(np.ceil(midi_note)) + 3):
        if (m - root) % 12 in scale:
            diff = abs(m - midi_note)
            if diff < min_diff:
                min_diff = diff
                best = m
    return best


def convert_to_wav(input_path: str, output_path: str, sample_rate: int = 22050) -> None:
    cmd = ["ffmpeg", "-y", "-i", input_path, "-af", "highpass=f=80,lowpass=f=3200", "-ac", "1", "-ar", str(sample_rate), output_path]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        raise HTTPException(status_code=400, detail=f"ffmpeg conversion failed: {proc.stderr.decode(errors='ignore')[:300]}")


def fallback_yin_notes(wav_path: str, key_name: str, snap_key: bool) -> List[Dict[str, Any]]:
    y, sr = librosa.load(wav_path, sr=22050, mono=True)
    f0, voiced_flag, _ = librosa.pyin(y, fmin=75, fmax=1050, sr=sr)
    hop_sec = 512 / sr
    notes: List[Dict[str, Any]] = []
    cur = None
    for idx, (freq, voiced) in enumerate(zip(f0, voiced_flag)):
        t = idx * hop_sec
        if not voiced or freq is None or np.isnan(freq):
            if cur:
                notes.append(cur)
                cur = None
            continue
        midi_val = float(librosa.hz_to_midi(freq))
        pitch = snap_midi_to_key(midi_val, key_name) if snap_key else int(round(midi_val))
        pitch = max(40, min(88, pitch))
        if cur is None:
            cur = {"pitch": pitch, "start": t, "dur": hop_sec}
        elif cur["pitch"] == pitch:
            cur["dur"] += hop_sec
        else:
            notes.append(cur)
            cur = {"pitch": pitch, "start": t, "dur": hop_sec}
    if cur:
        notes.append(cur)
    clean = [n for n in notes if n["dur"] >= 0.085]
    if not clean:
        return []
    offset = clean[0]["start"]
    return [
        {"pitch": int(n["pitch"]), "start": round(float(n["start"] - offset), 2), "dur": round(float(max(0.12, n["dur"])), 2)}
        for n in clean
    ]


class Blueprint(BaseModel):
    title: str = "Evening Breeze"
    bpm: float = 96
    key: str = "D Minor"
    durationSeconds: float = 60
    mode: str = "music"
    timingFeel: str = "tight"
    sections: List[Dict[str, Any]] = []
    tracks: List[Dict[str, Any]] = []


def build_track_midi(track: Dict[str, Any], bpm: float, duration_s: float, out_path: str, timing_feel: str = "tight", melodic_channel: int = 0) -> None:
    mid = mido.MidiFile(ticks_per_beat=480)
    tr = mido.MidiTrack()
    mid.tracks.append(tr)
    tempo = mido.bpm2tempo(max(50, min(200, bpm)))
    tr.append(mido.MetaMessage("set_tempo", tempo=tempo, time=0))

    role = track.get("role", "melody")
    instrument = track.get("instrument", "Warm Piano")
    channel = 9 if role == "drums" else melodic_channel
    if role != "drums":
        tr.append(mido.Message("program_change", program=GM_PROGRAM_MAP.get(instrument, 0), channel=channel, time=0))

    events = []  # (time_sec, is_on, note, vel)
    # The app sends the exact events it plays. Older payloads without them are generated from clips below.
    client_events = track.get("events")
    for e in client_events or []:
        start = float(e.get("start", 0))
        if start >= duration_s:
            continue
        end = min(duration_s, start + float(e.get("dur", 0.12)))
        events.append((start, True, int(e.get("pitch", 60)), max(1, min(127, int(e.get("vel", 90))))))
        events.append((end, False, int(e.get("pitch", 60)), 0))

    clips = [] if client_events is not None else (track.get("clips") or [{"start": 0, "end": duration_s}])
    beat_dur = 60.0 / max(50, bpm)
    notes = track.get("notes") or [{"pitch": 62, "start": 0, "dur": 0.5}, {"pitch": 65, "start": 0.5, "dur": 0.5}]
    beat_grid = track.get("beatGrid") or {}
    drum_notes = {"kick": 36, "snare": 38, "hat": 42, "perc": 60}

    for clip in clips:
        c_start = float(clip.get("start", 0))
        c_end = min(duration_s, float(clip.get("end", duration_s)))
        t = c_start
        b = 0
        while t < c_end:
            if role == "drums":
                step = b % 16
                for k, midi_n in drum_notes.items():
                    row = beat_grid.get(k) or []
                    if step < len(row) and row[step]:
                        events.append((t, True, midi_n, 100))
                        events.append((min(c_end, t + 0.12), False, midi_n, 0))
            else:
                n = notes[b % len(notes)]
                pitch = int(n.get("pitch", 62))
                if role == "bass":
                    pitch = max(28, pitch - 24)
                dur = min(c_end - t, max(0.15, float(n.get("dur", beat_dur * 0.85))))
                swing = (beat_dur * 0.14) if (timing_feel == "swing" and b % 2 == 1) else 0.0
                events.append((t + swing, True, pitch, 92 if role == "melody" else 72))
                events.append((t + swing + dur, False, pitch, 0))
            t += beat_dur if role != "pad" else beat_dur * 2
            b += 1

    events.sort(key=lambda e: (e[0], 0 if not e[1] else 1))
    last_tick = 0
    for ev_t, is_on, note, vel in events:
        tick = int(round((ev_t / beat_dur) * 480))
        delta = max(0, tick - last_tick)
        last_tick = tick
        tr.append(mido.Message("note_on" if is_on else "note_off", note=max(0, min(127, note)), velocity=vel, channel=channel, time=delta))
    mid.save(out_path)


def run_render_job(job_id: str, bp: Dict[str, Any]) -> None:
    job_dir = os.path.join(RENDER_DIR, job_id)
    os.makedirs(job_dir, exist_ok=True)
    try:
        JOBS[job_id]["status"] = "rendering"
        if not HAS_MIDO:
            raise RuntimeError("mido is not installed on worker")
        if not shutil.which("fluidsynth") or not os.path.exists(SOUNDFONT_PATH):
            raise RuntimeError(f"fluidsynth or SoundFont missing ({SOUNDFONT_PATH})")

        bpm = float(bp.get("bpm", 96))
        dur = min(240.0, float(bp.get("durationSeconds", 60)))
        tracks = bp.get("tracks", [])
        any_solo = any(t.get("solo") for t in tracks)
        stems_urls: Dict[str, str] = {}
        stem_files: List[str] = []

        # Build combined MIDI
        combined_midi = os.path.join(job_dir, "arrangement.mid")
        master_mid = mido.MidiFile(ticks_per_beat=480)

        melodic_channels = [c for c in range(16) if c != 9]
        melodic_count = 0
        for idx, t in enumerate(tracks):
            if (any_solo and not t.get("solo")) or (not any_solo and t.get("muted")):
                continue
            safe_name = f"stem_{idx}_{''.join(c for c in t.get('name', 'track') if c.isalnum() or c == '_').lower()}"
            midi_path = os.path.join(job_dir, f"{safe_name}.mid")
            wav_path = os.path.join(job_dir, f"{safe_name}.wav")
            channel = melodic_channels[melodic_count % len(melodic_channels)]
            if t.get("role") != "drums":
                melodic_count += 1
            build_track_midi(t, bpm, dur, midi_path, bp.get("timingFeel", "tight"), channel)
            tmp_m = mido.MidiFile(midi_path)
            if tmp_m.tracks:
                master_mid.tracks.append(tmp_m.tracks[0])

            proc = subprocess.run(
                ["fluidsynth", "-ni", REGIONAL_SOUNDFONT_MAP.get(t.get("instrument", ""), SOUNDFONT_PATH), midi_path, "-F", wav_path, "-r", "44100"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE
            )
            if proc.returncode != 0:
                raise RuntimeError(f"FluidSynth failed on {safe_name}: {proc.stderr.decode(errors='ignore')[:200]}")

            stem_files.append(wav_path)
            stems_urls[t.get("name", safe_name)] = f"{PUBLIC_BASE_URL}/api/files/{job_id}/{safe_name}.wav"

        master_mid.save(combined_midi)
        master_wav = os.path.join(job_dir, "master.wav")

        if stem_files:
            inputs = []
            for sf in stem_files:
                inputs.extend(["-i", sf])
            filter_str = f"amix=inputs={len(stem_files)}:duration=longest:dropout_transition=2,alimiter=limit=0.95"
            proc = subprocess.run(
                ["ffmpeg", "-y", *inputs, "-filter_complex", filter_str, master_wav],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE
            )
            if proc.returncode != 0:
                shutil.copy2(stem_files[0], master_wav)

        JOBS[job_id].update({
            "status": "done",
            "masterUrl": f"{PUBLIC_BASE_URL}/api/files/{job_id}/master.wav" if os.path.exists(master_wav) else None,
            "midiUrl": f"{PUBLIC_BASE_URL}/api/files/{job_id}/arrangement.mid",
            "stems": stems_urls,
        })
    except Exception as exc:
        JOBS[job_id].update({"status": "error", "error": str(exc)})


@app.get("/health")
def health():
    return {
        "status": "ok",
        "basicPitch": HAS_BASIC_PITCH,
        "mido": HAS_MIDO,
        "fluidsynth": bool(shutil.which("fluidsynth")),
        "soundfontPresent": os.path.exists(SOUNDFONT_PATH),
    }


@app.post("/api/analyze/hum")
async def analyze_hum(
    audio: UploadFile = File(...),
    key: str = Form("D Minor"),
    bpm: float = Form(96.0),
    snapKey: bool = Form(True),
):
    suffix = os.path.splitext(audio.filename or "take.webm")[1] or ".webm"
    with tempfile.TemporaryDirectory() as tmp:
        raw_path = os.path.join(tmp, f"input{suffix}")
        wav_path = os.path.join(tmp, "mono.wav")
        with open(raw_path, "wb") as f:
            f.write(await read_capped(audio))
        convert_to_wav(raw_path, wav_path, sample_rate=22050)
        y, sr = librosa.load(wav_path, sr=22050, mono=True)
        tempo_arr, _ = librosa.beat.beat_track(y=y, sr=sr)
        detected_bpm = float(np.atleast_1d(tempo_arr)[0]) if len(np.atleast_1d(tempo_arr)) else bpm
        if detected_bpm < 50 or detected_bpm > 200:
            detected_bpm = bpm

        if HAS_BASIC_PITCH:
            _, _, note_events = predict(wav_path, ICASSP_2022_MODEL_PATH)
            notes = []
            for start_t, end_t, pitch, _, _ in note_events:
                if end_t - start_t < 0.08:
                    continue
                q_pitch = snap_midi_to_key(float(pitch), key) if snapKey else int(round(pitch))
                notes.append({"pitch": max(40, min(88, q_pitch)), "start": round(float(start_t), 2), "dur": round(float(max(0.12, end_t - start_t)), 2)})
            notes.sort(key=lambda n: n["start"])
            if notes:
                offset = notes[0]["start"]
                for n in notes:
                    n["start"] = round(n["start"] - offset, 2)
            engine = "basic_pitch"
        else:
            notes = fallback_yin_notes(wav_path, key, snapKey)
            engine = "librosa_pyin_fallback"

        return {"engine": engine, "notes": notes, "detectedBpm": round(detected_bpm), "key": key}


@app.post("/api/analyze/beatbox")
async def analyze_beatbox(audio: UploadFile = File(...), bpm: float = Form(96.0)):
    suffix = os.path.splitext(audio.filename or "beat.webm")[1] or ".webm"
    with tempfile.TemporaryDirectory() as tmp:
        raw_path = os.path.join(tmp, f"input{suffix}")
        wav_path = os.path.join(tmp, "mono.wav")
        with open(raw_path, "wb") as f:
            f.write(await read_capped(audio))
        convert_to_wav(raw_path, wav_path, sample_rate=22050)
        y, sr = librosa.load(wav_path, sr=22050, mono=True)
        if len(y) == 0:
            raise HTTPException(status_code=400, detail="Empty audio upload")
        steps = 16
        step_len = max(1, len(y) // steps)
        rms_vals, zcr_vals, cent_vals = [], [], []
        for s in range(steps):
            seg = y[s * step_len : min(len(y), (s + 1) * step_len)]
            if len(seg) < 32:
                rms_vals.append(0.0); zcr_vals.append(0.0); cent_vals.append(0.0)
                continue
            rms_vals.append(float(np.sqrt(np.mean(seg ** 2))))
            zcr_vals.append(float(np.mean(librosa.feature.zero_crossing_rate(y=seg))))
            cent_vals.append(float(np.mean(librosa.feature.spectral_centroid(y=seg, sr=sr))))
        thres = max(0.015, float(np.mean(rms_vals)) * 0.72)
        grid = {"kick": [0]*steps, "snare": [0]*steps, "hat": [0]*steps, "perc": [0]*steps}
        for s in range(steps):
            if rms_vals[s] > thres:
                c, z = cent_vals[s], zcr_vals[s]
                if c < 900 and z < 0.08: grid["kick"][s] = 1
                elif c < 2200: grid["snare"][s] = 1
                elif c < 3600: grid["perc"][s] = 1
                else: grid["hat"][s] = 1
        return {"beatGrid": grid, "bpm": round(bpm)}


@app.post("/api/render")
def queue_render(bp: Blueprint, background_tasks: BackgroundTasks):
    job_id = f"job_{uuid.uuid4().hex[:10]}"
    JOBS[job_id] = {"jobId": job_id, "status": "queued"}
    background_tasks.add_task(run_render_job, job_id, bp.model_dump())
    return {"jobId": job_id, "status": "queued"}


@app.get("/api/render/{job_id}")
def get_render_status(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Render job not found")
    return job


@app.get("/api/files/{job_id}/{filename}")
def download_rendered_file(job_id: str, filename: str):
    safe_name = os.path.basename(filename)
    path = os.path.join(RENDER_DIR, job_id, safe_name)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(path, filename=safe_name)
