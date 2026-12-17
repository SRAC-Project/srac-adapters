const MAX_BODY = 1024 * 1024;
const actions = new Set(["purchased", "changed", "cancelled"]);
const encoder = new TextEncoder();
const decoder = new TextDecoder("utf-8", { fatal: true });

async function readBody(request) {
  if (!request.body) return new Uint8Array();
  const reader = request.body.getReader();
  const chunks = [];
  let size = 0;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    size += value.length;
    if (size > MAX_BODY) {
      await reader.cancel();
      return null;
    }
    chunks.push(value);
  }
  const body = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {
    body.set(chunk, offset);
    offset += chunk.length;
  }
  return body;
}

export async function handle(request, env) {
  if (new URL(request.url).pathname !== "/marketplace/webhook") return new Response(null, { status: 404 });
  if (request.method !== "POST") return new Response(null, { status: 405, headers: { Allow: "POST" } });
  const secret = env.MARKETPLACE_WEBHOOK_SECRET;
  if (typeof secret !== "string" || encoder.encode(secret).length < 32) return new Response(null, { status: 503 });
  const signature = /^sha256=([0-9a-f]{64})$/i.exec(request.headers.get("x-hub-signature-256") ?? "");
  if (!signature) return new Response(null, { status: 401 });
  const body = await readBody(request);
  if (!body) return new Response(null, { status: 413 });
  const key = await crypto.subtle.importKey("raw", encoder.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["verify"]);
  const signatureBytes = Uint8Array.from(signature[1].match(/../g), (pair) => Number.parseInt(pair, 16));
  if (!(await crypto.subtle.verify("HMAC", key, signatureBytes, body))) return new Response(null, { status: 401 });
  if (request.headers.get("x-github-event") !== "marketplace_purchase") return new Response(null, { status: 204 });

  let payload;
  try {
    let encoded = decoder.decode(body);
    const contentType = request.headers.get("content-type")?.split(";", 1)[0].trim().toLowerCase();
    if (contentType === "application/x-www-form-urlencoded") {
      const values = new URLSearchParams(encoded).getAll("payload");
      if (values.length !== 1) return new Response(null, { status: 400 });
      encoded = values[0];
    } else if (contentType !== "application/json") {
      return new Response(null, { status: 415 });
    }
    payload = JSON.parse(encoded);
  } catch {
    return new Response(null, { status: 400 });
  }
  if (typeof payload?.action !== "string") return new Response(null, { status: 400 });
  if (!actions.has(payload.action)) return new Response(null, { status: 204 });
  const accountId = payload.marketplace_purchase?.account?.id;
  const planId = payload.marketplace_purchase?.plan?.id;
  const deliveryId = request.headers.get("x-github-delivery") ?? "";
  const effectiveAt = typeof payload.effective_date === "string" ? Date.parse(payload.effective_date) : NaN;
  if (!Number.isSafeInteger(accountId) || accountId <= 0 || !Number.isSafeInteger(planId) || planId <= 0 ||
      !Number.isFinite(effectiveAt) || !/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(deliveryId)) {
    return new Response(null, { status: 400 });
  }
  try {
    await env.MARKETPLACE_EVENTS.getByName("deliveries").record(
      deliveryId.toLowerCase(), accountId, planId, payload.action, new Date(effectiveAt).toISOString(),
    );
  } catch {
    return new Response(null, { status: 503 });
  }
  return new Response(null, { status: 204 });
}
