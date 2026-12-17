import assert from "node:assert/strict";
import { createHmac, randomUUID } from "node:crypto";
import { test } from "node:test";
import { handle } from "./handler.mjs";

const secret = "synthetic-webhook-secret-for-local-tests";

function makeRequest({ action = "purchased", event = "marketplace_purchase", signer = secret, id = randomUUID(), form = false } = {}) {
  const json = JSON.stringify({ action, effective_date: "2026-12-12T21:00:00Z",
    marketplace_purchase: { account: { id: 101, email: "example@example.invalid" }, plan: { id: 202 } } });
  const body = form ? new URLSearchParams({ payload: json }).toString() : json;
  return new Request("https://srac.invalid/marketplace/webhook", {
    method: "POST", body, headers: { "x-github-event": event, "x-github-delivery": id,
      "content-type": form ? "application/x-www-form-urlencoded" : "application/json",
      "x-hub-signature-256": `sha256=${createHmac("sha256", signer).update(body).digest("hex")}` },
  });
}

test("accepts signed lifecycle events and forwards only the necessary event fields", async () => {
  const stored = [];
  const env = { MARKETPLACE_WEBHOOK_SECRET: secret,
    MARKETPLACE_EVENTS: { getByName: () => ({ record: (...fields) => stored.push(fields) }) } };
  for (const action of ["purchased", "changed", "cancelled"]) {
    const id = randomUUID();
    assert.equal((await handle(makeRequest({ action, id }), env)).status, 204);
    assert.deepEqual(stored.at(-1), [id, 101, 202, action, "2026-12-12T21:00:00.000Z"]);
  }
});

test("accepts GitHub's signed form encoding", async () => {
  const stored = [];
  const env = { MARKETPLACE_WEBHOOK_SECRET: secret,
    MARKETPLACE_EVENTS: { getByName: () => ({ record: (...fields) => stored.push(fields) }) } };
  const id = randomUUID();
  assert.equal((await handle(makeRequest({ form: true, id }), env)).status, 204);
  assert.deepEqual(stored[0], [id, 101, 202, "purchased", "2026-12-12T21:00:00.000Z"]);
});

test("rejects a bad signature, acknowledges signed ping and ignores a pending change", async () => {
  const env = { MARKETPLACE_WEBHOOK_SECRET: secret };
  assert.equal((await handle(makeRequest({ signer: "wrong-key" }), env)).status, 401);
  assert.equal((await handle(makeRequest({ event: "ping" }), env)).status, 204);
  assert.equal((await handle(makeRequest({ action: "pending_change" }), env)).status, 204);
});

test("returns 503 if the event could not be persisted", async () => {
  const env = { MARKETPLACE_WEBHOOK_SECRET: secret,
    MARKETPLACE_EVENTS: { getByName: () => ({ record: () => { throw Error("unavailable"); } }) } };
  assert.equal((await handle(makeRequest(), env)).status, 503);
});
