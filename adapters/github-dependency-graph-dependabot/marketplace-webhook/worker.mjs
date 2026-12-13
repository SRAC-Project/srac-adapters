import { DurableObject } from "cloudflare:workers";
import { handle } from "./handler.mjs";

const DAY = 24 * 60 * 60 * 1000;
const EVENT_RETENTION = 90 * DAY;

export class MarketplaceEvents extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.sql = ctx.storage.sql;
    this.sql.exec(`CREATE TABLE IF NOT EXISTS marketplace_deliveries (
      delivery_id TEXT PRIMARY KEY NOT NULL,
      account_id INTEGER NOT NULL,
      plan_id INTEGER NOT NULL,
      action TEXT NOT NULL,
      effective_at TEXT NOT NULL,
      received_at INTEGER NOT NULL
    )`);
    this.sql.exec("CREATE INDEX IF NOT EXISTS marketplace_received_at ON marketplace_deliveries(received_at)");
  }

  async record(deliveryId, accountId, planId, action, effectiveAt) {
    const now = Date.now();
    if (await this.ctx.storage.getAlarm() === null) await this.ctx.storage.setAlarm(now + DAY);
    this.sql.exec(`INSERT INTO marketplace_deliveries VALUES (?, ?, ?, ?, ?, ?)
      ON CONFLICT(delivery_id) DO NOTHING`, deliveryId, accountId, planId, action, effectiveAt, now);
  }

  async alarm() {
    const now = Date.now();
    this.sql.exec("DELETE FROM marketplace_deliveries WHERE received_at < ?", now - EVENT_RETENTION);
    if (this.sql.exec("SELECT 1 FROM marketplace_deliveries LIMIT 1").toArray().length) {
      await this.ctx.storage.setAlarm(now + DAY);
    }
  }
}

export default { fetch: handle };
