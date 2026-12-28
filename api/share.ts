// api/share.ts
// Phase 3: Read-only shareable project link endpoint (/api/share).
// Swap the in-memory Map with Firestore / Supabase for persistent sharing.

const sharedProjects = new Map<string, any>();

export default async function handler(req: any, res: any) {
  res.setHeader("Access-Control-Allow-Origin", process.env.ALLOWED_ORIGIN || "*");
  res.setHeader("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
  res.setHeader("Access-Control-Allow-Headers", "Content-Type");

  if (req.method === "OPTIONS") return res.status(204).end();

  if (req.method === "POST") {
    const body = typeof req.body === "string" ? JSON.parse(req.body) : req.body;
    const shareId = `sh_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
    sharedProjects.set(shareId, { ...body, shareId, createdAt: new Date().toISOString() });
    const base = process.env.PUBLIC_APP_URL || "";
    return res.status(200).json({
      shareId,
      shareUrl: base ? `${base.replace(/\/+$/, "")}/#shareId=${shareId}` : null,
    });
  }

  if (req.method === "GET") {
    const shareId = String(req.query?.id || "");
    const item = sharedProjects.get(shareId);
    return item ? res.status(200).json(item) : res.status(404).json({ error: "Shared project not found" });
  }

  return res.status(405).json({ error: "Method not allowed" });
}
