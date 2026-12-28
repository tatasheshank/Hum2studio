# Hum2Studio — Complete Project (Phases 1, 2 & 3)

## Folder Structure
- `frontend/`: Installable PWA ready for **GitHub Pages** (`index.html`, `manifest.json`, `sw.js`, `icon-192.png`, `icon-512.png`, `README.md`, `hum_to_studio_implementation_plan.md`).
- `api/`: Serverless endpoints ready for **Vercel / Netlify / Node**:
  - `producer.ts`: Gemini AI Producer proxy (`GEMINI_API_KEY` stays server-side).
  - `projects.ts`: Cloud project CRUD stub (swap in-memory Map for Firestore/Supabase).
  - `billing.ts`: Lemon Squeezy / Paddle HMAC-verified webhook handler.
- `worker/`: Containerized **FastAPI** audio service (`main.py`, `requirements.txt`, `Dockerfile`):
  - `POST /api/analyze/hum` (Basic Pitch + `librosa.pyin` fallback)
  - `POST /api/analyze/beatbox` (16-step spectral drum classifier)
  - `POST /api/render` & `GET /api/render/{job_id}` (FluidSynth + `mido` + `ffmpeg` master & stem WAV rendering)
- `LICENSE-COMMERCIAL.md`: Draft commercial-safe export license terms.

## Quick Deploy Order
1. **Frontend (GitHub Pages):** Upload everything inside `frontend/` to your `hum2studio` repo root (`main` branch).
2. **Serverless API (Vercel):** Deploy `api/` with `GEMINI_API_KEY`, `ALLOWED_ORIGIN`, and `BILLING_WEBHOOK_SECRET`.
3. **Audio & Render Worker (Fly.io / Railway / Cloud Run):**
   ```bash
   cd worker
   docker build -t hum2studio-worker .
   docker run -p 8000:8000 -e PUBLIC_BASE_URL=https://your-worker-url hum2studio-worker
   ```
4. **Connect them:** Open Hum2Studio → tap **⚙ Backend** in the top bar → paste your API URL and Worker URL → **Save Endpoints**.
