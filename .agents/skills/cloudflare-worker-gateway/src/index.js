const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "*",
  "Access-Control-Allow-Methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS, HEAD",
};

function jsonError(status, message) {
  return new Response(JSON.stringify({ error: { message, type: "worker_auth_error" } }), {
    status,
    headers: { "Content-Type": "application/json", ...corsHeaders },
  });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const upstream = new URL(env.UPSTREAM || "https://<YOUR_SANDBOX_HOST>");

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: corsHeaders });
    }

    // The client fills the API key field; accept common OpenAI-compatible header styles.
    if (url.pathname.startsWith("/v1") || url.pathname.startsWith("/mcp")) {
      const auth = request.headers.get("Authorization") || "";
      const key =
        auth.replace(/^Bearer\s+/i, "").trim() ||
        (request.headers.get("x-api-key") || "").trim() ||
        (request.headers.get("api-key") || "").trim();
      if (key !== env.CLIENT_KEY) {
        return jsonError(401, "invalid api key");
      }
    }

    if (url.pathname === "/" || url.pathname === "/panel") {
      return new Response(null, {
        status: 302,
        headers: { Location: "/panel/" + url.search, "Cache-Control": "no-store", ...corsHeaders },
      });
    }

    const target = new URL(url.pathname + url.search, upstream);
    const headers = new Headers(request.headers);
    headers.set("X-Share-Code", env.SHARE_CODE);
    headers.delete("host");

    const init = { method: request.method, headers };
    if (!["GET", "HEAD"].includes(request.method)) {
      init.body = request.body;
    }

    let resp;
    try {
      resp = await fetch(target.toString(), init);
    } catch (err) {
      return new Response(JSON.stringify({ error: { message: "upstream fetch failed: " + err } }), {
        status: 502,
        headers: { "Content-Type": "application/json", ...corsHeaders },
      });
    }

    const outHeaders = new Headers(resp.headers);
    const loc = outHeaders.get("Location");
    if (loc) {
      outHeaders.set("Location", loc.replace(upstream.origin, url.origin));
    }
    for (const [k, v] of Object.entries(corsHeaders)) outHeaders.set(k, v);

    // Pass the body stream straight through so SSE / streaming chat is not buffered.
    return new Response(resp.body, {
      status: resp.status,
      statusText: resp.statusText,
      headers: outHeaders,
    });
  },
};
