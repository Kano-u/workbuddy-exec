const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers":
    "Authorization, Content-Type, Accept, Mcp-Session-Id, Last-Event-ID, X-Requested-With, x-api-key, api-key",
  "Access-Control-Allow-Methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS, HEAD",
  "Access-Control-Expose-Headers": "Mcp-Session-Id, Content-Type, Location",
};

function jsonError(status, message) {
  return new Response(JSON.stringify({ error: { message, type: "worker_auth_error" } }), {
    status,
    headers: { "Content-Type": "application/json", ...corsHeaders },
  });
}

function bearer(value) {
  const text = (value || "").trim();
  if (!text) return "";
  return /^Bearer\s+/i.test(text) ? text : `Bearer ${text}`;
}

function sessionFromCookie(request) {
  const raw = request.headers.get("cookie") || "";
  const match = raw.match(/(?:^|;\s*)nt_session=([^;]+)/);
  if (!match) return "";
  try {
    return decodeURIComponent(match[1]);
  } catch {
    return match[1];
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const upstream = new URL(env.UPSTREAM || "https://<YOUR_SANDBOX_HOST>");
    const path = url.pathname;

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: corsHeaders });

    }

    // dsh only lives on its own dedicated origin; not served or redirected here.
    if (path === "/dsh" || path.startsWith("/dsh/")) {
      return new Response("Not Found", {
        status: 404,
        headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store", ...corsHeaders },
      });
    }
    // /v1 is the OpenAI-compatible WorkBuddy gateway. Keep its client key check.
    // /mcp belongs to NextTodo and authenticates with NextTodo's own token.
    if (path === "/v1" || path.startsWith("/v1/")) {
      const auth = request.headers.get("Authorization") || "";
      const key =
        auth.replace(/^Bearer\s+/i, "").trim() ||
        (request.headers.get("x-api-key") || "").trim() ||
        (request.headers.get("api-key") || "").trim();
      if (key !== env.CLIENT_KEY) {
        return jsonError(401, "invalid api key");
      }
    }

    // The wb2api panel's HTML loads assets relatively, so it must live under /panel/.
    if (path === "/panel") {
      return new Response(null, {
        status: 302,
        headers: { Location: "/panel/" + url.search, "Cache-Control": "no-store", ...corsHeaders },
      });
    }

    const target = new URL(path + url.search, upstream);
    const headers = new Headers(request.headers);
    headers.set("X-Share-Code", env.SHARE_CODE);
    headers.delete("host");
    headers.set("X-NextTodo-Host", url.host);

    const isWb2api = path === "/panel" || path.startsWith("/panel/");
    if (!isWb2api) {
      // The WorkBuddy gateway strips inbound Authorization/Cookie before the
      // sandbox. Carry NextTodo credentials in a custom header instead.
      const incomingAuth =
        request.headers.get("X-NextTodo-Authorization") ||
        request.headers.get("Authorization") ||
        "";
      const token = sessionFromCookie(request);
      const ntAuth = incomingAuth ? bearer(incomingAuth) : token ? `Bearer ${token}` : "";
      if (ntAuth) {
        headers.set("X-NextTodo-Authorization", ntAuth);
      }
      headers.delete("authorization");
    }

    const isWebSocket = (request.headers.get("Upgrade") || "").toLowerCase() === "websocket";
    if (isWebSocket) {
      headers.delete("sec-websocket-key");
      headers.delete("sec-websocket-version");
      headers.delete("sec-websocket-extensions");
      headers.delete("connection");
      headers.set("Upgrade", "websocket");
      let upstreamResp;
      try {
        upstreamResp = await fetch(target.toString(), { method: "GET", headers });
      } catch (err) {
        return new Response("upstream websocket fetch failed: " + err, { status: 502, headers: corsHeaders });
      }
      const upstreamWs = upstreamResp.webSocket;
      if (!upstreamWs) {
        return new Response("upstream websocket upgrade failed", { status: 502, headers: corsHeaders });
      }
      const [client, server] = Object.values(new WebSocketPair());
      server.accept();
      upstreamWs.accept();
      server.addEventListener("message", (event) => {
        try {
          upstreamWs.send(event.data);
        } catch (_) {}
      });
      upstreamWs.addEventListener("message", (event) => {
        try {
          server.send(event.data);
        } catch (_) {}
      });
      const closeBoth = (ws) => () => {
        try {
          ws.close();
        } catch (_) {}
      };
      server.addEventListener("close", closeBoth(upstreamWs));
      server.addEventListener("error", closeBoth(upstreamWs));
      upstreamWs.addEventListener("close", closeBoth(server));
      upstreamWs.addEventListener("error", closeBoth(server));
      return new Response(null, { status: 101, webSocket: client });
    }

    const init = { method: request.method, headers, redirect: "manual" };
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
