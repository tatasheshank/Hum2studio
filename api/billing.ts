// api/billing.ts
// Phase 3: Merchant of Record webhook handler (Lemon Squeezy / Paddle / Razorpay (UPI)).
// Verifies HMAC-SHA256 signature and updates user plan / render credits.

import crypto from "crypto";

function verifySignature(rawBody: string, signature: string, secret: string): boolean {
  if (!signature || !secret) return false;
  const expected = crypto.createHmac("sha256", secret).update(rawBody).digest("hex");
  const a = Buffer.from(expected, "utf8");
  const b = Buffer.from(signature, "utf8");
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}

export default async function handler(req: any, res: any) {
  if (req.method !== "POST") {
    return res.status(405).json({ error: "Method not allowed" });
  }

  const secret = process.env.BILLING_WEBHOOK_SECRET || "";
  const provider = (process.env.BILLING_PROVIDER || "lemonsqueezy").toLowerCase();
  const rawBody = typeof req.body === "string" ? req.body : JSON.stringify(req.body || {});
  const signature =
    req.headers["x-signature"] ||
    req.headers["paddle-signature"] ||
    req.headers["x-razorpay-signature"] ||
    "";

  if (secret && !verifySignature(rawBody, String(signature), secret)) {
    return res.status(401).json({ error: "Invalid webhook signature" });
  }

  try {
    const event = JSON.parse(rawBody);
    const eventName = event?.meta?.event_name || event?.event_type || "unknown";
    const userId =
      event?.meta?.custom_data?.user_id ||
      event?.data?.custom_data?.user_id ||
      null;

    // TODO: Connect Firestore / Supabase client to persist plan & credits
    const planUpdate = {
      provider,
      eventName,
      userId,
      updatedAt: new Date().toISOString(),
      status:
        eventName.includes("created") || eventName.includes("payment_success") || eventName.includes("activated")
          ? "pro_active"
          : eventName.includes("cancelled") || eventName.includes("expired")
          ? "free"
          : "unchanged",
    };

    return res.status(200).json({ received: true, planUpdate });
  } catch (err: any) {
    return res.status(400).json({ error: "Invalid payload", details: String(err?.message || err) });
  }
}
