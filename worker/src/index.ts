import { ClusterBrokerDO } from "./broker";

export { ClusterBrokerDO };

async function timingSafeTokenMatch(provided: string, expected: string): Promise<boolean> {
  const enc = new TextEncoder();
  const [aHash, bHash] = await Promise.all([
    crypto.subtle.digest("SHA-256", enc.encode(provided)),
    crypto.subtle.digest("SHA-256", enc.encode(expected)),
  ]);
  const aBytes = new Uint8Array(aHash);
  const bBytes = new Uint8Array(bHash);
  let diff = 0;
  for (let i = 0; i < aBytes.length; i++) {
    diff |= aBytes[i] ^ bBytes[i];
  }
  return diff === 0;
}

function getCorsHeaders(): Record<string, string> {
  return {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Authorization",
  };
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: getCorsHeaders() });
    }

    // Authenticate compute nodes before forwarding WebSocket upgrade to Durable Object
    if (url.pathname === "/ws/node") {
      const expectedToken = env.NODE_AUTH_TOKEN;
      if (!expectedToken) {
        console.error(JSON.stringify({ message: "NODE_AUTH_TOKEN secret not configured" }));
        return Response.json(
          { error: "Server misconfigured: NODE_AUTH_TOKEN missing" },
          { status: 500 }
        );
      }

      const authHeader = request.headers.get("Authorization") ?? "";
      const bearer = authHeader.startsWith("Bearer ") ? authHeader.slice(7).trim() : "";
      const providedToken = url.searchParams.get("token") ?? bearer;

      if (!providedToken || !(await timingSafeTokenMatch(providedToken, expectedToken))) {
        console.log(
          JSON.stringify({
            message: "rejected node websocket auth",
            nodeId: url.searchParams.get("nodeId") ?? "unknown",
          })
        );
        return Response.json({ error: "Unauthorized node token" }, { status: 401 });
      }

      const stub = env.CLUSTER_BROKER.getByName("main-cluster");
      return stub.fetch(request);
    }

    // Dashboard WebSocket and Cluster API routes
    if (url.pathname === "/ws/client" || url.pathname.startsWith("/api/")) {
      const stub = env.CLUSTER_BROKER.getByName("main-cluster");
      const resp = await stub.fetch(request);
      if (url.pathname.startsWith("/api/")) {
        const headers = new Headers(resp.headers);
        for (const [k, v] of Object.entries(getCorsHeaders())) {
          headers.set(k, v);
        }
        return new Response(resp.body, { status: resp.status, headers });
      }
      return resp;
    }

    // Serve static Dashboard UI from ./public
    return env.ASSETS.fetch(request);
  },
} satisfies ExportedHandler<Env>;
