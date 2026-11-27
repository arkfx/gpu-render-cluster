import { DurableObject } from "cloudflare:workers";

interface NodeAttachment {
  role: "node";
  nodeId: string;
  label: string;
  deviceName: string;
  capabilities: string[];
  hasCuda: boolean;
  cpuThreads: number;
  platform: string;
  connectedAt: string;
  busy: boolean;
  activeJobId: string | null;
}

interface ClientAttachment {
  role: "client";
  clientId: string;
}

type WsAttachment = NodeAttachment | ClientAttachment;

interface RenderParams {
  mode?: string;
  scene?: string;
  width?: number;
  height?: number;
  spp?: number;
  maxBounces?: number;
  camYaw?: number;
  camPitch?: number;
  camDist?: number;
  nlmEnabled?: boolean;
  nlmPatchRadius?: number;
  nlmSearchRadius?: number;
  nlmH?: number;
  seed?: number;
  tileX?: number;
  tileY?: number;
  tileW?: number;
  tileH?: number;
}

interface JobResultPayload {
  jobId: string;
  raceId?: string | null;
  lane?: string | null;
  nodeId: string;
  nodeLabel: string;
  deviceName: string;
  mode: string;
  width: number;
  height: number;
  metrics: {
    tRaytraceMs: number;
    tDenoiseMs: number;
    tH2dMs: number;
    tD2hMs: number;
    tTransferMs: number;
    tEncodeMs: number;
    tEngineTotalMs: number;
    tNetworkMs: number;
    tTotalMs: number;
    raysCast: number;
  };
  rawJpegB64: string;
  denoisedJpegB64: string;
  failoverUsed: boolean;
  failoverReason?: string;
}

interface PendingJob {
  jobId: string;
  raceId: string | null;
  lane: string | null;
  jobType: string;
  params: RenderParams;
  imageB64: string;
  nodeId: string;
  requestedMode: string;
  dispatchedAt: number;
  allowFailover: boolean;
  failoverUsed: boolean;
  failoverReason?: string;
  rawPartB64: string;
  saveHistory: boolean;
  silentEvents: boolean;
  resolve: (value: JobResultPayload) => void;
  reject: (err: Error) => void;
  timeoutId: ReturnType<typeof setTimeout>;
}

interface BenchmarkRow {
  [key: string]: SqlStorageValue;
  id: string;
  created_at: string;
  job_type: string;
  scene: string;
  width: number;
  height: number;
  spp: number;
  max_bounces: number;
  nlm_enabled: number;
  node_id: string;
  node_label: string;
  mode: string;
  t_raytrace_ms: number;
  t_denoise_ms: number;
  t_transfer_ms: number;
  t_encode_ms: number;
  t_network_ms: number;
  t_total_ms: number;
  rays_cast: number;
}

export class ClusterBrokerDO extends DurableObject<Env> {
  private pendingJobs = new Map<string, PendingJob>();

  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);

    // Automatically answer simple text ping/pong without waking the DO
    this.ctx.setWebSocketAutoResponse(
      new WebSocketRequestResponsePair("ping", "pong")
    );

    ctx.blockConcurrencyWhile(async () => {
      this.ctx.storage.sql.exec(`
        CREATE TABLE IF NOT EXISTS benchmark_runs (
          id TEXT PRIMARY KEY,
          created_at TEXT NOT NULL,
          job_type TEXT NOT NULL,
          scene TEXT NOT NULL,
          width INTEGER NOT NULL,
          height INTEGER NOT NULL,
          spp INTEGER NOT NULL,
          max_bounces INTEGER NOT NULL,
          nlm_enabled INTEGER NOT NULL,
          node_id TEXT NOT NULL,
          node_label TEXT NOT NULL,
          mode TEXT NOT NULL,
          t_raytrace_ms REAL NOT NULL,
          t_denoise_ms REAL NOT NULL,
          t_transfer_ms REAL NOT NULL,
          t_encode_ms REAL NOT NULL,
          t_network_ms REAL NOT NULL,
          t_total_ms REAL NOT NULL,
          rays_cast INTEGER NOT NULL
        )
      `);
    });
  }

  private getNodeSockets(): Array<{ ws: WebSocket; meta: NodeAttachment }> {
    const out: Array<{ ws: WebSocket; meta: NodeAttachment }> = [];
    for (const ws of this.ctx.getWebSockets("node")) {
      const att = ws.deserializeAttachment() as WsAttachment | null;
      if (att && att.role === "node") {
        out.push({ ws, meta: att });
      }
    }
    return out;
  }

  private listNodesPublic() {
    return this.getNodeSockets().map(({ meta }) => ({
      nodeId: meta.nodeId,
      label: meta.label,
      deviceName: meta.deviceName,
      capabilities: meta.capabilities,
      hasCuda: meta.hasCuda,
      cpuThreads: meta.cpuThreads,
      platform: meta.platform,
      connectedAt: meta.connectedAt,
      busy: meta.busy,
      status: meta.busy ? "busy" : "online",
    }));
  }

  private broadcastToClients(payload: unknown): void {
    const text = JSON.stringify(payload);
    for (const ws of this.ctx.getWebSockets("client")) {
      try {
        ws.send(text);
      } catch {
        // Ignore broken client socket
      }
    }
  }

  private broadcastNodes(): void {
    this.broadcastToClients({
      type: "nodes_update",
      nodes: this.listNodesPublic(),
    });
  }

  private setNodeBusy(nodeId: string, busy: boolean, activeJobId: string | null): void {
    const effectiveBusy =
      busy || Array.from(this.pendingJobs.values()).some((p) => p.nodeId === nodeId);
    for (const { ws, meta } of this.getNodeSockets()) {
      if (meta.nodeId === nodeId) {
        meta.busy = effectiveBusy;
        meta.activeJobId = effectiveBusy ? (activeJobId ?? meta.activeJobId) : null;
        ws.serializeAttachment(meta);
        break;
      }
    }
    this.broadcastNodes();
  }

  private pickNodeForRequest(
    preferredNodeId: string | undefined,
    requestedMode: string,
    excludeNodeId?: string
  ): {
    ws: WebSocket;
    meta: NodeAttachment;
    resolvedMode: string;
    failoverUsed: boolean;
    failoverReason?: string;
  } | null {
    const nodes = this.getNodeSockets().filter((n) => n.meta.nodeId !== excludeNodeId);
    if (nodes.length === 0) return null;

    const resolveBestMode = (caps: string[], wanted: string): string => {
      if (wanted !== "auto" && caps.includes(wanted)) return wanted;
      if (caps.includes("cuda_shared")) return "cuda_shared";
      if (caps.includes("cuda_global")) return "cuda_global";
      if (caps.includes("cpu_omp")) return "cpu_omp";
      return caps[0] ?? "cpu_seq";
    };

    // 1. Specific node requested
    if (preferredNodeId && preferredNodeId !== "auto") {
      const exact = nodes.find((n) => n.meta.nodeId === preferredNodeId);
      if (exact) {
        const mode = resolveBestMode(exact.meta.capabilities, requestedMode);
        const modeFallback = requestedMode !== "auto" && mode !== requestedMode;
        return {
          ws: exact.ws,
          meta: exact.meta,
          resolvedMode: mode,
          failoverUsed: modeFallback,
          failoverReason: modeFallback
            ? `Modo ${requestedMode} indisponível em ${exact.meta.label}; ajustado para ${mode}`
            : undefined,
        };
      }
    }

    // 2. If user asked for a specific mode (e.g. cuda_shared), prefer idle node with that capability
    if (requestedMode !== "auto") {
      const matching = nodes
        .filter((n) => n.meta.capabilities.includes(requestedMode))
        .sort((a, b) => Number(a.meta.busy) - Number(b.meta.busy));
      if (matching.length > 0) {
        return {
          ws: matching[0].ws,
          meta: matching[0].meta,
          resolvedMode: requestedMode,
          failoverUsed: Boolean(preferredNodeId && preferredNodeId !== "auto"),
          failoverReason:
            preferredNodeId && preferredNodeId !== "auto"
              ? `Nó ${preferredNodeId} offline — failover automático para ${matching[0].meta.label}`
              : undefined,
        };
      }

      // Auto-failover: requested CUDA mode but no CUDA node is online -> fall back to CPU OpenMP
      const fallback = nodes.sort(
        (a, b) =>
          Number(b.meta.capabilities.includes("cpu_omp")) -
            Number(a.meta.capabilities.includes("cpu_omp")) ||
          Number(a.meta.busy) - Number(b.meta.busy)
      )[0];
      const fallbackMode = resolveBestMode(fallback.meta.capabilities, "auto");
      return {
        ws: fallback.ws,
        meta: fallback.meta,
        resolvedMode: fallbackMode,
        failoverUsed: true,
        failoverReason: `Nenhum nó com ${requestedMode} online — failover automático para ${fallback.meta.label} (${fallbackMode})`,
      };
    }

    // 3. Auto mode: prefer CUDA GPU node (idle first), else CPU OpenMP node
    const sorted = nodes.sort(
      (a, b) =>
        Number(b.meta.hasCuda) - Number(a.meta.hasCuda) ||
        Number(a.meta.busy) - Number(b.meta.busy)
    );
    const chosen = sorted[0];
    const mode = resolveBestMode(chosen.meta.capabilities, "auto");
    const noGpuFailover = !chosen.meta.hasCuda;
    return {
      ws: chosen.ws,
      meta: chosen.meta,
      resolvedMode: mode,
      failoverUsed: noGpuFailover,
      failoverReason: noGpuFailover
        ? `Nó GPU CUDA offline — executando em fallback no nó ${chosen.meta.label} (${mode})`
        : undefined,
    };
  }

  private dispatchJob(options: {
    jobType: string;
    params: RenderParams;
    imageB64?: string;
    preferredNodeId?: string;
    requestedMode?: string;
    raceId?: string | null;
    lane?: string | null;
    allowFailover?: boolean;
    saveHistory?: boolean;
    silentEvents?: boolean;
  }): Promise<JobResultPayload> {
    const requestedMode = options.requestedMode ?? options.params.mode ?? "auto";
    const selection = this.pickNodeForRequest(options.preferredNodeId, requestedMode);
    if (!selection) {
      return Promise.reject(
        new Error("Nenhum nó de processamento conectado ao cluster. Conecte o Colab ou o agente local.")
      );
    }

    const jobId = crypto.randomUUID();
    const resolvedParams: RenderParams = {
      ...options.params,
      mode: selection.resolvedMode,
    };

    return new Promise<JobResultPayload>((resolve, reject) => {
      const timeoutId = setTimeout(() => {
        const p = this.pendingJobs.get(jobId);
        if (p) {
          this.pendingJobs.delete(jobId);
          this.setNodeBusy(p.nodeId, false, null);
          p.reject(new Error(`Timeout aguardando resposta do nó ${p.nodeId}`));
        }
      }, 180_000);

      const pending: PendingJob = {
        jobId,
        raceId: options.raceId ?? null,
        lane: options.lane ?? null,
        jobType: options.jobType,
        params: resolvedParams,
        imageB64: options.imageB64 ?? "",
        nodeId: selection.meta.nodeId,
        requestedMode,
        dispatchedAt: Date.now(),
        allowFailover: options.allowFailover ?? true,
        failoverUsed: selection.failoverUsed,
        failoverReason: selection.failoverReason,
        rawPartB64: "",
        saveHistory: options.saveHistory ?? true,
        silentEvents: options.silentEvents ?? false,
        resolve,
        reject,
        timeoutId,
      };

      this.pendingJobs.set(jobId, pending);
      if (!pending.silentEvents) {
        this.setNodeBusy(selection.meta.nodeId, true, jobId);
      }

      try {
        selection.ws.send(
          JSON.stringify({
            type: "job",
            jobId,
            raceId: pending.raceId,
            jobType: pending.jobType,
            params: resolvedParams,
            imageB64: pending.imageB64,
          })
        );
        if (!pending.silentEvents) {
          this.broadcastToClients({
            type: "job_dispatched",
            jobId,
            raceId: pending.raceId,
            lane: pending.lane,
            nodeId: selection.meta.nodeId,
            nodeLabel: selection.meta.label,
            mode: selection.resolvedMode,
            failoverUsed: selection.failoverUsed,
            failoverReason: selection.failoverReason,
          });
        }
      } catch (err) {
        clearTimeout(timeoutId);
        this.pendingJobs.delete(jobId);
        if (!pending.silentEvents) {
          this.setNodeBusy(selection.meta.nodeId, false, null);
        }
        reject(err instanceof Error ? err : new Error(String(err)));
      }
    });
  }

  private saveBenchmarkRun(pending: PendingJob, payload: JobResultPayload): void {
    try {
      this.ctx.storage.sql.exec(
        `INSERT INTO benchmark_runs (
          id, created_at, job_type, scene, width, height, spp, max_bounces, nlm_enabled,
          node_id, node_label, mode, t_raytrace_ms, t_denoise_ms, t_transfer_ms,
          t_encode_ms, t_network_ms, t_total_ms, rays_cast
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
        payload.jobId,
        new Date().toISOString(),
        pending.jobType,
        pending.jobType === "denoise_image" ? "upload" : (pending.params.scene ?? "cornell"),
        payload.width,
        payload.height,
        pending.jobType === "denoise_image" ? 0 : (pending.params.spp ?? 32),
        pending.jobType === "denoise_image" ? 0 : (pending.params.maxBounces ?? 5),
        pending.params.nlmEnabled === false ? 0 : 1,
        payload.nodeId,
        payload.nodeLabel,
        payload.mode,
        payload.metrics.tRaytraceMs,
        payload.metrics.tDenoiseMs,
        payload.metrics.tTransferMs,
        payload.metrics.tEncodeMs,
        payload.metrics.tNetworkMs,
        payload.metrics.tTotalMs,
        payload.metrics.raysCast
      );
    } catch (err) {
      console.error(
        JSON.stringify({
          message: "failed to insert benchmark_run",
          error: err instanceof Error ? err.message : String(err),
        })
      );
    }
  }

  async fetch(request: Request): Promise<Response> {
    const url = new URL(request.url);

    // 1. Compute Node WebSocket registration
    if (url.pathname === "/ws/node") {
      if (request.headers.get("Upgrade")?.toLowerCase() !== "websocket") {
        return new Response("Expected WebSocket upgrade", { status: 426 });
      }
      const nodeId = url.searchParams.get("nodeId") || `node-${crypto.randomUUID().slice(0, 6)}`;

      // Close stale duplicate socket with same nodeId if reconnecting
      for (const { ws, meta } of this.getNodeSockets()) {
        if (meta.nodeId === nodeId) {
          try {
            ws.close(1000, "Replaced by new connection");
          } catch {
            // ignore
          }
        }
      }

      const pair = new WebSocketPair();
      const [client, server] = Object.values(pair);
      this.ctx.acceptWebSocket(server, ["node", nodeId]);

      const initialMeta: NodeAttachment = {
        role: "node",
        nodeId,
        label: nodeId,
        deviceName: "Connecting...",
        capabilities: ["cpu_seq"],
        hasCuda: false,
        cpuThreads: 1,
        platform: "unknown",
        connectedAt: new Date().toISOString(),
        busy: false,
        activeJobId: null,
      };
      server.serializeAttachment(initialMeta);
      return new Response(null, { status: 101, webSocket: client });
    }

    // 2. Dashboard Client WebSocket for live updates
    if (url.pathname === "/ws/client") {
      if (request.headers.get("Upgrade")?.toLowerCase() !== "websocket") {
        return new Response("Expected WebSocket upgrade", { status: 426 });
      }
      const pair = new WebSocketPair();
      const [client, server] = Object.values(pair);
      const clientId = crypto.randomUUID().slice(0, 8);
      this.ctx.acceptWebSocket(server, ["client", clientId]);
      server.serializeAttachment({ role: "client", clientId } satisfies ClientAttachment);

      // Immediately push current cluster topology
      server.send(
        JSON.stringify({
          type: "nodes_update",
          nodes: this.listNodesPublic(),
        })
      );
      return new Response(null, { status: 101, webSocket: client });
    }

    // 3. REST API
    if (url.pathname === "/api/nodes" && request.method === "GET") {
      return Response.json({ nodes: this.listNodesPublic(), offlineMode: false });
    }

    if (url.pathname === "/api/history" && request.method === "GET") {
      const rows = this.ctx.storage.sql
        .exec<BenchmarkRow>(
          "SELECT * FROM benchmark_runs ORDER BY created_at DESC LIMIT 100"
        )
        .toArray();
      return Response.json({ runs: rows });
    }

    if (url.pathname === "/api/history" && request.method === "DELETE") {
      this.ctx.storage.sql.exec("DELETE FROM benchmark_runs");
      return Response.json({ ok: true });
    }

    if (url.pathname === "/api/render" && request.method === "POST") {
      try {
        const body = (await request.json()) as {
          jobType?: string;
          nodeId?: string;
          params?: RenderParams;
          imageB64?: string;
        };
        const result = await this.dispatchJob({
          jobType: body.jobType ?? "path_trace",
          params: body.params ?? {},
          imageB64: body.imageB64 ?? "",
          preferredNodeId: body.nodeId,
          requestedMode: body.params?.mode ?? "auto",
          allowFailover: true,
        });
        return Response.json(result);
      } catch (err) {
        return Response.json(
          { error: err instanceof Error ? err.message : String(err) },
          { status: 503 }
        );
      }
    }

    if (url.pathname === "/api/render-buckets" && request.method === "POST") {
      try {
        const body = (await request.json()) as {
          params?: RenderParams;
          cols?: number;
          rows?: number;
          cooperative?: boolean;
          nodeId?: string;
          streamedViaWs?: boolean;
        };

        const activeNodes = this.listNodesPublic();
        if (activeNodes.length === 0) {
          return Response.json(
            { error: "Nenhum nó conectado ao cluster." },
            { status: 503 }
          );
        }

        const params = body.params ?? {};
        const fullW = Math.min(Math.max(Number(params.width ?? 640), 64), 3840);
        const fullH = Math.min(Math.max(Number(params.height ?? 360), 64), 2160);
        const cols = Math.min(Math.max(Number(body.cols ?? 4), 1), 8);
        const rows = Math.min(Math.max(Number(body.rows ?? 3), 1), 8);
        const cooperative = body.cooperative !== false;

        // Build tile queue (center-out spiral order like Cinema 4D / Arnold!)
        interface TileTask { index: number; tileX: number; tileY: number; tileW: number; tileH: number; }
        const tiles: TileTask[] = [];
        let idx = 0;
        for (let r = 0; r < rows; r++) {
          const y0 = Math.floor((r * fullH) / rows);
          const y1 = Math.floor(((r + 1) * fullH) / rows);
          for (let c = 0; c < cols; c++) {
            const x0 = Math.floor((c * fullW) / cols);
            const x1 = Math.floor(((c + 1) * fullW) / cols);
            tiles.push({ index: idx++, tileX: x0, tileY: y0, tileW: x1 - x0, tileH: y1 - y0 });
          }
        }
        // Sort tiles from image center outward for authentic Cinema 4D bucket order
        const cx = fullW * 0.5;
        const cy = fullH * 0.5;
        tiles.sort((a, b) => {
          const da = Math.hypot(a.tileX + a.tileW * 0.5 - cx, a.tileY + a.tileH * 0.5 - cy);
          const db = Math.hypot(b.tileX + b.tileW * 0.5 - cx, b.tileY + b.tileH * 0.5 - cy);
          return da - db;
        });

        const bucketJobId = crypto.randomUUID();
        const totalBuckets = tiles.length;
        const tStart = Date.now();

        // Choose participating nodes
        let participants = activeNodes;
        if (!cooperative && body.nodeId && body.nodeId !== "auto") {
          const single = activeNodes.find((n) => n.nodeId === body.nodeId);
          if (single) participants = [single];
        } else if (!cooperative) {
          const preferred = activeNodes.find((n) => n.hasCuda) ?? activeNodes[0];
          participants = [preferred];
        }

        this.broadcastToClients({
          type: "buckets_init",
          bucketJobId,
          width: fullW,
          height: fullH,
          totalBuckets,
          cooperative,
          participants: participants.map((p) => ({ nodeId: p.nodeId, label: p.label, hasCuda: p.hasCuda })),
        });

        const queue = [...tiles];
        const completedBuckets: Array<{
          index: number;
          tileX: number;
          tileY: number;
          tileW: number;
          tileH: number;
          nodeId: string;
          nodeLabel: string;
          hasCuda: boolean;
          mode: string;
          tRaytraceMs: number;
          tTotalMs: number;
          raysCast: number;
          jpegB64: string;
        }> = [];
        const nodeStats: Record<string, {
          nodeId: string;
          label: string;
          hasCuda: boolean;
          mode: string;
          buckets: number;
          raytraceMs: number;
          raysCast: number;
        }> = {};

        let doneCount = 0;
        let failedCount = 0;
        let speculativeWins = 0;

        // Heterogeneous scheduling state:
        // - GPU pulls heavy center tiles from queue front (shift) with deep WAN pipelining (Little's Law)
        // - CPU pulls light outer corner tiles from queue back (pop) with EMA Tail-Cut Guard
        // - Idle GPU runs MapReduce-style Speculative Backup on any in-flight CPU tile -> zero tail latency!
        const completedKeys = new Set<number>();
        const inFlightCpu = new Map<number, TileTask>();
        const speculatedKeys = new Set<number>();
        const gpuSlots = Math.min(8, Math.max(3, Math.ceil(totalBuckets / 3)));

        let gpuAvgMs = 45;
        let gpuSamples = 0;
        let cpuAvgMs = 450;
        let cpuSamples = 0;
        let cpuDispatchedCount = 0;

        let resolveAllDone: (() => void) | null = null;
        const allDonePromise = new Promise<void>((resolve) => {
          resolveAllDone = resolve;
        });

        const pickBestModeForNode = (caps: string[], requested: string): string => {
          if (requested && requested !== "auto" && caps.includes(requested)) return requested;
          if (caps.includes("cuda_shared")) return "cuda_shared";
          if (caps.includes("cuda_global")) return "cuda_global";
          if (caps.includes("cpu_omp")) return "cpu_omp";
          return caps[0] ?? "cpu_seq";
        };

        const runWorkerLoop = async (node: typeof participants[number]) => {
          const mode = pickBestModeForNode(node.capabilities, params.mode ?? "auto");
          if (!nodeStats[node.nodeId]) {
            nodeStats[node.nodeId] = {
              nodeId: node.nodeId,
              label: node.label,
              hasCuda: node.hasCuda,
              mode,
              buckets: 0,
              raytraceMs: 0,
              raysCast: 0,
            };
          }

          while (completedKeys.size < totalBuckets) {
            // Stop pulling if this node disconnected
            const onlineNodes = this.listNodesPublic();
            const stillOnline = onlineNodes.some((n) => n.nodeId === node.nodeId);
            if (!stillOnline) break;

            let tile: TileTask | undefined;
            let wasSpeculative = false;

            if (node.hasCuda) {
              // 1. Pull heaviest center tiles from front of queue
              while (queue.length > 0 && !tile) {
                const candidate = queue.shift();
                if (candidate && !completedKeys.has(candidate.index)) {
                  tile = candidate;
                }
              }
              // 2. Speculative Backup (MapReduce): if queue is empty, rescue any straggler CPU tile!
              if (!tile && inFlightCpu.size > 0) {
                for (const [tIdx, cpuTile] of inFlightCpu.entries()) {
                  if (!completedKeys.has(tIdx) && !speculatedKeys.has(tIdx)) {
                    speculatedKeys.add(tIdx);
                    tile = cpuTile;
                    wasSpeculative = true;
                    break;
                  }
                }
              }
            } else {
              // CPU node: heterogeneous Tail-Cut Guard + pull lightest outer corner tiles from queue back
              const liveGpus = onlineNodes.filter((n) => n.hasCuda && n.nodeId !== node.nodeId).length;
              if (queue.length === 0) break;

              if (liveGpus > 0) {
                if (cpuDispatchedCount === 0) {
                  // Always let CPU contribute 1 outer corner bucket at t=0 when there are >= 2 buckets
                  if (queue.length < 2) break;
                } else {
                  // Only pull another bucket if remaining GPU work exceeds 1 CPU bucket (prevents tail latency!)
                  const remainingGpuEstMs = (queue.length / liveGpus) * gpuAvgMs;
                  if (queue.length <= gpuSlots || (gpuSamples > 0 && cpuSamples > 0 && remainingGpuEstMs < cpuAvgMs * 1.15)) {
                    break;
                  }
                }
              }

              while (queue.length > 0 && !tile) {
                const candidate = queue.pop();
                if (candidate && !completedKeys.has(candidate.index)) {
                  tile = candidate;
                }
              }
              if (tile) {
                cpuDispatchedCount++;
                inFlightCpu.set(tile.index, tile);
              }
            }

            if (!tile) break;

            if (!wasSpeculative) {
              this.broadcastToClients({
                type: "bucket_started",
                bucketJobId,
                tileX: tile.tileX,
                tileY: tile.tileY,
                tileW: tile.tileW,
                tileH: tile.tileH,
                nodeId: node.nodeId,
                nodeLabel: node.label,
                hasCuda: node.hasCuda,
                mode,
              });
            }

            const tileStart = Date.now();
            try {
              const res = await this.dispatchJob({
                jobType: "path_trace",
                params: {
                  ...params,
                  width: fullW,
                  height: fullH,
                  mode,
                  nlmEnabled: false, // Global NLM runs after all buckets stitch seamlessly
                  tileX: tile.tileX,
                  tileY: tile.tileY,
                  tileW: tile.tileW,
                  tileH: tile.tileH,
                },
                preferredNodeId: node.nodeId,
                requestedMode: mode,
                allowFailover: false,
                saveHistory: false,
                silentEvents: true,
              });

              const tileWallMs = Math.max(1, Date.now() - tileStart);
              if (node.hasCuda) {
                const sample = Math.max(1, res.metrics.tEngineTotalMs || tileWallMs);
                gpuAvgMs = gpuSamples === 0 ? sample : gpuAvgMs * 0.6 + sample * 0.4;
                gpuSamples++;
              } else {
                inFlightCpu.delete(tile.index);
                cpuAvgMs = cpuSamples === 0 ? tileWallMs : cpuAvgMs * 0.6 + tileWallMs * 0.4;
                cpuSamples++;
              }

              // Deduplicate if speculative backup (or original CPU) already finished this tile
              if (completedKeys.has(tile.index)) {
                continue;
              }
              completedKeys.add(tile.index);
              if (wasSpeculative) {
                speculativeWins++;
              }

              doneCount++;
              nodeStats[node.nodeId].buckets++;
              nodeStats[node.nodeId].raytraceMs += res.metrics.tRaytraceMs;
              nodeStats[node.nodeId].raysCast += res.metrics.raysCast;

              const item = {
                index: tile.index,
                tileX: tile.tileX,
                tileY: tile.tileY,
                tileW: tile.tileW,
                tileH: tile.tileH,
                nodeId: node.nodeId,
                nodeLabel: node.label,
                hasCuda: node.hasCuda,
                mode,
                tRaytraceMs: res.metrics.tRaytraceMs,
                tTotalMs: res.metrics.tTotalMs,
                raysCast: res.metrics.raysCast,
                jpegB64: res.rawJpegB64,
              };
              completedBuckets.push(item);

              this.broadcastToClients({
                type: "bucket_done",
                bucketJobId,
                doneCount,
                totalBuckets,
                ...item,
              });

              if (completedKeys.size >= totalBuckets && resolveAllDone) {
                resolveAllDone();
                resolveAllDone = null;
              }
            } catch {
              if (!node.hasCuda) {
                inFlightCpu.delete(tile.index);
              }
              if (completedKeys.has(tile.index)) {
                continue;
              }
              if (wasSpeculative) {
                // Speculative duplicate failed — original CPU is still running it
                speculatedKeys.delete(tile.index);
                break;
              }
              // Node dropped or errored — requeue bucket for surviving node(s)!
              const remainingNodes = this.listNodesPublic().filter((n) => n.nodeId !== node.nodeId);
              if (remainingNodes.length > 0) {
                queue.unshift(tile);
                this.broadcastToClients({
                  type: "failover_triggered",
                  reason: `Nó ${node.label} caiu durante o bucket #${tile.index + 1} — reatribuído na fila Work-Stealing!`,
                });
              } else {
                failedCount++;
              }
              break;
            }
          }
        };

        // Deep WAN pipelining for CUDA GPU nodes (Little's Law) to keep GPU saturated ~100%!
        const runRound = async (nodesForRound: typeof participants) => {
          const loops: Array<Promise<void>> = [];
          for (const n of nodesForRound) {
            const slots = n.hasCuda ? gpuSlots : 1;
            for (let s = 0; s < slots; s++) {
              loops.push(runWorkerLoop(n));
            }
          }
          // Return immediately the instant all unique buckets finish (never block on discarded speculative duplicates!)
          await Promise.race([Promise.all(loops), allDonePromise]);
        };

        await runRound(participants);

        // Edge-case recovery: if GPU dropped mid-render after CPU had exited its Tail-Cut loop,
        // re-enqueue any unfinished tiles and wake all surviving nodes to finish cleanly!
        let recoveryAttempts = 0;
        while (completedKeys.size < totalBuckets && recoveryAttempts < 4) {
          recoveryAttempts++;
          for (const t of tiles) {
            if (!completedKeys.has(t.index) && !inFlightCpu.has(t.index) && !queue.some((q) => q.index === t.index)) {
              queue.push(t);
            }
          }
          const survivors = this.listNodesPublic();
          if (survivors.length === 0) break;
          if (queue.length === 0 && inFlightCpu.size > 0) {
            await Promise.race([allDonePromise, new Promise((r) => setTimeout(r, 15_000))]);
            break;
          }
          await runRound(survivors);
        }

        const wallMs = Date.now() - tStart;
        const totalRays = completedBuckets.reduce((a, b) => a + b.raysCast, 0);
        const totalRtMs = completedBuckets.reduce((a, b) => a + b.tRaytraceMs, 0);
        const activeContributors = Object.values(nodeStats).filter((s) => s.buckets > 0);
        const modeSummary =
          activeContributors.length > 1
            ? "coop_buckets"
            : (activeContributors[0]?.mode ?? "buckets");
        const labelSummary =
          activeContributors.length > 1
            ? activeContributors.map((s) => `${s.hasCuda ? "GPU" : "CPU"}:${s.buckets}`).join(" + ")
            : (activeContributors[0]?.label ?? "Cluster");

        // Persist aggregate bucket run into SQLite history
        try {
          this.ctx.storage.sql.exec(
            `INSERT INTO benchmark_runs (
              id, created_at, job_type, scene, width, height, spp, max_bounces, nlm_enabled,
              node_id, node_label, mode, t_raytrace_ms, t_denoise_ms, t_transfer_ms,
              t_encode_ms, t_network_ms, t_total_ms, rays_cast
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
            bucketJobId,
            new Date().toISOString(),
            "buckets_pt",
            params.scene ?? "cornell",
            fullW,
            fullH,
            params.spp ?? 32,
            params.maxBounces ?? 5,
            0,
            activeContributors.length > 1 ? "cluster-coop" : (activeContributors[0]?.nodeId ?? "cluster"),
            labelSummary,
            modeSummary,
            Math.round(totalRtMs * 10) / 10,
            0,
            0,
            0,
            Math.max(0, Math.round((wallMs - totalRtMs / Math.max(1, activeContributors.length)) * 10) / 10),
            wallMs,
            totalRays
          );
        } catch {
          // ignore
        }

        // Avoid sending duplicate bucket JPEGs over HTTP when client already received them via WebSocket
        const omitJpegs = body.streamedViaWs === true && this.ctx.getWebSockets("client").length > 0;
        const responseBuckets = omitJpegs
          ? completedBuckets.map(({ jpegB64: _drop, ...meta }) => meta)
          : completedBuckets;

        return Response.json({
          bucketJobId,
          width: fullW,
          height: fullH,
          totalBuckets,
          completed: completedBuckets.length,
          failed: failedCount,
          speculativeWins,
          wallMs,
          totalRays,
          nodeStats: Object.values(nodeStats),
          buckets: responseBuckets,
        });
      } catch (err) {
        return Response.json(
          { error: err instanceof Error ? err.message : String(err) },
          { status: 500 }
        );
      }
    }

    // Heterogeneous Parallel Stage 2: GPU CUDA runs NLM Denoise while CPU OpenMP runs Bloom Post-FX in parallel!
    if (url.pathname === "/api/finalize" && request.method === "POST") {
      try {
        const body = (await request.json()) as {
          imageB64: string;
          nlmEnabled?: boolean;
          bloomEnabled?: boolean;
          params?: RenderParams;
        };
        if (!body.imageB64) {
          return Response.json({ error: "Missing stitched imageB64" }, { status: 400 });
        }

        const nodes = this.listNodesPublic();
        if (nodes.length === 0) {
          return Response.json({ error: "Nenhum nó conectado" }, { status: 503 });
        }

        const gpuNode = nodes.find((n) => n.hasCuda);
        const cpuNode = nodes.find((n) => !n.hasCuda);
        const params = body.params ?? {};
        const runNlm = body.nlmEnabled !== false;
        const runBloom = body.bloomEnabled === true;

        const t0 = Date.now();
        let nlmTask: Promise<JobResultPayload> | null = null;
        let bloomTask: Promise<JobResultPayload> | null = null;

        if (runNlm) {
          const nlmNode = gpuNode ?? nodes[0];
          const nlmMode = nlmNode.capabilities.includes("cuda_shared")
            ? "cuda_shared"
            : nlmNode.capabilities.includes("cpu_omp")
              ? "cpu_omp"
              : "cpu_seq";
          nlmTask = this.dispatchJob({
            jobType: "denoise_image",
            params: { ...params, mode: nlmMode, nlmEnabled: true },
            imageB64: body.imageB64,
            preferredNodeId: nlmNode.nodeId,
            requestedMode: nlmMode,
            allowFailover: true,
            saveHistory: true,
          });
        }

        if (runBloom) {
          // Prefer CPU node so CPU runs Bloom Post-FX truly IN PARALLEL with GPU NLM!
          const fxNode = cpuNode ?? nodes[0];
          const fxMode = fxNode.capabilities.includes("cpu_omp") ? "cpu_omp" : "cpu_seq";
          bloomTask = this.dispatchJob({
            jobType: "postfx_bloom",
            params: { ...params, mode: fxMode },
            imageB64: body.imageB64,
            preferredNodeId: fxNode.nodeId,
            requestedMode: fxMode,
            allowFailover: true,
            saveHistory: false,
          });
        }

        const [nlmRes, bloomRes] = await Promise.all([
          nlmTask ? nlmTask.catch((e) => ({ error: String(e) })) : Promise.resolve(null),
          bloomTask ? bloomTask.catch((e) => ({ error: String(e) })) : Promise.resolve(null),
        ]);

        const parallelExecuted = Boolean(
          runNlm && runBloom && gpuNode && cpuNode && gpuNode.nodeId !== cpuNode.nodeId
        );

        // Trim redundant fields in /api/finalize response to cut return bandwidth in half
        const slimNlm =
          nlmRes && !("error" in nlmRes)
            ? { ...nlmRes, rawJpegB64: "" }
            : nlmRes;
        const slimBloom =
          bloomRes && !("error" in bloomRes) && runNlm
            ? { ...bloomRes, denoisedJpegB64: "" }
            : bloomRes;

        return Response.json({
          wallMs: Date.now() - t0,
          parallelExecuted,
          nlm: slimNlm,
          bloom: slimBloom,
        });
      } catch (err) {
        return Response.json(
          { error: err instanceof Error ? err.message : String(err) },
          { status: 500 }
        );
      }
    }

    if (url.pathname === "/api/race" && request.method === "POST") {
      try {
        const body = (await request.json()) as {
          jobType?: string;
          params?: RenderParams;
          imageB64?: string;
          leftNodeId?: string;
          leftMode?: string;
          rightNodeId?: string;
          rightMode?: string;
        };

        const nodes = this.listNodesPublic();
        if (nodes.length === 0) {
          return Response.json(
            { error: "Nenhum nó conectado para iniciar a corrida." },
            { status: 503 }
          );
        }

        // Default lanes: Left = CPU OpenMP node, Right = CUDA GPU node (falls back gracefully if 1 node)
        const cpuNode = nodes.find((n) => !n.hasCuda) ?? nodes[0];
        const gpuNode = nodes.find((n) => n.hasCuda) ?? nodes[nodes.length - 1];

        const leftNodeId = body.leftNodeId || cpuNode.nodeId;
        const leftMode =
          body.leftMode ||
          (cpuNode.capabilities.includes("cpu_omp") ? "cpu_omp" : "cpu_seq");

        const rightNodeId = body.rightNodeId || gpuNode.nodeId;
        const rightMode =
          body.rightMode ||
          (gpuNode.capabilities.includes("cuda_shared")
            ? "cuda_shared"
            : gpuNode.capabilities.includes("cpu_omp")
              ? "cpu_omp"
              : "cpu_seq");

        const raceId = crypto.randomUUID();
        this.broadcastToClients({
          type: "race_started",
          raceId,
          left: { nodeId: leftNodeId, mode: leftMode },
          right: { nodeId: rightNodeId, mode: rightMode },
        });

        const baseParams = body.params ?? {};
        const jobType = body.jobType ?? "path_trace";
        const imageB64 = body.imageB64 ?? "";

        const [leftRes, rightRes] = await Promise.allSettled([
          this.dispatchJob({
            jobType,
            params: { ...baseParams, mode: leftMode },
            imageB64,
            preferredNodeId: leftNodeId,
            requestedMode: leftMode,
            raceId,
            lane: "left",
            allowFailover: false,
          }),
          this.dispatchJob({
            jobType,
            params: { ...baseParams, mode: rightMode },
            imageB64,
            preferredNodeId: rightNodeId,
            requestedMode: rightMode,
            raceId,
            lane: "right",
            allowFailover: false,
          }),
        ]);

        const results = [
          leftRes.status === "fulfilled"
            ? { lane: "left", ok: true, ...leftRes.value }
            : { lane: "left", ok: false, error: leftRes.reason?.message ?? "Failed" },
          rightRes.status === "fulfilled"
            ? { lane: "right", ok: true, ...rightRes.value }
            : { lane: "right", ok: false, error: rightRes.reason?.message ?? "Failed" },
        ];

        return Response.json({ raceId, results });
      } catch (err) {
        return Response.json(
          { error: err instanceof Error ? err.message : String(err) },
          { status: 500 }
        );
      }
    }

    return new Response("Not Found", { status: 404 });
  }

  async webSocketMessage(ws: WebSocket, message: string | ArrayBuffer): Promise<void> {
    if (typeof message !== "string") return;

    const att = ws.deserializeAttachment() as WsAttachment | null;
    if (!att) return;

    let msg: Record<string, unknown>;
    try {
      msg = JSON.parse(message) as Record<string, unknown>;
    } catch {
      return;
    }

    if (att.role === "client") {
      if (msg.type === "get_nodes") {
        ws.send(JSON.stringify({ type: "nodes_update", nodes: this.listNodesPublic() }));
      }
      return;
    }

    // Node messages
    const mtype = String(msg.type ?? "");
    if (mtype === "register") {
      att.label = String(msg.label ?? att.nodeId);
      att.deviceName = String(msg.deviceName ?? "Unknown Device");
      att.capabilities = Array.isArray(msg.capabilities)
        ? (msg.capabilities as string[])
        : ["cpu_seq"];
      att.hasCuda = Boolean(msg.hasCuda);
      att.cpuThreads = Number(msg.cpuThreads ?? 1);
      att.platform = String(msg.platform ?? "unknown");
      ws.serializeAttachment(att);

      console.log(
        JSON.stringify({
          message: "node registered",
          nodeId: att.nodeId,
          label: att.label,
          hasCuda: att.hasCuda,
          capabilities: att.capabilities,
        })
      );
      this.broadcastNodes();
      return;
    }

    if (mtype === "job_started") {
      const jobId = String(msg.jobId ?? "");
      const pending = this.pendingJobs.get(jobId);
      if (pending && !pending.silentEvents) {
        this.broadcastToClients({
          type: "job_started",
          jobId,
          raceId: pending.raceId,
          lane: pending.lane,
          nodeId: att.nodeId,
          nodeLabel: att.label,
          mode: pending.params.mode,
        });
      }
      return;
    }

    if (mtype === "job_image_part") {
      const jobId = String(msg.jobId ?? "");
      const pending = this.pendingJobs.get(jobId);
      if (pending && msg.part === "raw") {
        pending.rawPartB64 = String(msg.dataB64 ?? "");
      }
      return;
    }

    if (mtype === "job_result") {
      const jobId = String(msg.jobId ?? "");
      const pending = this.pendingJobs.get(jobId);
      if (!pending) return;

      clearTimeout(pending.timeoutId);
      this.pendingJobs.delete(jobId);
      if (!pending.silentEvents) {
        this.setNodeBusy(att.nodeId, false, null);
      }

      const wallMs = Date.now() - pending.dispatchedAt;
      const rawMetrics = (msg.metrics ?? {}) as Record<string, number>;
      const engineTotal = Number(rawMetrics.tEngineTotalMs ?? 0);
      const netMs = Math.max(0, Math.round((wallMs - engineTotal) * 1000) / 1000);

      const rawB64 = String(msg.rawJpegB64 ?? "") || pending.rawPartB64;
      const dnB64 = String(msg.denoisedJpegB64 ?? "");

      const result: JobResultPayload = {
        jobId,
        raceId: pending.raceId,
        lane: pending.lane,
        nodeId: att.nodeId,
        nodeLabel: String(msg.nodeLabel ?? att.label),
        deviceName: String(msg.deviceName ?? att.deviceName),
        mode: String(msg.mode ?? pending.params.mode ?? "cpu_omp"),
        width: Number(msg.width ?? 0),
        height: Number(msg.height ?? 0),
        metrics: {
          tRaytraceMs: Number(rawMetrics.tRaytraceMs ?? 0),
          tDenoiseMs: Number(rawMetrics.tDenoiseMs ?? 0),
          tH2dMs: Number(rawMetrics.tH2dMs ?? 0),
          tD2hMs: Number(rawMetrics.tD2hMs ?? 0),
          tTransferMs: Number(rawMetrics.tTransferMs ?? 0),
          tEncodeMs: Number(rawMetrics.tEncodeMs ?? 0),
          tEngineTotalMs: engineTotal,
          tNetworkMs: netMs,
          tTotalMs: Math.round(wallMs * 1000) / 1000,
          raysCast: Number(rawMetrics.raysCast ?? 0),
        },
        rawJpegB64: rawB64,
        denoisedJpegB64: dnB64,
        failoverUsed: pending.failoverUsed,
        failoverReason: pending.failoverReason,
      };

      if (pending.saveHistory) {
        this.saveBenchmarkRun(pending, result);
      }
      if (!pending.silentEvents) {
        const previewB64 = pending.lane ? (result.denoisedJpegB64 || result.rawJpegB64) : "";
        this.broadcastToClients({
          type: "job_completed",
          jobId,
          raceId: pending.raceId,
          lane: pending.lane,
          nodeId: result.nodeId,
          nodeLabel: result.nodeLabel,
          mode: result.mode,
          metrics: result.metrics,
          previewJpegB64: previewB64.length < 750_000 ? previewB64 : "",
          failoverUsed: result.failoverUsed,
          failoverReason: result.failoverReason,
        });
      }

      pending.resolve(result);
      return;
    }

    if (mtype === "job_error") {
      const jobId = String(msg.jobId ?? "");
      const pending = this.pendingJobs.get(jobId);
      if (!pending) return;

      clearTimeout(pending.timeoutId);
      this.pendingJobs.delete(jobId);
      if (!pending.silentEvents) {
        this.setNodeBusy(att.nodeId, false, null);
      }
      pending.reject(new Error(String(msg.error ?? "Engine job failed")));
    }
  }

  private handleNodeDisconnect(ws: WebSocket): void {
    const att = ws.deserializeAttachment() as WsAttachment | null;
    if (!att || att.role !== "node") return;

    const droppedNodeId = att.nodeId;
    const droppedLabel = att.label;
    console.log(JSON.stringify({ message: "node disconnected", nodeId: droppedNodeId }));

    // Handle any in-flight jobs belonging to the disconnected node (live mid-job failover!)
    for (const [jobId, pending] of Array.from(this.pendingJobs.entries())) {
      if (pending.nodeId !== droppedNodeId) continue;

      if (pending.allowFailover) {
        const backup = this.pickNodeForRequest(undefined, "auto", droppedNodeId);
        if (backup) {
          pending.nodeId = backup.meta.nodeId;
          pending.params = { ...pending.params, mode: backup.resolvedMode };
          pending.allowFailover = false; // prevent infinite loop
          pending.failoverUsed = true;
          pending.failoverReason = `Nó ${droppedLabel} caiu durante a execução — failover ao vivo para ${backup.meta.label} (${backup.resolvedMode})`;
          pending.rawPartB64 = "";
          this.setNodeBusy(backup.meta.nodeId, true, jobId);

          try {
            backup.ws.send(
              JSON.stringify({
                type: "job",
                jobId,
                raceId: pending.raceId,
                jobType: pending.jobType,
                params: pending.params,
                imageB64: pending.imageB64,
              })
            );
            this.broadcastToClients({
              type: "failover_triggered",
              jobId,
              fromNode: droppedLabel,
              toNode: backup.meta.label,
              mode: backup.resolvedMode,
              reason: pending.failoverReason,
            });
            continue;
          } catch {
            // fall through to reject
          }
        }
      }

      clearTimeout(pending.timeoutId);
      this.pendingJobs.delete(jobId);
      pending.reject(new Error(`Nó ${droppedLabel} desconectou durante o processamento.`));
    }

    this.broadcastNodes();
  }

  async webSocketClose(ws: WebSocket): Promise<void> {
    this.handleNodeDisconnect(ws);
  }

  async webSocketError(ws: WebSocket): Promise<void> {
    this.handleNodeDisconnect(ws);
  }
}
