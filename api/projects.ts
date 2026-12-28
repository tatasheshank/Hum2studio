// api/projects.ts
// Phase 3: Cloud project persistence API for Hum2Studio Arrangement JSON blueprints.
// Swap the in-memory Map with Firestore or Supabase in production.

const projectStore = new Map<string, any>();

export default async function handler(req: any, res: any) {
  res.setHeader("Access-Control-Allow-Origin", process.env.ALLOWED_ORIGIN || "*");
  res.setHeader("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS");
  res.setHeader("Access-Control-Allow-Headers", "Content-Type, Authorization");

  if (req.method === "OPTIONS") return res.status(204).end();

  const userId = String(req.headers["x-user-id"] || req.query?.userId || "demo-user");

  if (req.method === "GET") {
    const id = req.query?.id ? String(req.query.id) : null;
    if (id) {
      const item = projectStore.get(`${userId}:${id}`);
      return item ? res.status(200).json(item) : res.status(404).json({ error: "Project not found" });
    }
    const items = Array.from(projectStore.entries())
      .filter(([k]) => k.startsWith(`${userId}:`))
      .map(([, v]) => v);
    return res.status(200).json({ projects: items });
  }

  if (req.method === "POST") {
    const body = typeof req.body === "string" ? JSON.parse(req.body) : req.body;
    const id = String(body?.id || `proj_${Date.now()}`);
    const record = {
      ...body,
      id,
      userId,
      updatedAt: new Date().toISOString(),
    };
    projectStore.set(`${userId}:${id}`, record);
    return res.status(200).json(record);
  }

  if (req.method === "DELETE") {
    const id = String(req.query?.id || "");
    if (!id) return res.status(400).json({ error: "Project id required" });
    projectStore.delete(`${userId}:${id}`);
    return res.status(200).json({ deleted: true, id });
  }

  return res.status(405).json({ error: "Method not allowed" });
}
