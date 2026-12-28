// api/producer.ts
// Serverless AI Producer proxy for Hum2Studio (Vercel Functions / Netlify / Node runtime).
// Keeps GROQ_API_KEY off the browser client and returns structured JSON for one-click apply.

export interface ProducerRequest {
  prompt: string;
  blueprint?: {
    title?: string;
    bpm?: number;
    key?: string;
    durationSeconds?: number;
    sections?: Array<{ id: string; name: string; start: number; end: number }>;
    tracks?: Array<{ id: string; name: string; role: string; instrument: string }>;
  };
}

const CORS_HEADERS: Record<string, string> = {
  "Access-Control-Allow-Origin": process.env.ALLOWED_ORIGIN || "*",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, Authorization",
};

const SYSTEM_INSTRUCTION = `You are the AI Music Producer inside Hum2Studio.
Given a user's mood/arrangement prompt and their current Arrangement JSON, return ONLY valid JSON with:
{
  "bpm": number (between 55 and 180),
  "key": string (one of: "C Major", "A Minor", "D Minor", "E Minor", "G Major", "F Minor"),
  "summary": string (2 concise, practical sentences describing how to arrange the track),
  "lead": string (melodic instrument name, e.g. "Solo Flute", "Bansuri (Bamboo Flute)", "Acoustic Guitar", "Warm Piano", "Cinematic Strings", "Sitar", "Analog Synth"),
  "drums": string (kit name, e.g. "Indie Drum Kit", "Lo-Fi Brush Kit", "Electronic 808 Kit", "Tabla / Percussion", "Dholak / Tabla Kit"),
  "pad": string (harmonic bed name, e.g. "Warm Piano", "Warm Rhodes", "Warm Pad", "Deep String Pad", "Choir Pad")
}`;

export default async function handler(req: any, res: any) {
  if (req.method === "OPTIONS") {
    Object.entries(CORS_HEADERS).forEach(([k, v]) => res.setHeader(k, v));
    return res.status(204).end();
  }

  Object.entries(CORS_HEADERS).forEach(([k, v]) => res.setHeader(k, v));

  if (req.method !== "POST") {
    return res.status(405).json({ error: "Method not allowed" });
  }

  const apiKey = process.env.GROQ_API_KEY;
  if (!apiKey) {
    return res.status(500).json({ error: "Missing GROQ_API_KEY on server" });
  }

  try {
    const body: ProducerRequest = typeof req.body === "string" ? JSON.parse(req.body) : req.body;
    const userPrompt = (body?.prompt || "").trim();
    if (!userPrompt) {
      return res.status(400).json({ error: "Prompt is required" });
    }
    // This endpoint is public: cap what one request can send to Groq
    if (userPrompt.length > 1000 || JSON.stringify(body.blueprint || {}).length > 100_000) {
      return res.status(413).json({ error: "Request too large" });
    }

    const model = process.env.GROQ_MODEL || "openai/gpt-oss-120b";

    // Send only what the producer needs: the free plan caps tokens per minute
    const bp = body.blueprint || {};
    const currentProject = {
      title: bp.title,
      bpm: bp.bpm,
      key: bp.key,
      durationSeconds: bp.durationSeconds,
      sections: (bp.sections || []).map((s) => ({ name: s.name, start: s.start, end: s.end })),
      tracks: (bp.tracks || []).map((t) => ({ name: t.name, role: t.role, instrument: t.instrument })),
    };

    const payload = {
      model,
      messages: [
        { role: "system", content: SYSTEM_INSTRUCTION },
        { role: "user", content: JSON.stringify({ prompt: userPrompt, currentProject }) },
      ],
      response_format: { type: "json_object" },
      temperature: 0.6,
      max_completion_tokens: 1024,
      ...(model.startsWith("openai/gpt-oss") ? { reasoning_effort: "low" } : {}),
    };

    const apiRes = await fetch("https://api.groq.com/openai/v1/chat/completions", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${apiKey}` },
      body: JSON.stringify(payload),
    });

    if (!apiRes.ok) {
      const errText = await apiRes.text();
      return res.status(apiRes.status).json({ error: "Groq API error", details: errText });
    }

    const data = await apiRes.json();
    const rawText = data?.choices?.[0]?.message?.content || "{}";
    const suggestion = JSON.parse(rawText);

    return res.status(200).json({
      bpm: Number(suggestion.bpm) || 96,
      key: suggestion.key || "D Minor",
      summary: suggestion.summary || "Keep the lead clear and support it with soft harmonic chords.",
      lead: suggestion.lead || "Solo Flute",
      drums: suggestion.drums || "Indie Drum Kit",
      pad: suggestion.pad || "Warm Piano",
    });
  } catch (err: any) {
    return res.status(500).json({ error: "Failed to generate suggestion", details: String(err?.message || err) });
  }
}
