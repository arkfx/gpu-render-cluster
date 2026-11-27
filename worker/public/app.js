(() => {
  const $ = (id) => document.getElementById(id);

  let currentTab = "pathtrace";
  let nodes = [];
  let offlineMode = false;
  let historyRuns = [];
  let uploadedImageSource = null;
  let uploadedBase64 = "";
  let sliderPct = 50;
  let draggingSlider = false;
  let raceIntervals = { left: null, right: null };
  let isBusy = false;

  // Live Cinema 4D bucket state
  let activeBucketJobId = null;
  let activeBucketsMap = new Map(); // key -> { tileX, tileY, tileW, tileH, nodeLabel, hasCuda }
  let bucketContrib = new Map();    // nodeLabel -> { count, hasCuda }
  let expectedBuckets = 0;
  let paintedBucketKeys = new Set();
  let allBucketsPaintedResolve = null;
  let allBucketsPaintedPromise = null;

  // Layer sources for final output inspection (Raw / GPU NLM / CPU Bloom / Composited)
  let layerImages = { raw: "", nlm: "", bloom: "", final: "" };

  const bindRange = (id, outId, fmt = (v) => v) => {
    const el = $(id);
    const out = $(outId);
    const sync = () => { out.textContent = fmt(el.value); };
    el.addEventListener("input", sync);
    sync();
    return sync;
  };
  const syncSpp = bindRange("sppRange", "sppVal");
  bindRange("bouncesRange", "bouncesVal");
  const syncYaw = bindRange("yawRange", "yawVal", (v) => `${Math.round(Number(v))}°`);
  const syncPitch = bindRange("pitchRange", "pitchVal", (v) => `${Math.round(Number(v))}°`);
  const syncDist = bindRange("distRange", "distVal", (v) => Number(v).toFixed(1));
  bindRange("patchRange", "patchVal");
  bindRange("searchRange", "searchVal");
  bindRange("nlmHRange", "nlmHVal");
  bindRange("noiseRange", "noiseVal");

  // Quick SPP preset buttons
  document.querySelectorAll(".q-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      $("sppRange").value = btn.dataset.spp;
      syncSpp();
    });
  });

  function applySceneBounds(sceneKey, resetValues = true) {
    const b = window.WireframeViewport.getBounds(sceneKey);
    $("yawRange").min = b.minYaw;
    $("yawRange").max = b.maxYaw;
    $("pitchRange").min = b.minPitch;
    $("pitchRange").max = b.maxPitch;
    $("distRange").min = b.minDist;
    $("distRange").max = b.maxDist;

    if (resetValues) {
      $("yawRange").value = b.def[0];
      $("pitchRange").value = b.def[1];
      $("distRange").value = b.def[2];
    } else {
      $("yawRange").value = Math.max(b.minYaw, Math.min(b.maxYaw, Number($("yawRange").value)));
      $("pitchRange").value = Math.max(b.minPitch, Math.min(b.maxPitch, Number($("pitchRange").value)));
      $("distRange").value = Math.max(b.minDist, Math.min(b.maxDist, Number($("distRange").value)));
    }
    syncYaw(); syncPitch(); syncDist();
    updateCamHud();
  }

  function updateCamHud() {
    const b = window.WireframeViewport.getBounds($("sceneSelect").value);
    const y = Math.round(Number($("yawRange").value));
    const p = Math.round(Number($("pitchRange").value));
    const d = Number($("distRange").value).toFixed(1);
    $("vpCamOverlay").textContent = `${b.label} • Yaw ${y}° Pitch ${p}° Dist ${d}`;
  }

  // Initialize crisp Wireframe Viewport (NO auto-render on orbit!)
  let vp3d = null;
  if (window.WireframeViewport && $("glViewport")) {
    vp3d = new window.WireframeViewport($("glViewport"), $("gizmoCanvas"), {
      onCameraChange: (yaw, pitch, dist) => {
        $("yawRange").value = Math.round(yaw);
        $("pitchRange").value = Math.round(pitch);
        $("distRange").value = dist.toFixed(1);
        syncYaw(); syncPitch(); syncDist();
        updateCamHud();
      },
    });
    applySceneBounds($("sceneSelect").value, true);
  }

  document.querySelectorAll(".pill-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".pill-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const stage = $("viewportStage");
      stage.classList.remove("mode-split", "mode-3d", "mode-render");
      stage.classList.add(`mode-${btn.dataset.view}`);
      if (vp3d) vp3d.dirty = true;
      setTimeout(() => updateSlider(sliderPct), 50);
    });
  });

  $("btnGridToggle").addEventListener("click", () => {
    const active = $("btnGridToggle").classList.toggle("active");
    if (vp3d) vp3d.setShowGrid(active);
  });

  $("btnResetCam").addEventListener("click", () => {
    const sc = $("sceneSelect").value;
    applySceneBounds(sc, true);
    if (vp3d) vp3d.setScene(sc, true);
  });

  $("sceneSelect").addEventListener("change", () => {
    const sc = $("sceneSelect").value;
    applySceneBounds(sc, true);
    if (vp3d) vp3d.setScene(sc, true);
  });

  ["yawRange", "pitchRange", "distRange"].forEach((id) => {
    $(id).addEventListener("input", () => {
      if (vp3d) {
        vp3d.setCamera(
          Number($("yawRange").value),
          Number($("pitchRange").value),
          Number($("distRange").value)
        );
      }
      updateCamHud();
    });
  });

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-content").forEach((c) => c.classList.remove("active"));
      btn.classList.add("active");
      currentTab = btn.dataset.tab;
      $(`tab-${currentTab}`).classList.add("active");
    });
  });

  // Output layer selector (Final GPU+CPU / GPU NLM / CPU Bloom map)
  document.querySelectorAll(".layer-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".layer-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const key = btn.dataset.layer;
      if (layerImages[key]) {
        $("imgDenoised").src = layerImages[key];
        $("tagAfter").textContent =
          key === "bloom" ? "MAPA BLOOM (CPU OpenMP)" :
          key === "nlm" ? "DEPOIS (Só NLM GPU)" : "DEPOIS (NLM GPU + Bloom CPU)";
      }
    });
  });

  function showBanner(msg, isError = false) {
    const b = $("failoverBanner");
    b.textContent = msg;
    b.classList.toggle("error", isError);
    b.classList.remove("hidden");
  }
  function hideBanner() { $("failoverBanner").classList.add("hidden"); }

  // Image Upload + Resize + Synthetic Gaussian Noise
  const dropzone = $("uploadDropzone");
  const fileInput = $("imageFileInput");
  dropzone.addEventListener("click", () => fileInput.click());
  dropzone.addEventListener("dragover", (e) => { e.preventDefault(); });
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    if (e.dataTransfer.files?.[0]) handleImageFile(e.dataTransfer.files[0]);
  });
  fileInput.addEventListener("change", () => {
    if (fileInput.files?.[0]) handleImageFile(fileInput.files[0]);
  });
  $("noiseRange").addEventListener("input", renderUploadCanvas);

  function handleImageFile(file) {
    const reader = new FileReader();
    reader.onload = () => {
      const img = new Image();
      img.onload = () => {
        uploadedImageSource = img;
        $("uploadPreviewWrap").classList.remove("hidden");
        renderUploadCanvas();
      };
      img.src = reader.result;
    };
    reader.readAsDataURL(file);
  }

  function renderUploadCanvas() {
    if (!uploadedImageSource) return;
    const maxW = 960, maxH = 540;
    let w = uploadedImageSource.width, h = uploadedImageSource.height;
    const scale = Math.min(1, maxW / w, maxH / h);
    w = Math.max(64, Math.round(w * scale));
    h = Math.max(64, Math.round(h * scale));
    const canvas = $("uploadCanvas");
    canvas.width = w; canvas.height = h;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(uploadedImageSource, 0, 0, w, h);

    const sigma = Number($("noiseRange").value);
    if (sigma > 0) {
      const imgData = ctx.getImageData(0, 0, w, h);
      const d = imgData.data;
      let s = 1337;
      const rand = () => { s = (s * 1664525 + 1013904223) >>> 0; return (s + 1) / 4294967297; };
      for (let i = 0; i < d.length; i += 4) {
        const u1 = rand(), u2 = rand();
        const z0 = Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
        const z1 = Math.sqrt(-2 * Math.log(u1)) * Math.sin(2 * Math.PI * u2);
        const z2 = (rand() - 0.5) * 3.46;
        d[i]     = Math.max(0, Math.min(255, d[i]     + z0 * sigma));
        d[i + 1] = Math.max(0, Math.min(255, d[i + 1] + z1 * sigma));
        d[i + 2] = Math.max(0, Math.min(255, d[i + 2] + z2 * sigma));
      }
      ctx.putImageData(imgData, 0, 0);
    }
    const dataUrl = canvas.toDataURL("image/jpeg", 0.90);
    uploadedBase64 = dataUrl.split(",")[1] || "";
    const kb = Math.round((uploadedBase64.length * 0.75) / 1024);
    $("uploadInfo").textContent = `Pronta: ${w}×${h} (~${kb} KB JPEG)`;
  }

  // Interactive Before / After Slider
  function updateSlider(pct) {
    sliderPct = Math.max(0, Math.min(100, pct));
    $("rawOverlay").style.width = `${sliderPct}%`;
    $("sliderHandle").style.left = `${sliderPct}%`;
    const box = $("compareContainer");
    const rawImg = $("imgRaw");
    if (box.clientWidth > 0) {
      rawImg.style.width = `${box.clientWidth}px`;
      rawImg.style.height = `${box.clientHeight}px`;
    }
  }
  const compareBox = $("compareContainer");
  const handleMove = (clientX) => {
    const rect = compareBox.getBoundingClientRect();
    if (rect.width <= 0) return;
    updateSlider(((clientX - rect.left) / rect.width) * 100);
  };
  compareBox.addEventListener("mousedown", (e) => { draggingSlider = true; handleMove(e.clientX); });
  window.addEventListener("mouseup", () => { draggingSlider = false; });
  window.addEventListener("mousemove", (e) => { if (draggingSlider) handleMove(e.clientX); });
  compareBox.addEventListener("touchstart", (e) => { draggingSlider = true; handleMove(e.touches[0].clientX); }, { passive: true });
  window.addEventListener("touchend", () => { draggingSlider = false; });
  window.addEventListener("touchmove", (e) => { if (draggingSlider && e.touches[0]) handleMove(e.touches[0].clientX); }, { passive: true });
  window.addEventListener("resize", () => updateSlider(sliderPct));

  function hideBucketCanvases() {
    $("bucketCanvas").classList.add("hidden");
    $("bucketOverlay").classList.add("hidden");
    $("bucketProgressWrap").classList.add("hidden");
  }

  function showComparisonImages(rawUrl, afterUrl, afterLabel, showLayers = false) {
    hideBucketCanvases();
    $("emptyState").classList.add("hidden");
    $("imgDenoised").src = afterUrl;
    $("imgDenoised").classList.remove("hidden");

    if (afterUrl && afterUrl !== rawUrl) {
      $("imgRaw").src = rawUrl;
      $("rawOverlay").classList.remove("hidden");
      $("sliderHandle").classList.remove("hidden");
      $("tagBefore").classList.remove("hidden");
      $("tagAfter").classList.remove("hidden");
      $("tagAfter").textContent = afterLabel || "DEPOIS (NLM)";
      $("imgDenoised").onload = () => updateSlider(sliderPct);
    } else {
      $("rawOverlay").classList.add("hidden");
      $("sliderHandle").classList.add("hidden");
      $("tagBefore").classList.add("hidden");
      $("tagAfter").classList.add("hidden");
    }

    $("layerPills").classList.toggle("hidden", !showLayers);
  }

  function displaySingleResult(res) {
    const rawUrl = `data:image/jpeg;base64,${res.rawJpegB64}`;
    const dnUrl = res.denoisedJpegB64 ? `data:image/jpeg;base64,${res.denoisedJpegB64}` : rawUrl;
    layerImages = { raw: rawUrl, nlm: dnUrl, bloom: "", final: dnUrl };
    showComparisonImages(rawUrl, dnUrl, "DEPOIS (NLM)", false);

    const m = res.metrics;
    const mrays = m.raysCast > 0 && m.tRaytraceMs > 0
      ? ` • ${(m.raysCast / (m.tRaytraceMs * 1000)).toFixed(1)} MRays/s`
      : "";
    $("viewerTitle").textContent = `${res.nodeLabel} (${res.mode})`;
    $("viewerMeta").textContent = `${res.width}×${res.height} • ${res.mode} • ${m.tTotalMs.toFixed(0)} ms${mrays}`;
    renderBreakdown({
      rt: m.tRaytraceMs, nlm: m.tDenoiseMs, bloom: 0, pcie: m.tTransferMs, net: m.tNetworkMs, total: m.tTotalMs
    });

    if (res.failoverUsed && res.failoverReason) {
      showBanner(`⚡ Failover Automático: ${res.failoverReason}`, false);
    }
  }

  function renderBreakdown(t) {
    $("breakdownWrap").classList.remove("hidden");
    const total = Math.max(0.01, t.total);
    const segs = [
      { cls: "c-rt",    label: "Path Tracing", val: t.rt || 0 },
      { cls: "c-nlm",   label: "NLM (GPU)",    val: t.nlm || 0 },
      { cls: "c-bloom", label: "Bloom (CPU)",  val: t.bloom || 0 },
      { cls: "c-pcie",  label: "PCIe",         val: t.pcie || 0 },
      { cls: "c-net",   label: "Rede",         val: t.net || 0 },
    ];
    $("breakdownStats").innerHTML = segs
      .filter((s) => s.val > 0 || s.cls === "c-rt" || s.cls === "c-net")
      .map((s) => `<span><strong>${s.label}:</strong> ${s.val.toFixed(1)} ms</span>`)
      .join("") + `<span><strong>Total:</strong> ${t.total.toFixed(1)} ms</span>`;

    const sumParts = Math.max(0.01, segs.reduce((a, b) => a + b.val, 0));
    $("stackedBar").innerHTML = segs
      .map((s) => `<div class="seg ${s.cls}" style="width:${((s.val / sumParts) * 100).toFixed(2)}%" title="${s.label}: ${s.val.toFixed(1)} ms"></div>`)
      .join("");
  }

  function renderNodes(list) {
    nodes = list || [];
    const bar = $("nodesBar");
    if (nodes.length === 0) {
      bar.innerHTML = `<span class="badge badge-muted">Nenhum nó conectado</span>`;
    } else {
      bar.innerHTML = nodes.map((n) => {
        const cls = n.busy ? "badge-busy" : (n.hasCuda ? "badge-cuda" : "badge-online");
        const icon = n.busy ? "⏳" : (n.hasCuda ? "⚡" : "🟢");
        return `<span class="badge ${cls}" title="${n.deviceName} | modos: ${(n.capabilities || []).join(', ')}">${icon} ${n.label}</span>`;
      }).join("");
    }

    const fillSelect = (id, firstLabel) => {
      const sel = $(id);
      const prev = sel.value;
      sel.innerHTML = `<option value="${id === 'nodeSelect' ? 'auto' : ''}">${firstLabel}</option>` +
        nodes.map((n) => `<option value="${n.nodeId}">${n.label} (${n.hasCuda ? 'GPU' : 'CPU'})</option>`).join("");
      if ([...sel.options].some((o) => o.value === prev)) sel.value = prev;
    };
    fillSelect("nodeSelect", "Automático (Prefere GPU CUDA + Failover)");
    fillSelect("raceLeftNode", "Auto (CPU)");
    fillSelect("raceRightNode", "Auto (GPU)");
  }

  function buildPayload() {
    const [w, h] = $("resSelect").value.split("x").map(Number);
    const params = {
      mode: $("modeSelect").value,
      scene: $("sceneSelect").value,
      width: w,
      height: h,
      spp: Number($("sppRange").value),
      maxBounces: Number($("bouncesRange").value),
      camYaw: Number($("yawRange").value),
      camPitch: Number($("pitchRange").value),
      camDist: Number($("distRange").value),
      nlmEnabled: $("nlmEnabled").checked,
      nlmPatchRadius: Number($("patchRange").value),
      nlmSearchRadius: Number($("searchRange").value),
      nlmH: Number($("nlmHRange").value),
      seed: 42,
    };
    if (currentTab === "upload") {
      if (!uploadedBase64) throw new Error("Selecione uma foto na aba Upload antes de executar.");
      return { jobType: "denoise_image", params: { ...params, nlmEnabled: true }, imageB64: uploadedBase64 };
    }
    return { jobType: "path_trace", params };
  }

  function setBusy(busy) {
    isBusy = busy;
    $("btnBuckets").disabled = busy;
    $("btnRender").disabled = busy;
    $("btnRace").disabled = busy;
  }

  // ===== CINEMA 4D LIVE BUCKET RENDERING =====
  function initBucketCanvas(w, h, cols, rows) {
    $("emptyState").classList.add("hidden");
    $("imgDenoised").classList.add("hidden");
    $("rawOverlay").classList.add("hidden");
    $("sliderHandle").classList.add("hidden");
    $("tagBefore").classList.add("hidden");
    $("tagAfter").classList.add("hidden");
    $("layerPills").classList.add("hidden");

    const bc = $("bucketCanvas");
    const bo = $("bucketOverlay");
    bc.width = w; bc.height = h;
    bo.width = w; bo.height = h;
    bc.classList.remove("hidden");
    bo.classList.remove("hidden");
    $("bucketProgressWrap").classList.remove("hidden");
    $("bpFill").style.width = "0%";
    $("bpStatusText").textContent = `Iniciando ${cols * rows} buckets distribuídos...`;
    $("bpNodeContrib").textContent = "";

    // Draw subtle Cinema 4D empty bucket grid backdrop
    const ctx = bc.getContext("2d");
    ctx.fillStyle = "#0a0d14";
    ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = "rgba(148, 163, 184, 0.14)";
    ctx.lineWidth = 1;
    for (let c = 1; c < cols; c++) {
      const x = Math.floor((c * w) / cols) + 0.5;
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
    }
    for (let r = 1; r < rows; r++) {
      const y = Math.floor((r * h) / rows) + 0.5;
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
    }

    activeBucketsMap.clear();
    bucketContrib.clear();
    expectedBuckets = cols * rows;
    paintedBucketKeys = new Set();
    allBucketsPaintedPromise = new Promise((resolve) => {
      allBucketsPaintedResolve = resolve;
    });
    redrawBucketOverlay();
  }

  function redrawBucketOverlay() {
    const bo = $("bucketOverlay");
    const ctx = bo.getContext("2d");
    ctx.clearRect(0, 0, bo.width, bo.height);

    for (const b of activeBucketsMap.values()) {
      const col = b.hasCuda ? "#38bdf8" : "#f59e0b";
      const pad = 2;
      const x = b.tileX + pad, y = b.tileY + pad;
      const w = b.tileW - pad * 2, h = b.tileH - pad * 2;
      const cl = Math.min(14, w * 0.25, h * 0.25);

      ctx.fillStyle = b.hasCuda ? "rgba(56, 189, 248, 0.08)" : "rgba(245, 158, 11, 0.08)";
      ctx.fillRect(x, y, w, h);

      // Authentic Cinema 4D glowing corner brackets!
      ctx.strokeStyle = col;
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      // Top-left
      ctx.moveTo(x, y + cl); ctx.lineTo(x, y); ctx.lineTo(x + cl, y);
      // Top-right
      ctx.moveTo(x + w - cl, y); ctx.lineTo(x + w, y); ctx.lineTo(x + w, y + cl);
      // Bottom-left
      ctx.moveTo(x, y + h - cl); ctx.lineTo(x, y + h); ctx.lineTo(x + cl, y + h);
      // Bottom-right
      ctx.moveTo(x + w - cl, y + h); ctx.lineTo(x + w, y + h); ctx.lineTo(x + w, y + h - cl);
      ctx.stroke();

      // Node tag inside active bucket
      const tag = b.hasCuda ? "⚡ GPU" : "🟢 CPU";
      ctx.font = "bold 11px ui-monospace, monospace";
      ctx.fillStyle = "rgba(11,15,23,0.78)";
      ctx.fillRect(x + 5, y + 5, 56, 16);
      ctx.fillStyle = col;
      ctx.fillText(tag, x + 9, y + 16);
    }
  }

  function paintCompletedBucket(msg) {
    const key = `${msg.tileX},${msg.tileY}`;
    activeBucketsMap.delete(key);
    redrawBucketOverlay();

    const prev = bucketContrib.get(msg.nodeLabel) || { count: 0, hasCuda: msg.hasCuda };
    prev.count++;
    bucketContrib.set(msg.nodeLabel, prev);

    const img = new Image();
    img.onload = () => {
      const ctx = $("bucketCanvas").getContext("2d");
      ctx.drawImage(img, msg.tileX, msg.tileY, msg.tileW, msg.tileH);
      paintedBucketKeys.add(key);
      if (allBucketsPaintedResolve && paintedBucketKeys.size >= expectedBuckets) {
        allBucketsPaintedResolve();
        allBucketsPaintedResolve = null;
      }
    };
    img.onerror = () => {
      paintedBucketKeys.add(key);
      if (allBucketsPaintedResolve && paintedBucketKeys.size >= expectedBuckets) {
        allBucketsPaintedResolve();
        allBucketsPaintedResolve = null;
      }
    };
    img.src = `data:image/jpeg;base64,${msg.jpegB64}`;

    const pct = Math.round((msg.doneCount / Math.max(1, msg.totalBuckets)) * 100);
    $("bpFill").style.width = `${pct}%`;
    $("bpStatusText").textContent = `Bucket ${msg.doneCount}/${msg.totalBuckets} (${pct}%)`;
    $("bpNodeContrib").textContent = [...bucketContrib.entries()]
      .map(([lbl, st]) => `${st.hasCuda ? "⚡" : "🟢"} ${lbl}: ${st.count}`)
      .join("  |  ");
  }

  // Blend GPU NLM Denoised image + CPU OpenMP Bloom Glow Map via 'screen' composite!
  function compositeGpuNlmAndCpuBloom(nlmUrl, bloomGlowUrl, w, h) {
    return new Promise((resolve) => {
      const i1 = new Image();
      const i2 = new Image();
      let loaded = 0;
      const done = () => {
        if (++loaded < 2) return;
        const c = document.createElement("canvas");
        c.width = w; c.height = h;
        const ctx = c.getContext("2d");
        ctx.drawImage(i1, 0, 0, w, h);
        ctx.globalCompositeOperation = "screen";
        ctx.globalAlpha = 0.85;
        ctx.drawImage(i2, 0, 0, w, h);
        ctx.globalCompositeOperation = "source-over";
        ctx.globalAlpha = 1.0;
        resolve(c.toDataURL("image/jpeg", 0.92));
      };
      i1.onload = done; i2.onload = done;
      i1.src = nlmUrl; i2.src = bloomGlowUrl;
    });
  }

  $("btnBuckets").addEventListener("click", async () => {
    hideBanner();
    if (currentTab === "upload") {
      $("btnRender").click();
      return;
    }

    const body = buildPayload();
    const [cols, rows] = $("bucketGridSelect").value.split("x").map(Number);
    const fullW = body.params.width;
    const fullH = body.params.height;

    setBusy(true);
    initBucketCanvas(fullW, fullH, cols, rows);

    const t0 = performance.now();
    const timerEl = $("liveTimer");
    timerEl.classList.remove("hidden", "winner");
    const iv = setInterval(() => {
      timerEl.textContent = `${((performance.now() - t0) / 1000).toFixed(2)} s`;
    }, 50);

    try {
      const wsReady = Boolean(clientWs && clientWs.readyState === WebSocket.OPEN && !offlineMode);
      const resp = await fetch("/api/render-buckets", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          params: body.params,
          cols,
          rows,
          cooperative: true,
          streamedViaWs: wsReady,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);

      // Wait deterministically until ALL completed WS buckets arrive & paint (fixes HTTP-vs-WS race!)
      const bc = $("bucketCanvas");
      const ctx = bc.getContext("2d");
      const httpJpegs = (data.buckets || []).filter((b) => b.jpegB64);
      if (httpJpegs.length > 0) {
        await Promise.all(
          httpJpegs.map(
            (b) =>
              new Promise((resolve) => {
                const im = new Image();
                im.onload = () => { ctx.drawImage(im, b.tileX, b.tileY, b.tileW, b.tileH); resolve(); };
                im.onerror = resolve;
                im.src = `data:image/jpeg;base64,${b.jpegB64}`;
              })
          )
        );
      } else {
        const targetCount = Math.min(expectedBuckets, Number(data.completed ?? expectedBuckets));
        expectedBuckets = targetCount;
        if (paintedBucketKeys.size < targetCount && allBucketsPaintedPromise) {
          await Promise.race([
            allBucketsPaintedPromise,
            new Promise((r) => setTimeout(r, 4000)),
          ]);
        }
      }

      activeBucketsMap.clear();
      redrawBucketOverlay();

      // Adaptive JPEG compression so even 4K (3840x2160) stays safely below Cloudflare's 1 MiB WS cap!
      let stitchedUrl = bc.toDataURL("image/jpeg", fullW >= 2560 ? 0.68 : 0.78);
      let stitchedB64 = stitchedUrl.split(",")[1] || "";
      if (stitchedB64.length > 680000) {
        stitchedUrl = bc.toDataURL("image/jpeg", 0.58);
        stitchedB64 = stitchedUrl.split(",")[1] || "";
      }
      if (stitchedB64.length > 680000) {
        // Fallback: send 1080p proxy for Stage 2 if 4K image is extraordinarily noisy/complex
        const tmp = document.createElement("canvas");
        tmp.width = 1920; tmp.height = 1080;
        tmp.getContext("2d").drawImage(bc, 0, 0, 1920, 1080);
        stitchedUrl = tmp.toDataURL("image/jpeg", 0.80);
        stitchedB64 = stitchedUrl.split(",")[1] || "";
      }

      const runNlm = $("nlmEnabled").checked;
      const runBloom = $("bloomEnabled").checked;

      let nlmMs = 0, bloomMs = 0, pcieMs = 0;
      let finalUrl = stitchedUrl;
      let nlmUrl = stitchedUrl;
      let bloomGlowUrl = "";
      let parallelLabel = "";

      if (runNlm || runBloom) {
        $("bpStatusText").textContent =
          runNlm && runBloom
            ? "⚡ Estágio 2 Paralelo: NLM (GPU CUDA) + Bloom (CPU OpenMP)..."
            : runNlm
              ? "⚡ Estágio 2: Aplicando NLM Denoiser..."
              : "✨ Estágio 2: Aplicando Bloom Cinematográfico (CPU OpenMP)...";
        $("bpFill").style.width = "100%";

        const finResp = await fetch("/api/finalize", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            imageB64: stitchedB64,
            nlmEnabled: runNlm,
            bloomEnabled: runBloom,
            params: body.params,
          }),
        });
        const fin = await finResp.json();

        if (fin.nlm && !fin.nlm.error && fin.nlm.denoisedJpegB64) {
          nlmUrl = `data:image/jpeg;base64,${fin.nlm.denoisedJpegB64}`;
          nlmMs = fin.nlm.metrics?.tDenoiseMs || 0;
          pcieMs = fin.nlm.metrics?.tTransferMs || 0;
          finalUrl = nlmUrl;
        }
        if (fin.bloom && !fin.bloom.error && fin.bloom.rawJpegB64) {
          bloomGlowUrl = `data:image/jpeg;base64,${fin.bloom.rawJpegB64}`;
          bloomMs = fin.bloom.metrics?.tDenoiseMs || 0;
          if (runNlm && nlmUrl !== stitchedUrl) {
            finalUrl = await compositeGpuNlmAndCpuBloom(nlmUrl, bloomGlowUrl, fullW, fullH);
          } else if (fin.bloom.denoisedJpegB64) {
            finalUrl = `data:image/jpeg;base64,${fin.bloom.denoisedJpegB64}`;
          }
        }
        if (fin.parallelExecuted) {
          parallelLabel = " • Estágio 2 Paralelo (GPU+CPU)";
        }
      }

      const totalWallMs = performance.now() - t0;
      timerEl.textContent = `${(totalWallMs / 1000).toFixed(2)} s`;
      timerEl.classList.add("winner");

      layerImages = { raw: stitchedUrl, nlm: nlmUrl, bloom: bloomGlowUrl || finalUrl, final: finalUrl };
      document.querySelectorAll(".layer-btn").forEach((b) => b.classList.toggle("active", b.dataset.layer === "final"));
      const afterLbl =
        runNlm && runBloom ? "DEPOIS (NLM GPU + Bloom CPU)" :
        runNlm ? "DEPOIS (NLM)" :
        runBloom ? "DEPOIS (Bloom CPU)" : "RENDER";
      showComparisonImages(stitchedUrl, finalUrl, afterLbl, Boolean(runNlm && runBloom && bloomGlowUrl));

      const contribStr = (data.nodeStats || [])
        .filter((s) => s.buckets > 0)
        .map((s) => `${s.hasCuda ? "⚡" : "🟢"} ${s.label}: ${s.buckets}/${data.totalBuckets}`)
        .join(" + ");
      const sumRt = (data.nodeStats || []).reduce((a, s) => a + s.raytraceMs, 0);
      const mrays = data.totalRays > 0 && data.wallMs > 0 ? ` • ${(data.totalRays / (data.wallMs * 1000)).toFixed(1)} MRays/s` : "";

      const specLabel = data.speculativeWins > 0 ? ` • ⚡ Backup Especulativo: ${data.speculativeWins}` : "";
      $("viewerTitle").textContent = `Team Render Buckets (${contribStr})${parallelLabel}${specLabel}`;
      $("viewerMeta").textContent = `${fullW}×${fullH} @ ${body.params.spp} SPP • ${contribStr}${mrays}`;
      renderBreakdown({
        rt: data.wallMs,
        nlm: nlmMs,
        bloom: bloomMs,
        pcie: pcieMs,
        net: Math.max(0, totalWallMs - data.wallMs - Math.max(nlmMs, bloomMs)),
        total: totalWallMs,
      });

      loadHistory();
    } catch (err) {
      hideBucketCanvases();
      showBanner(`Erro no Render por Buckets: ${err.message}`, true);
    } finally {
      clearInterval(iv);
      setBusy(false);
    }
  });

  // Single-Node Render
  $("btnRender").addEventListener("click", async () => {
    hideBanner();
    let body;
    try { body = buildPayload(); } catch (e) { showBanner(e.message, true); return; }
    body.nodeId = $("nodeSelect").value;

    setBusy(true);
    const t0 = performance.now();
    const timerEl = $("liveTimer");
    timerEl.classList.remove("hidden", "winner");
    const iv = setInterval(() => {
      timerEl.textContent = `${((performance.now() - t0) / 1000).toFixed(2)} s`;
    }, 50);

    try {
      const resp = await fetch("/api/render", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
      timerEl.textContent = `${(data.metrics.tTotalMs / 1000).toFixed(2)} s`;
      timerEl.classList.add("winner");
      displaySingleResult(data);
      loadHistory();
    } catch (err) {
      showBanner(`Erro: ${err.message}`, true);
    } finally {
      clearInterval(iv);
      setBusy(false);
    }
  });

  // Race Mode (CPU vs GPU)
  function startLaneTimer(lane, t0) {
    const el = $(lane === "left" ? "raceLeftTimer" : "raceRightTimer");
    el.classList.remove("winner");
    clearInterval(raceIntervals[lane]);
    raceIntervals[lane] = setInterval(() => {
      el.textContent = `${((performance.now() - t0) / 1000).toFixed(2)} s`;
    }, 50);
  }
  function stopLaneTimer(lane, finalMs, isWinner = false) {
    clearInterval(raceIntervals[lane]);
    const el = $(lane === "left" ? "raceLeftTimer" : "raceRightTimer");
    el.textContent = finalMs != null ? `${(finalMs / 1000).toFixed(2)} s` : "Erro";
    el.classList.toggle("winner", isWinner);
  }

  $("btnRace").addEventListener("click", async () => {
    hideBanner();
    let baseBody;
    try { baseBody = buildPayload(); } catch (e) { showBanner(e.message, true); return; }

    if (nodes.length === 0) {
      showBanner("Nenhum nó conectado para iniciar a corrida.", true);
      return;
    }

    const cpuNode = nodes.find((n) => !n.hasCuda) || nodes[0];
    const gpuNode = nodes.find((n) => n.hasCuda) || nodes[nodes.length - 1];

    const leftNodeId = $("raceLeftNode").value || cpuNode.nodeId;
    const leftMode = $("raceLeftMode").value || (cpuNode.capabilities?.includes("cpu_omp") ? "cpu_omp" : "cpu_seq");
    const rightNodeId = $("raceRightNode").value || gpuNode.nodeId;
    const rightMode = $("raceRightMode").value || (gpuNode.capabilities?.includes("cuda_shared") ? "cuda_shared" : "cpu_omp");

    const leftNodeObj = nodes.find((n) => n.nodeId === leftNodeId) || cpuNode;
    const rightNodeObj = nodes.find((n) => n.nodeId === rightNodeId) || gpuNode;

    $("racePanel").classList.remove("hidden");
    $("racePanel").scrollIntoView({ behavior: "smooth", block: "nearest" });
    $("raceSpeedupBadge").classList.add("hidden");
    $("raceCardLeft").classList.remove("winner-card");
    $("raceCardRight").classList.remove("winner-card");
    $("raceLeftTitle").textContent = `${leftNodeObj.label} (${leftMode})`;
    $("raceRightTitle").textContent = `${rightNodeObj.label} (${rightMode})`;
    $("raceLeftImg").classList.add("hidden");
    $("raceRightImg").classList.add("hidden");
    $("raceLeftPlaceholder").classList.remove("hidden");
    $("raceRightPlaceholder").classList.remove("hidden");
    $("raceLeftPlaceholder").textContent = "Processando na CPU...";
    $("raceRightPlaceholder").textContent = "Processando na GPU...";
    $("raceLeftStats").textContent = "";
    $("raceRightStats").textContent = "";

    setBusy(true);
    const t0 = performance.now();
    startLaneTimer("left", t0);
    startLaneTimer("right", t0);

    let firstWinnerLane = null;

    const runLane = async (lane, nodeId, mode) => {
      const cap = lane === "left" ? "Left" : "Right";
      try {
        const resp = await fetch("/api/render", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            jobType: baseBody.jobType,
            nodeId,
            imageB64: baseBody.imageB64,
            params: { ...baseBody.params, mode },
          }),
        });
        const item = await resp.json();
        if (!resp.ok) throw new Error(item.error || `HTTP ${resp.status}`);

        const isFirst = firstWinnerLane === null;
        if (isFirst) firstWinnerLane = lane;

        stopLaneTimer(lane, item.metrics.tTotalMs, isFirst);
        $(`race${cap}Title`).textContent = `${item.nodeLabel} (${item.mode}) ✓`;
        const b64 = item.denoisedJpegB64 || item.rawJpegB64;
        if (b64) {
          $(`race${cap}Img`).src = `data:image/jpeg;base64,${b64}`;
          $(`race${cap}Img`).classList.remove("hidden");
          $(`race${cap}Placeholder`).classList.add("hidden");
        }
        if (isFirst) {
          $(`raceCard${cap}`).classList.add("winner-card");
          displaySingleResult(item);
        }
        const m = item.metrics;
        $(`race${cap}Stats`).textContent =
          `RT: ${m.tRaytraceMs.toFixed(1)}ms | NLM: ${m.tDenoiseMs.toFixed(1)}ms | PCIe: ${m.tTransferMs.toFixed(1)}ms | Rede: ${m.tNetworkMs.toFixed(1)}ms`;
        return { ok: true, ...item };
      } catch (err) {
        stopLaneTimer(lane, null, false);
        $(`race${cap}Placeholder`).textContent = `Falhou: ${err.message}`;
        return { ok: false, error: err.message };
      }
    };

    try {
      // Fire BOTH HTTP render requests truly in parallel so the winner reveals immediately!
      const [left, right] = await Promise.all([
        runLane("left", leftNodeId, leftMode),
        runLane("right", rightNodeId, rightMode),
      ]);

      if (left.ok && right.ok) {
        const leftMs = left.metrics.tTotalMs;
        const rightMs = right.metrics.tTotalMs;
        const faster = Math.min(leftMs, rightMs);
        const slower = Math.max(leftMs, rightMs);
        const speedup = slower / Math.max(0.1, faster);
        const winnerLabel = rightMs < leftMs ? `${right.mode}` : `${left.mode}`;
        $("raceCardLeft").classList.toggle("winner-card", leftMs <= rightMs);
        $("raceCardRight").classList.toggle("winner-card", rightMs < leftMs);
        $("raceSpeedupBadge").textContent = `🏆 ${winnerLabel}: ${speedup.toFixed(1)}× mais rápido`;
        $("raceSpeedupBadge").classList.remove("hidden");
      }
      loadHistory();
    } finally {
      setBusy(false);
    }
  });

  // History + Chart
  async function loadHistory() {
    try {
      const resp = await fetch("/api/history");
      const data = await resp.json();
      historyRuns = data.runs || [];
      renderHistory();
    } catch {}
  }

  function renderHistory() {
    const tbody = $("historyBody");
    if (historyRuns.length === 0) {
      tbody.innerHTML = `<tr><td colspan="10" class="hint" style="text-align:center;">Nenhuma execução registrada ainda.</td></tr>`;
      $("speedupChart").innerHTML = "";
      return;
    }

    tbody.innerHTML = historyRuns.slice(0, 25).map((r) => {
      const timeStr = (r.created_at || "").slice(11, 19);
      return `<tr>
        <td>${timeStr}</td>
        <td>${r.job_type === "denoise_image" ? "Foto (NLM)" : r.scene}</td>
        <td>${r.width}×${r.height}${r.spp ? ` / ${r.spp}` : ""}</td>
        <td>${r.node_label}</td>
        <td><strong>${r.mode}</strong></td>
        <td>${Number(r.t_raytrace_ms).toFixed(1)} ms</td>
        <td>${Number(r.t_denoise_ms).toFixed(1)} ms</td>
        <td>${Number(r.t_transfer_ms).toFixed(1)} ms</td>
        <td>${Number(r.t_network_ms).toFixed(1)} ms</td>
        <td><strong>${Number(r.t_total_ms).toFixed(1)} ms</strong></td>
      </tr>`;
    }).join("");

    const byMode = new Map();
    for (const r of historyRuns.slice(0, 40)) {
      const arr = byMode.get(r.mode) || [];
      arr.push(Number(r.t_total_ms));
      byMode.set(r.mode, arr);
    }
    const entries = [...byMode.entries()].map(([mode, vals]) => ({
      mode,
      avg: vals.reduce((a, b) => a + b, 0) / vals.length,
    })).sort((a, b) => b.avg - a.avg);

    const maxAvg = Math.max(1, ...entries.map((e) => e.avg));
    $("speedupChart").innerHTML = entries.map((e) => {
      const pct = Math.max(3, (e.avg / maxAvg) * 100);
      const cls = e.mode.startsWith("cuda") || e.mode === "coop_buckets" ? "gpu" : "cpu";
      return `<div class="chart-row">
        <strong>${e.mode}</strong>
        <div class="chart-track"><div class="chart-fill ${cls}" style="width:${pct.toFixed(1)}%"></div></div>
        <span>${e.avg.toFixed(1)} ms</span>
      </div>`;
    }).join("");
  }

  $("btnExportCsv").addEventListener("click", () => {
    if (historyRuns.length === 0) return;
    const cols = Object.keys(historyRuns[0]);
    const csv = [cols.join(","), ...historyRuns.map((r) => cols.map((c) => JSON.stringify(r[c] ?? "")).join(","))].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `gpur_benchmarks_${Date.now()}.csv`;
    a.click();
  });

  $("btnClearHistory").addEventListener("click", async () => {
    await fetch("/api/history", { method: "DELETE" });
    loadHistory();
  });

  // WebSocket client + heartbeat + live bucket events
  let clientWs = null;
  let clientPingTimer = null;

  async function refreshNodesHttp() {
    try {
      const resp = await fetch("/api/nodes", { cache: "no-store" });
      if (!resp.ok) return;
      const data = await resp.json();
      offlineMode = Boolean(data.offlineMode);
      renderNodes(data.nodes || []);
    } catch {}
  }

  function connectClientWs() {
    if (offlineMode) return;
    if (clientWs && (clientWs.readyState === WebSocket.OPEN || clientWs.readyState === WebSocket.CONNECTING)) return;
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${location.host}/ws/client`);
    clientWs = ws;

    ws.onopen = () => {
      $("connBadge").textContent = "Cloudflare Edge";
      $("connBadge").className = "badge badge-online";
      clearInterval(clientPingTimer);
      clientPingTimer = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) { try { ws.send("ping"); } catch {} }
      }, 25000);
      refreshNodesHttp();
    };

    ws.onmessage = (ev) => {
      if (ev.data === "pong") return;
      let msg;
      try { msg = JSON.parse(ev.data); } catch { return; }

      if (msg.type === "nodes_update") {
        renderNodes(msg.nodes);
      } else if (msg.type === "failover_triggered") {
        showBanner(`⚡ Failover ao vivo: ${msg.reason}`, false);
      } else if (msg.type === "buckets_init") {
        activeBucketJobId = msg.bucketJobId;
      } else if (msg.type === "bucket_started") {
        activeBucketsMap.set(`${msg.tileX},${msg.tileY}`, msg);
        redrawBucketOverlay();
      } else if (msg.type === "bucket_done") {
        paintCompletedBucket(msg);
      } else if (msg.type === "job_completed" && msg.lane) {
        stopLaneTimer(msg.lane, msg.metrics?.tTotalMs ?? null, true);
        const cap = msg.lane === "left" ? "Left" : "Right";
        $(`race${cap}Title`).textContent = `${msg.nodeLabel} (${msg.mode}) ✓`;
        if (msg.previewJpegB64) {
          $(`race${cap}Img`).src = `data:image/jpeg;base64,${msg.previewJpegB64}`;
          $(`race${cap}Img`).classList.remove("hidden");
          $(`race${cap}Placeholder`).classList.add("hidden");
        }
        if (msg.metrics) {
          const m = msg.metrics;
          $(`race${cap}Stats`).textContent =
            `RT: ${m.tRaytraceMs.toFixed(1)}ms | NLM: ${m.tDenoiseMs.toFixed(1)}ms | PCIe: ${m.tTransferMs.toFixed(1)}ms | Rede: ${m.tNetworkMs.toFixed(1)}ms`;
        }
        // Highlight first finisher immediately while the slower lane is still running!
        const otherCap = msg.lane === "left" ? "Right" : "Left";
        if (!$(`raceCard${otherCap}`).classList.contains("winner-card")) {
          $(`raceCard${cap}`).classList.add("winner-card");
        }
      }
    };

    ws.onclose = () => {
      clearInterval(clientPingTimer);
      clientWs = null;
      if (offlineMode) return;
      $("connBadge").textContent = "Reconectando...";
      $("connBadge").className = "badge badge-muted";
      setTimeout(connectClientWs, 2000);
    };
  }

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") {
      refreshNodesHttp();
      if (!offlineMode) connectClientWs();
    }
  });

  async function init() {
    updateCamHud();
    await refreshNodesHttp();
    if (offlineMode) {
      $("connBadge").textContent = "Modo Offline Local";
      $("connBadge").className = "badge badge-offline";
    } else {
      connectClientWs();
    }
    setInterval(refreshNodesHttp, 8000);
    loadHistory();
  }

  init();
})();
