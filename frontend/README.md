# Hum2Studio

A mobile-first, browser-based **voice-directed music creation studio**. Hum a melody or beatbox a rhythm, arrange it across song sections (`Intro`, `Verse`, `Chorus`, `Outro`), get AI instrument recommendations, and export **Master WAV**, **MIDI (`.mid`)**, or the structured **Arrangement JSON**.

## Modes
- **Music Only (Default):** Clean studio workspace with flexible duration (`15s–240s`), metronome, multi-track timeline, and song sections.
- **Score to Video (Optional):** Toggle on to reveal a rough-cut video sync player with timestamped hit markers.

## Core Features
- **Voice Capture Studio:** Browser mic capture (`MediaRecorder` + live waveform) with simulation fallbacks, Hum-to-MIDI pitch extraction, and Beatbox-to-Drums 16-step groove preview.
- **Multi-Track Timeline & Playback:** Web Audio API synthesis, per-track Mute/Solo/Volume, and color-coded song sections.
- **AI Producer:** Mood/instrument prompts with structured arrangement suggestions (includes local fallbacks when no API key is configured).
- **Export Studio:** Offline Master WAV rendering, Standard MIDI File (`.mid`) export, and live Arrangement JSON blueprint.

## Running Locally
Open `index.html` directly in a modern browser, or serve the folder over HTTPS/localhost (required for microphone access):

```bash
npx serve .
```

## Deploying to GitHub Pages
1. Create a public GitHub repository named `hum2studio`.
2. Upload `index.html`, `README.md`, and `hum_to_studio_implementation_plan.md`.
3. Go to **Settings -> Pages -> Build and deployment -> Source: Deploy from a branch**.
4. Select **`main`** and **`/ (root)`**, then click **Save**.
5. Your app will be live at `https://<your-username>.github.io/hum2studio/`.

## Roadmap
See [`hum_to_studio_implementation_plan.md`](./hum_to_studio_implementation_plan.md) for the full production architecture (Basic Pitch hum-to-MIDI, beatbox drum classifier, serverless AI proxy, and backend sample rendering).

## Install as a Mobile App (PWA)
Hum2Studio includes a `manifest.json`, service worker (`sw.js`), and app icons (`icon-192.png`, `icon-512.png`) so it installs fullscreen on Android and iOS without an app store:
- **Android (Chrome):** Open your deployed HTTPS URL → tap **Install** in the top bar (or Chrome menu **⋮ → Install app**).
- **iOS (Safari):** Open your deployed HTTPS URL → tap **Share** → **Add to Home Screen**.
