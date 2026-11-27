/**
 * Crisp Cinema 4D / Blender-style 3D Wireframe Viewport (HiDPI 2D Canvas 3D projection).
 * Exact camera math & 6 scenes matching engine/include/math_scene.h with strict camera bounds
 * so the camera never clips outside the Cornell Box or below the floor.
 */
(() => {
  class Pcg32 {
    constructor(initstate, initseq) {
      this.mask64 = (1n << 64n) - 1n;
      this.mult = 6364136223846793005n;
      this.state = 0n;
      this.inc = ((BigInt(initseq) << 1n) | 1n) & this.mask64;
      this.nextU32();
      this.state = (this.state + BigInt(initstate)) & this.mask64;
      this.nextU32();
    }
    nextU32() {
      const old = this.state;
      this.state = (old * this.mult + this.inc) & this.mask64;
      const xorshifted = Number((((old >> 18n) ^ old) >> 27n) & 0xffffffffn) >>> 0;
      const rot = Number((old >> 59n) & 31n);
      return ((xorshifted >>> rot) | (xorshifted << ((-rot) & 31))) >>> 0;
    }
    nextF() {
      return (this.nextU32() >>> 8) * (1.0 / 16777216.0);
    }
  }

  const SCENE_BOUNDS = {
    cornell:   { minYaw: -22,  maxYaw: 22,  minPitch: 0,   maxPitch: 16, minDist: 3.6, maxDist: 5.1,  def: [0, 5, 4.6],   label: "Cornell Box" },
    spheres:   { minYaw: -180, maxYaw: 180, minPitch: 3,   maxPitch: 70, minDist: 3.8, maxDist: 12.0, def: [10, 12, 6.2], label: "Esferas Clássicas" },
    studio:    { minYaw: -180, maxYaw: 180, minPitch: 3,   maxPitch: 70, minDist: 3.8, maxDist: 11.5, def: [0, 10, 5.8],  label: "Estúdio Neon" },
    planetary: { minYaw: -180, maxYaw: 180, minPitch: -25, maxPitch: 65, minDist: 4.5, maxDist: 12.5, def: [12, 16, 7.8], label: "Sistema Planetário" },
    prism:     { minYaw: -180, maxYaw: 180, minPitch: 5,   maxPitch: 70, minDist: 4.2, maxDist: 12.0, def: [18, 18, 6.8], label: "Galeria de Vidro" },
    pyramid:   { minYaw: -180, maxYaw: 180, minPitch: 5,   maxPitch: 70, minDist: 4.2, maxDist: 12.0, def: [26, 20, 6.4], label: "Pirâmide de Materiais" },
  };

  function buildSceneWire(sceneKey) {
    const spheres = [];
    const add = (c, r, mat, color = null) => spheres.push({ c, r, mat, color });

    if (sceneKey === "cornell") {
      add([0, 4.10, -0.15], 1.45, 3, "#fde047");
      add([-1.05, 0.75, -0.85], 0.75, 1);
      add([0.95, 0.70, -0.35], 0.70, 2);
      add([-0.10, 0.50, 0.65], 0.50, 0, "#38bdf8");
      add([1.25, 0.42, -1.55], 0.42, 1);
      add([-1.45, 0.36, 0.75], 0.36, 0, "#facc15");
      return { spheres, lookAt: [0, 1.30, -0.30], fovDeg: 44.0, hasFloorGrid: false, isCornell: true };
    }

    if (sceneKey === "studio") {
      add([0, 0.95, 0], 0.95, 2);
      add([-2.1, 0.85, -0.5], 0.85, 1);
      add([2.1, 0.85, -0.5], 0.85, 0);
      add([-2.3, 2.25, 1.2], 0.52, 3, "#22d3ee");
      add([2.3, 2.25, 1.2], 0.52, 3, "#f472b6");
      add([0.0, 2.85, -2.4], 0.65, 3, "#fbbf24");
      add([-1.1, 0.35, 1.45], 0.35, 1);
      add([1.1, 0.35, 1.45], 0.35, 2);
      add([0.0, 0.30, 1.95], 0.30, 0, "#fb7185");
      add([-1.2, 0.45, -1.85], 0.45, 0, "#2dd4bf");
      add([1.2, 0.45, -1.85], 0.45, 1);
      return { spheres, lookAt: [0, 0.85, 0], fovDeg: 40.0, hasFloorGrid: true, isCornell: false };
    }

    if (sceneKey === "planetary") {
      add([0, 1.35, 0], 1.05, 3, "#fb923c");
      add([-4.0, 3.4, -3.5], 0.65, 3, "#38bdf8");
      add([2.4, 1.15, 1.1], 0.62, 0, "#60a5fa");
      add([3.25, 1.55, 1.55], 0.20, 0, "#cbd5e1");
      add([-2.35, 1.45, 0.85], 0.52, 1);
      add([0.35, 0.95, 2.55], 0.44, 2);
      add([-1.30, 0.75, -2.45], 0.58, 0, "#f87171");
      add([1.90, 2.15, -2.10], 0.48, 1);
      for (let i = 0; i < 14; i++) {
        const ang = (i / 14) * Math.PI * 2;
        const rr = 3.55 + 0.35 * Math.sin(ang * 3);
        const yy = 1.25 + 0.28 * Math.cos(ang * 2);
        const mt = (i % 3 === 0) ? 2 : (i % 2 === 0 ? 1 : 0);
        add([Math.cos(ang) * rr, yy, Math.sin(ang) * rr], 0.14, mt);
      }
      return { spheres, lookAt: [0, 1.2, 0], fovDeg: 42.0, hasFloorGrid: false, isCornell: false, isSpace: true };
    }

    if (sceneKey === "prism") {
      add([-3.8, 3.6, 2.2], 0.85, 3, "#fbbf24");
      add([3.8, 3.6, -2.2], 0.85, 3, "#38bdf8");
      add([0.0, 4.4, 0.0], 0.70, 3, "#f8fafc");
      add([0, 1.15, 0], 1.15, 2);
      add([0, 1.15, 0], 0.42, 1);
      for (let i = 0; i < 8; i++) {
        const ang = (i / 8) * Math.PI * 2;
        add([Math.cos(ang) * 2.45, 0.72, Math.sin(ang) * 2.45], 0.72, i % 2 === 0 ? 1 : 2);
      }
      return { spheres, lookAt: [0, 1.05, 0], fovDeg: 40.0, hasFloorGrid: true, isCornell: false };
    }

    if (sceneKey === "pyramid") {
      add([4.5, 6.2, 3.5], 1.5, 3, "#fde68a");
      add([-5.0, 3.8, -3.0], 1.0, 3, "#7dd3fc");
      const R = 0.56, D = R * 2.02;
      for (let gz = -1; gz <= 1; gz++) {
        for (let gx = -1; gx <= 1; gx++) {
          const idx = (gz + 1) * 3 + (gx + 1);
          const mt = (idx % 3 === 0) ? 1 : (idx % 3 === 1 ? 0 : 2);
          add([gx * D, R, gz * D], R, mt);
        }
      }
      const y1 = R + R * Math.SQRT2, hD = D * 0.5;
      add([-hD, y1, -hD], R, 1);
      add([ hD, y1, -hD], R, 2);
      add([-hD, y1,  hD], R, 2);
      add([ hD, y1,  hD], R, 1);
      add([0, R + 2 * R * Math.SQRT2, 0], R, 1);
      return { spheres, lookAt: [0, 1.15, 0], fovDeg: 38.0, hasFloorGrid: true, isCornell: false };
    }

    // Default: spheres
    add([0, 1.0, 0], 1.0, 2);
    add([-2.3, 1.0, -0.3], 1.0, 0, "#f87171");
    add([2.3, 1.0, -0.3], 1.0, 1);
    add([5.5, 7.5, 3.0], 1.8, 3, "#fde68a");
    const rng = new Pcg32(42, 1337);
    for (let i = 0; i < 16; i++) {
      const angle = (i / 16) * Math.PI * 2 + 0.15;
      const radRing = i % 2 === 0 ? 2.55 : 3.75;
      const r = 0.28 + 0.14 * rng.nextF();
      const cx = Math.cos(angle) * radRing, cy = r, cz = Math.sin(angle) * radRing;
      if (Math.hypot(cx + 2.3, cy - 1.0, cz + 0.3) < 1.35) continue;
      if (Math.hypot(cx - 2.3, cy - 1.0, cz + 0.3) < 1.35) continue;
      const pick = rng.nextF();
      if (pick < 0.45) { rng.nextF(); rng.nextF(); rng.nextF(); add([cx, cy, cz], r, 0); }
      else if (pick < 0.78) { rng.nextF(); rng.nextF(); rng.nextF(); rng.nextF(); add([cx, cy, cz], r, 1); }
      else if (pick < 0.90) { add([cx, cy, cz], r, 2); }
      else { rng.nextF(); rng.nextF(); rng.nextF(); add([cx, cy, cz], r, 3, "#fde047"); }
    }
    return { spheres, lookAt: [0, 0.85, 0], fovDeg: 38.0, hasFloorGrid: true, isCornell: false };
  }

  class WireframeViewport {
    constructor(canvas, gizmoCanvas, callbacks) {
      this.canvas = canvas;
      this.gizmoCanvas = gizmoCanvas;
      this.cb = callbacks || {};
      this.sceneKey = "cornell";
      this.scene = buildSceneWire(this.sceneKey);
      this.showGrid = true;
      const def = SCENE_BOUNDS[this.sceneKey].def;
      this.yaw = def[0];
      this.pitch = def[1];
      this.dist = def[2];
      this.dragging = false;
      this.lastX = 0;
      this.lastY = 0;
      this.dirty = true;

      this._bindPointer();
      this._resize();
      window.addEventListener("resize", () => this._resize());
      this._loop();
    }

    static getBounds(sceneKey) {
      return SCENE_BOUNDS[sceneKey] || SCENE_BOUNDS.spheres;
    }

    setScene(sceneKey, resetToDefault = true) {
      this.sceneKey = sceneKey;
      this.scene = buildSceneWire(sceneKey);
      const b = WireframeViewport.getBounds(sceneKey);
      if (resetToDefault) {
        this.yaw = b.def[0];
        this.pitch = b.def[1];
        this.dist = b.def[2];
      } else {
        this._clampCamera();
      }
      this.dirty = true;
      return { yaw: this.yaw, pitch: this.pitch, dist: this.dist, bounds: b };
    }

    setShowGrid(flag) {
      this.showGrid = Boolean(flag);
      this.dirty = true;
    }

    setCamera(yaw, pitch, dist) {
      this.yaw = yaw;
      this.pitch = pitch;
      this.dist = dist;
      this._clampCamera();
      this.dirty = true;
    }

    _clampCamera() {
      const b = WireframeViewport.getBounds(this.sceneKey);
      this.yaw = Math.max(b.minYaw, Math.min(b.maxYaw, this.yaw));
      this.pitch = Math.max(b.minPitch, Math.min(b.maxPitch, this.pitch));
      this.dist = Math.max(b.minDist, Math.min(b.maxDist, this.dist));
    }

    _bindPointer() {
      const c = this.canvas;
      c.addEventListener("pointerdown", (e) => {
        this.dragging = true;
        this.lastX = e.clientX;
        this.lastY = e.clientY;
        c.setPointerCapture(e.pointerId);
      });
      c.addEventListener("pointermove", (e) => {
        if (!this.dragging) return;
        const dx = e.clientX - this.lastX;
        const dy = e.clientY - this.lastY;
        this.lastX = e.clientX;
        this.lastY = e.clientY;
        this.yaw -= dx * 0.35;
        this.pitch += dy * 0.25;
        this._clampCamera();
        this.dirty = true;
        if (this.cb.onCameraChange) this.cb.onCameraChange(this.yaw, this.pitch, this.dist);
      });
      const stop = () => { this.dragging = false; };
      c.addEventListener("pointerup", stop);
      c.addEventListener("pointercancel", stop);
      c.addEventListener("wheel", (e) => {
        e.preventDefault();
        this.dist += e.deltaY * 0.004;
        this._clampCamera();
        this.dirty = true;
        if (this.cb.onCameraChange) this.cb.onCameraChange(this.yaw, this.pitch, this.dist);
      }, { passive: false });
    }

    _resize() {
      const rect = this.canvas.parentElement?.getBoundingClientRect();
      if (!rect || rect.width <= 0) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = Math.max(320, Math.round(rect.width * dpr));
      const h = Math.max(180, Math.round(rect.height * dpr));
      if (this.canvas.width !== w || this.canvas.height !== h) {
        this.canvas.width = w;
        this.canvas.height = h;
        this.dirty = true;
      }
    }

    _computeBasis() {
      this._clampCamera();
      const deg = Math.PI / 180;
      const yaw = this.yaw * deg;
      const pitch = this.pitch * deg;
      const off = [
        this.dist * Math.cos(pitch) * Math.sin(yaw),
        this.dist * Math.sin(pitch),
        this.dist * Math.cos(pitch) * Math.cos(yaw),
      ];
      const la = this.scene.lookAt;
      const lf = [la[0] + off[0], Math.max(0.28, la[1] + off[1]), la[2] + off[2]];
      const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
      const norm = (a) => { const l = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0]/l, a[1]/l, a[2]/l]; };
      const cross = (a, b) => [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]];
      const w = norm(sub(lf, la));
      const u = norm(cross([0, 1, 0], w));
      const v = cross(w, u);
      const halfH = Math.tan((this.scene.fovDeg * deg) * 0.5);
      return { lf, u, v, w, halfH };
    }

    _project(pt, cam, W, H) {
      const dx = pt[0] - cam.lf[0];
      const dy = pt[1] - cam.lf[1];
      const dz = pt[2] - cam.lf[2];
      const cx = dx * cam.u[0] + dy * cam.u[1] + dz * cam.u[2];
      const cy = dx * cam.v[0] + dy * cam.v[1] + dz * cam.v[2];
      const cz = -(dx * cam.w[0] + dy * cam.w[1] + dz * cam.w[2]); // forward depth (>0 in front)
      if (cz <= 0.12) return null;
      const aspect = W / Math.max(1, H);
      const halfW = cam.halfH * aspect;
      const sx = (cx / (cz * halfW) * 0.5 + 0.5) * W;
      const sy = (0.5 - cy / (cz * cam.halfH) * 0.5) * H;
      return { x: sx, y: sy, z: cz };
    }

    _drawSeg(ctx, a, b, cam, W, H, color, lw = 1) {
      // Clip segment cleanly against near plane cz = 0.15
      const toCamZ = (p) => -((p[0]-cam.lf[0])*cam.w[0] + (p[1]-cam.lf[1])*cam.w[1] + (p[2]-cam.lf[2])*cam.w[2]);
      const za = toCamZ(a), zb = toCamZ(b);
      const near = 0.15;
      if (za < near && zb < near) return;
      let pa = a, pb = b;
      if (za < near) {
        const t = (near - za) / (zb - za);
        pa = [a[0]+(b[0]-a[0])*t, a[1]+(b[1]-a[1])*t, a[2]+(b[2]-a[2])*t];
      } else if (zb < near) {
        const t = (near - zb) / (za - zb);
        pb = [b[0]+(a[0]-b[0])*t, b[1]+(a[1]-b[1])*t, b[2]+(a[2]-b[2])*t];
      }
      const sa = this._project(pa, cam, W, H);
      const sb = this._project(pb, cam, W, H);
      if (!sa || !sb) return;
      ctx.beginPath();
      ctx.moveTo(sa.x, sa.y);
      ctx.lineTo(sb.x, sb.y);
      ctx.strokeStyle = color;
      ctx.lineWidth = lw;
      ctx.stroke();
    }

    _drawRing(ctx, center, radius, axisA, axisB, cam, W, H, color, lw = 1, segs = 28) {
      let prev = null;
      for (let i = 0; i <= segs; i++) {
        const ang = (i / segs) * Math.PI * 2;
        const c = Math.cos(ang) * radius, s = Math.sin(ang) * radius;
        const pt = [
          center[0] + axisA[0]*c + axisB[0]*s,
          center[1] + axisA[1]*c + axisB[1]*s,
          center[2] + axisA[2]*c + axisB[2]*s,
        ];
        if (prev) this._drawSeg(ctx, prev, pt, cam, W, H, color, lw);
        prev = pt;
      }
    }

    _drawGizmo(cam) {
      if (!this.gizmoCanvas) return;
      const ctx = this.gizmoCanvas.getContext("2d");
      const size = this.gizmoCanvas.width;
      const cx = size / 2, cy = size / 2, r = size * 0.34;
      ctx.clearRect(0, 0, size, size);

      ctx.beginPath();
      ctx.arc(cx, cy, size * 0.44, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(18, 22, 30, 0.72)";
      ctx.fill();
      ctx.strokeStyle = "rgba(255,255,255,0.12)";
      ctx.stroke();

      const axes = [
        { label: "X", dir: [1, 0, 0], col: "#ef4444" },
        { label: "Y", dir: [0, 1, 0], col: "#22c55e" },
        { label: "Z", dir: [0, 0, 1], col: "#3b82f6" },
      ].map((a) => ({
        ...a,
        sx: a.dir[0]*cam.u[0] + a.dir[1]*cam.u[1] + a.dir[2]*cam.u[2],
        sy: a.dir[0]*cam.v[0] + a.dir[1]*cam.v[1] + a.dir[2]*cam.v[2],
        sz: a.dir[0]*cam.w[0] + a.dir[1]*cam.w[1] + a.dir[2]*cam.w[2],
      })).sort((a, b) => a.sz - b.sz);

      for (const a of axes) {
        const ex = cx + a.sx * r, ey = cy - a.sy * r;
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        ctx.lineTo(ex, ey);
        ctx.strokeStyle = a.col;
        ctx.lineWidth = 2;
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(ex, ey, 8, 0, Math.PI * 2);
        ctx.fillStyle = a.col;
        ctx.fill();
        ctx.fillStyle = "#0b0f17";
        ctx.font = "bold 9px sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(a.label, ex, ey + 0.5);
      }
    }

    _render() {
      const ctx = this.canvas.getContext("2d");
      const W = this.canvas.width, H = this.canvas.height;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const cam = this._computeBasis();

      // Cinema 4D viewport dark slate gradient
      const bg = ctx.createLinearGradient(0, 0, 0, H);
      bg.addColorStop(0, "#171b24");
      bg.addColorStop(1, "#101319");
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, W, H);

      // Floor reference grid
      if (this.showGrid && (this.scene.hasFloorGrid || this.scene.isSpace)) {
        const ext = 7;
        const yGrid = this.scene.isSpace ? 0.0 : 0.0;
        for (let i = -ext; i <= ext; i++) {
          const isAxisZ = (i === 0);
          const col = isAxisZ ? "rgba(59,130,246,0.55)" : "rgba(148,163,184,0.13)";
          this._drawSeg(ctx, [i, yGrid, -ext], [i, yGrid, ext], cam, W, H, col, isAxisZ ? 1.5*dpr : 1*dpr);
          const isAxisX = (i === 0);
          const colX = isAxisX ? "rgba(239,68,68,0.55)" : "rgba(148,163,184,0.13)";
          this._drawSeg(ctx, [-ext, yGrid, i], [ext, yGrid, i], cam, W, H, colX, isAxisX ? 1.5*dpr : 1*dpr);
        }
      }

      // Clean wireframe room for Cornell Box (no clipping spheres!)
      if (this.scene.isCornell) {
        const x0 = -2.6, x1 = 2.6, y0 = 0.0, y1 = 3.0, z0 = -2.6, z1 = 2.4;
        // Floor & ceiling grid
        for (let i = -2; i <= 2; i++) {
          this._drawSeg(ctx, [i, y0, z0], [i, y0, z1], cam, W, H, "rgba(148,163,184,0.16)", dpr);
          this._drawSeg(ctx, [x0, y0, i], [x1, y0, i], cam, W, H, "rgba(148,163,184,0.16)", dpr);
        }
        // Left Red Wall wireframe
        const red = "rgba(239, 68, 68, 0.65)";
        this._drawSeg(ctx, [x0, y0, z0], [x0, y0, z1], cam, W, H, red, 1.5*dpr);
        this._drawSeg(ctx, [x0, y1, z0], [x0, y1, z1], cam, W, H, red, 1.5*dpr);
        this._drawSeg(ctx, [x0, y0, z0], [x0, y1, z0], cam, W, H, red, 1.5*dpr);
        this._drawSeg(ctx, [x0, y0, z1], [x0, y1, z1], cam, W, H, red, 1.2*dpr);
        // Right Green Wall wireframe
        const grn = "rgba(34, 197, 94, 0.65)";
        this._drawSeg(ctx, [x1, y0, z0], [x1, y0, z1], cam, W, H, grn, 1.5*dpr);
        this._drawSeg(ctx, [x1, y1, z0], [x1, y1, z1], cam, W, H, grn, 1.5*dpr);
        this._drawSeg(ctx, [x1, y0, z0], [x1, y1, z0], cam, W, H, grn, 1.5*dpr);
        this._drawSeg(ctx, [x1, y0, z1], [x1, y1, z1], cam, W, H, grn, 1.2*dpr);
        // Back wall & ceiling edges
        const wht = "rgba(203, 213, 225, 0.35)";
        this._drawSeg(ctx, [x0, y0, z0], [x1, y0, z0], cam, W, H, wht, 1.4*dpr);
        this._drawSeg(ctx, [x0, y1, z0], [x1, y1, z0], cam, W, H, wht, 1.4*dpr);
        this._drawSeg(ctx, [x0, y1, z1], [x1, y1, z1], cam, W, H, wht, 1.0*dpr);
      }

      // Orbital guide ring for Planetary scene
      if (this.scene.isSpace) {
        this._drawRing(ctx, [0, 1.25, 0], 3.55, [1, 0, 0], [0, 0, 1], cam, W, H, "rgba(148,163,184,0.22)", dpr, 48);
        this._drawRing(ctx, [0, 1.25, 0], 2.50, [1, 0, 0], [0, 0, 1], cam, W, H, "rgba(148,163,184,0.14)", dpr, 40);
      }

      // Draw spheres back-to-front as crisp CAD wireframes
      const sorted = this.scene.spheres
        .map((sp) => ({
          sp,
          depth: Math.hypot(sp.c[0]-cam.lf[0], sp.c[1]-cam.lf[1], sp.c[2]-cam.lf[2]),
        }))
        .sort((a, b) => b.depth - a.depth);

      for (const { sp } of sorted) {
        const col =
          sp.color ||
          (sp.mat === 3 ? "#fde047" :
           sp.mat === 2 ? "#38bdf8" :
           sp.mat === 1 ? "#f59e0b" : "#94a3b8");
        const soft =
          sp.mat === 3 ? "rgba(253, 224, 71, 0.45)" :
          sp.mat === 2 ? "rgba(56, 189, 248, 0.42)" :
          sp.mat === 1 ? "rgba(245, 158, 11, 0.42)" : "rgba(148, 163, 184, 0.35)";

        // 3 orthogonal latitude/longitude rings
        this._drawRing(ctx, sp.c, sp.r, [1, 0, 0], [0, 0, 1], cam, W, H, soft, 1.0 * dpr, 28);
        this._drawRing(ctx, sp.c, sp.r, [1, 0, 0], [0, 1, 0], cam, W, H, soft, 1.0 * dpr, 28);
        this._drawRing(ctx, sp.c, sp.r, [0, 0, 1], [0, 1, 0], cam, W, H, soft, 1.0 * dpr, 28);
        // Camera-facing silhouette ring (makes spheres read crisply like Cinema 4D!)
        this._drawRing(ctx, sp.c, sp.r, cam.u, cam.v, cam, W, H, col, 1.6 * dpr, 36);

        // Light source crosshair icon for emissive spheres
        if (sp.mat === 3) {
          const proj = this._project(sp.c, cam, W, H);
          if (proj) {
            ctx.beginPath();
            ctx.arc(proj.x, proj.y, 4 * dpr, 0, Math.PI * 2);
            ctx.fillStyle = col;
            ctx.fill();
          }
        }
      }

      // Subtle safe-frame camera crop guide (like Cinema 4D viewport safe frame)
      ctx.strokeStyle = "rgba(234, 118, 0, 0.25)";
      ctx.lineWidth = dpr;
      ctx.strokeRect(8 * dpr, 8 * dpr, W - 16 * dpr, H - 16 * dpr);

      this._drawGizmo(cam);
    }

    _loop() {
      if (this.dirty) {
        this._resize();
        this._render();
        this.dirty = false;
      }
      requestAnimationFrame(() => this._loop());
    }
  }

  window.WireframeViewport = WireframeViewport;
})();
