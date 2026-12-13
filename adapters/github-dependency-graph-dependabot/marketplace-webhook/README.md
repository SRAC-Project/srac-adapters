# SRAC GitHub Marketplace webhook

The Worker receives signed GitHub Marketplace plan events at `/marketplace/webhook`. It accepts JSON and GitHub's URL-encoded `payload` format. It records purchase, change, and cancellation events once per delivery ID in a SQLite-backed Durable Object.

The event store holds delivery, account, and plan IDs and the event and receipt times. It removes records older than 90 days during daily cleanup. The handler does not persist raw payloads or email addresses. The local exporter and this Worker have separate credentials and data stores. See the [privacy policy](../PRIVACY.md).

## Test and deploy

Run `node --test handler.test.mjs` with Node.js 22 or newer. Deploy `wrangler.toml` with Wrangler to the project Cloudflare account. Set the `MARKETPLACE_WEBHOOK_SECRET` as an encrypted Worker secret, using the same value as the webhook on the Marketplace listing. Configure GitHub to use the Worker URL with the `/marketplace/webhook` path and leave certificate verification enabled.

The receiver acknowledges a valid signed ping with HTTP 204, rejects an unsigned request with HTTP 401, and responds with HTTP 503 if it cannot persist a plan event. Check Marketplace Recent Deliveries after a draft plan test. [GitHub webhook setup](https://docs.github.com/en/apps/github-marketplace/listing-an-app-on-github-marketplace/configuring-a-webhook-to-notify-you-of-plan-changes)
