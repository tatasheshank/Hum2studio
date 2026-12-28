# Hum2Studio — Implementation Plan

A responsive, mobile-first (plus tablet and desktop) voice-directed AI music producer agent that turns humming and beatboxing into multi-track studio arrangements.

## 1. Responsive Layout Strategy
- **Mobile (< 1024px):** Bottom tab navigation (`Capture`, `Timeline`, `Producer`, `Export`) with thumb-friendly transport controls and single-column scrollable panels.
- **Tablet & Desktop (>= 1024px):** Multi-column workspace with Voice Capture on the left, Multi-Track Timeline & Song Sections in the center, and AI Producer / Export on the right.

## 2. Core Audio Pipelines
1. **Hum-to-MIDI (Melody):** Record clean mono audio via Web Audio API, extract pitch contour using Spotify's **Basic Pitch** (`@spotify/basic-pitch` or ONNX Runtime Web), and quantize notes to the selected key and BPM.
2. **Beatbox-to-Drums (Rhythm):** Use transient/onset detection to slice vocal percussion hits and classify them into `Kick`, `Snare`, `Hi-Hat`, and `Percussion` on a 16-step MIDI grid.
3. **Metronome & Overdub Sync:** Auto-detect BPM from the first take and lock a click track so subsequent hum/beatbox layers stay in time.

## 3. Data Model (Arrangement JSON)
Every track, section (`Intro`, `Verse`, `Chorus`, `Outro`), instrument choice, BPM, key, and duration is stored in a single structured JSON blueprint so individual parts can be updated or re-rendered independently.

## 4. Optional Modes
- **Music Only (Default):** Clean studio workspace with flexible duration (`15s–240s`), song sections, and DAW-ready exports.
- **Score to Video (Optional):** Video rough-cut sync player with timestamped hit markers for filmmakers and editors.

## 5. Phased Roadmap
- **Phase 1 — Browser Prototype (Complete):** Responsive UI, Web Audio API synthesis, mic capture + live waveform, simulation fallbacks, song sections, local AI producer suggestions, and WAV/MIDI/JSON exports.
- **Phase 2 — Production ML & Backend:** Move Gemini API calls behind a serverless proxy, integrate real Basic Pitch + beatbox classifier workers, and add FluidSynth/SoundFont or cloud stem rendering.
- **Phase 3 — Global SaaS Launch:** Add user auth, cloud project persistence (Firestore), commercial-safe licensing terms, and Merchant of Record billing (Paddle / Lemon Squeezy).
