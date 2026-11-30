// Meso Tracker Discord proxy (Cloudflare Worker).
// Discord sometimes blocks the shared IP addresses of hosts like Render; the licence server then sends its Discord API calls here
// (DISCORD_API_BASE = https://<this worker>/api/v10) and this Worker forwards them to discord.com from Cloudflare's network.
// It forwards ONLY to https://discord.com/api/v10/..., ONLY with the right X-Proxy-Key (Worker secret PROXY_KEY = Render's DISCORD_PROXY_KEY),
// and only the headers Discord needs. Responses (status, body, rate-limit headers) come back unchanged. Anything else gets a plain 404.

const FORWARD_HEADERS = ["authorization", "content-type", "user-agent", "x-audit-log-reason"];

function sameKey(a, b) {
  if (!a || !b || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (!sameKey(request.headers.get("X-Proxy-Key") || "", env.PROXY_KEY || "") || !url.pathname.startsWith("/api/v10/")) {
      return new Response("Not found", { status: 404 });
    }
    const headers = new Headers();
    for (const h of FORWARD_HEADERS) {
      const v = request.headers.get(h);
      if (v) headers.set(h, v);
    }
    const hasBody = !["GET", "HEAD"].includes(request.method);
    const upstream = await fetch("https://discord.com" + url.pathname + url.search, {
      method: request.method,
      headers,
      body: hasBody ? await request.arrayBuffer() : undefined,
      redirect: "manual",
    });
    return new Response(upstream.body, { status: upstream.status, headers: upstream.headers });
  },
};
