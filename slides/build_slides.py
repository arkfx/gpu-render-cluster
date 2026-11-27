"""Generate 10 minimalist 16:9 HTML/SVG slides, pre-render to 1920x1080 PNG via Chrome headless,
and compile into a clean, lag-free rasterized PDF."""

from __future__ import annotations

import base64
import subprocess
import sys
from pathlib import Path

from PIL import Image
from reportlab.pdfgen import canvas as rl_canvas

ROOT = Path(__file__).resolve().parent.parent
SLIDES_DIR = Path(__file__).resolve().parent
ASSETS_DIR = SLIDES_DIR / "assets"
OUT_PNG_DIR = SLIDES_DIR / "rendered"
OUT_PDF = SLIDES_DIR / "Apresentacao_Sistemas_Distribuidos.pdf"

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def find_browser() -> str:
    for p in CHROME_CANDIDATES:
        if Path(p).is_file():
            return p
    raise RuntimeError("No Chromium/Edge browser found for headless rendering")


def img_data_uri(name: str) -> str:
    p = ASSETS_DIR / name
    if not p.is_file():
        return ""
    ext = p.suffix.lower().lstrip(".")
    mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


# Crisp minimalist Lucide-style inline SVG icons
ICONS = {
    "cpu": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 1v3M15 1v3M9 20v3M15 20v3M20 9h3M20 14h3M1 9h3M1 14h3"/></svg>',
    "zap": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>',
    "shield": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/></svg>',
    "globe": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>',
    "plug": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22v-5"/><path d="M9 8V2"/><path d="M15 8V2"/><path d="M18 8v5a4 4 0 0 1-4 4h-4a4 4 0 0 1-4-4V8Z"/></svg>',
    "layers": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/></svg>',
    "grid": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/></svg>',
    "sparkles": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m12 3-1.9 5.8a2 2 0 0 1-1.3 1.3L3 12l5.8 1.9a2 2 0 0 1 1.3 1.3L12 21l1.9-5.8a2 2 0 0 1 1.3-1.3L21 12l-5.8-1.9a2 2 0 0 1-1.3-1.3Z"/></svg>',
    "wifiOff": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><line x1="2" y1="2" x2="22" y2="22"/><path d="M8.5 16.5a5 5 0 0 1 7 0"/><path d="M2 8.82a15 15 0 0 1 4.17-2.65"/><path d="M10.66 5c4.01-.36 8.14.9 11.34 3.76"/><path d="M16.85 11.25a10 10 0 0 1 2.22 1.68"/><path d="M5 13a10 10 0 0 1 5.24-2.76"/><line x1="12" y1="20" x2="12.01" y2="20"/></svg>',
    "play": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><polygon points="6 3 20 12 6 21 6 3"/></svg>',
    "github": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M15 22v-4a4.8 4.8 0 0 0-1-3.5c3 0 6-2 6-5.5.08-1.25-.27-2.48-1-3.5.28-1.15.28-2.35 0-3.5 0 0-1 0-3 1.5-2.64-.5-5.36-.5-8 0C6 2 5 2 5 2c-.3 1.15-.3 2.35 0 3.5A5.403 5.403 0 0 0 4 9c0 3.5 3 5.5 6 5.5-.39.49-.68 1.05-.85 1.65-.17.6-.22 1.23-.15 1.85v4"/><path d="M9 18c-4.51 2-5-2-7-2"/></svg>',
    "alert": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>',
}

BASE_CSS = """
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    width: 1920px; height: 1080px; overflow: hidden;
    background: #0d1117; color: #f1f5f9;
    font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Inter, Roboto, sans-serif;
    -webkit-font-smoothing: antialiased;
  }
  .slide {
    position: relative; width: 1920px; height: 1080px;
    padding: 78px 104px 86px;
    background:
      radial-gradient(900px 520px at 88% 10%, rgba(56,189,248,0.08), transparent 65%),
      radial-gradient(760px 480px at 10% 92%, rgba(245,158,11,0.07), transparent 65%),
      #0d1117;
    display: flex; flex-direction: column;
  }
  .kicker {
    font-size: 16px; font-weight: 700; letter-spacing: 0.16em; text-transform: uppercase;
    color: #38bdf8; margin-bottom: 14px;
  }
  .kicker.amber { color: #f59e0b; }
  h1 {
    font-size: 52px; font-weight: 800; letter-spacing: -0.025em; line-height: 1.12;
    color: #f8fafc; margin-bottom: 14px;
  }
  .lead {
    font-size: 23px; color: #94a3b8; line-height: 1.5; max-width: 1220px;
  }
  .content { flex: 1; display: flex; flex-direction: column; justify-content: center; margin-top: 34px; }
  .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 36px; align-items: stretch; }
  .grid-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 28px; align-items: stretch; }
  .grid-2x2 { display: grid; grid-template-columns: 1fr 1fr; gap: 26px; }
  .card {
    background: rgba(22, 27, 36, 0.88);
    border: 1px solid rgba(148, 163, 184, 0.14);
    border-radius: 18px;
    padding: 32px 34px;
    display: flex; flex-direction: column; gap: 14px;
  }
  .card.accent-cyan { border-color: rgba(56,189,248,0.35); }
  .card.accent-amber { border-color: rgba(245,158,11,0.35); }
  .card.accent-green { border-color: rgba(16,185,129,0.35); }
  .card.accent-violet { border-color: rgba(168,85,247,0.35); }
  .icon-box {
    width: 52px; height: 52px; border-radius: 13px;
    display: grid; place-items: center;
    background: rgba(56,189,248,0.12); color: #38bdf8;
    border: 1px solid rgba(56,189,248,0.25);
  }
  .icon-box svg { width: 26px; height: 26px; }
  .icon-box.amber { background: rgba(245,158,11,0.12); color: #f59e0b; border-color: rgba(245,158,11,0.28); }
  .icon-box.green { background: rgba(16,185,129,0.12); color: #10b981; border-color: rgba(16,185,129,0.28); }
  .icon-box.violet { background: rgba(168,85,247,0.12); color: #c084fc; border-color: rgba(168,85,247,0.28); }
  .icon-box.pink { background: rgba(236,72,153,0.12); color: #f472b6; border-color: rgba(236,72,153,0.28); }
  .card h3 { font-size: 26px; font-weight: 700; color: #f8fafc; letter-spacing: -0.01em; }
  .card p { font-size: 20px; color: #94a3b8; line-height: 1.5; }
  .card p strong, li strong { color: #e2e8f0; }
  .pill-row { display: flex; flex-wrap: wrap; gap: 12px; }
  .pill {
    padding: 8px 18px; border-radius: 999px;
    background: rgba(255,255,255,0.04); border: 1px solid rgba(148,163,184,0.22);
    font-size: 17px; font-weight: 600; color: #cbd5e1;
  }
  .pill.cyan { background: rgba(56,189,248,0.12); border-color: rgba(56,189,248,0.35); color: #7dd3fc; }
  .pill.amber { background: rgba(245,158,11,0.12); border-color: rgba(245,158,11,0.35); color: #fcd34d; }
  .pill.green { background: rgba(16,185,129,0.12); border-color: rgba(16,185,129,0.35); color: #6ee7b7; }
  .pill.violet { background: rgba(168,85,247,0.12); border-color: rgba(168,85,247,0.35); color: #d8b4fe; }
  .mono { font-family: 'Cascadia Mono', Consolas, ui-monospace, monospace; }
  .frame {
    border-radius: 16px; overflow: hidden;
    border: 1px solid rgba(148,163,184,0.2);
    background: #070a10; position: relative;
  }
  .frame img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .caption-tag {
    position: absolute; bottom: 14px; left: 14px;
    padding: 6px 14px; border-radius: 8px;
    background: rgba(13, 17, 23, 0.84); border: 1px solid rgba(255,255,255,0.12);
    font-size: 16px; font-weight: 700; color: #f8fafc;
  }
  .footer {
    position: absolute; left: 104px; right: 104px; bottom: 34px;
    display: flex; justify-content: space-between; align-items: center;
    font-size: 15px; color: #64748b; letter-spacing: 0.03em;
  }
  .progress-bar {
    position: absolute; left: 0; bottom: 0; height: 4px;
    background: linear-gradient(90deg, #f59e0b, #38bdf8);
  }
"""


def wrap_slide(body_html: str, idx: int, total: int = 10, show_footer: bool = True) -> str:
    pct = (idx / total) * 100.0
    footer = (
        f"""
        <div class="footer">
          <span>GPUR Studio • Atividade Prática — Sistemas Distribuídos</span>
          <span class="mono">{idx:02d} / {total:02d}</span>
        </div>
        <div class="progress-bar" style="width:{pct:.1f}%"></div>
        """
        if show_footer
        else f'<div class="progress-bar" style="width:{pct:.1f}%"></div>'
    )
    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head><meta charset="UTF-8" /><style>{BASE_CSS}</style></head>
<body><div class="slide">{body_html}{footer}</div></body>
</html>"""


def build_slides_html() -> list[str]:
    img_studio = img_data_uri("studio_final.jpg")
    img_prism = img_data_uri("prism_final.jpg")
    img_planetary = img_data_uri("planetary_final.jpg")
    img_cornell_raw = img_data_uri("cornell_raw.jpg")
    img_cornell_dn = img_data_uri("cornell_denoised.jpg")
    img_spheres = img_data_uri("spheres_denoised.jpg")
    img_ui = img_data_uri("ui_studio.png")

    slides: list[str] = []

    # ===== SLIDE 1: CAPA =====
    slides.append(wrap_slide(f"""
      <div style="flex:1; display:grid; grid-template-columns: 1.08fr 0.92fr; gap:56px; align-items:center;">
        <div style="display:flex; flex-direction:column; gap:24px;">
          <div style="display:inline-flex; align-items:center; gap:12px;">
            <div style="width:14px;height:14px;border-radius:4px;background:linear-gradient(135deg,#f59e0b,#38bdf8);"></div>
            <span class="kicker" style="margin:0;">Atividade Prática • Sistemas Distribuídos</span>
          </div>
          <h1 style="font-size:74px; line-height:1.05; margin:0;">
            GPUR Studio
          </h1>
          <p style="font-size:30px; color:#cbd5e1; line-height:1.38; font-weight:500;">
            Renderização 3D Distribuída com <span style="color:#38bdf8;">Path Tracing</span>,
            <span style="color:#c084fc;">NLM Denoising</span> e Pós-Processamento Paralelo
          </p>
          <p class="lead" style="font-size:21px;">
            Orquestrando GPU remota (CUDA T4) e CPU local (OpenMP) em tempo real através da Edge da Cloudflare.
          </p>
          <div class="pill-row" style="margin-top:8px;">
            <span class="pill cyan">NVIDIA CUDA</span>
            <span class="pill green">OpenMP</span>
            <span class="pill amber">Sockets TCP</span>
            <span class="pill violet">Cloudflare Workers + DO</span>
          </div>
          <div style="margin-top:26px; padding-top:22px; border-top:1px solid rgba(148,163,184,0.16); display:flex; gap:36px; color:#94a3b8; font-size:19px;">
            <span><strong style="color:#f8fafc;">Aluno:</strong> Felipe Leal</span>
            <span><strong style="color:#f8fafc;">Disciplina:</strong> Sistemas Distribuídos</span>
          </div>
        </div>

        <div style="display:flex; flex-direction:column; gap:18px;">
          <div class="frame" style="height:440px;">
            <img src="{img_studio}" alt="Estúdio Neon" />
            <span class="caption-tag">Estúdio Neon • Path Tracing + NLM + Bloom</span>
          </div>
          <div style="display:grid; grid-template-columns:1fr 1fr; gap:18px;">
            <div class="frame" style="height:225px;">
              <img src="{img_prism}" alt="Galeria de Vidro" />
              <span class="caption-tag" style="font-size:14px;">Galeria de Vidro</span>
            </div>
            <div class="frame" style="height:225px;">
              <img src="{img_planetary}" alt="Sistema Planetário" />
              <span class="caption-tag" style="font-size:14px;">Eclipse Planetário</span>
            </div>
          </div>
        </div>
      </div>
    """, 1, show_footer=False))

    # ===== SLIDE 2: O PROBLEMA & MOTIVAÇÃO =====
    slides.append(wrap_slide(f"""
      <div class="kicker amber">01 • Contexto e Motivação</div>
      <h1>Por que um único computador não basta?</h1>
      <p class="lead">Renderização fotorrealista por Monte Carlo expõe três gargalos clássicos de Sistemas Distribuídos.</p>
      <div class="content">
        <div class="grid-3">
          <div class="card accent-cyan">
            <div class="icon-box">{ICONS['zap']}</div>
            <h3>Explosão Computacional</h3>
            <p>Path Tracing 3D calcula <strong>bilhões de raios</strong> por frame (reflexos, refração, sombras suaves).</p>
            <p style="margin-top:auto; padding-top:14px; border-top:1px solid rgba(148,163,184,0.12); font-size:18px;">
              Cortar o ruído pela metade exige <strong style="color:#38bdf8;">4× mais samples</strong> — inviável em CPU comum ou laptop sem GPU.
            </p>
          </div>
          <div class="card accent-amber">
            <div class="icon-box amber">{ICONS['alert']}</div>
            <h3>Ponto Único de Falha &amp; Rede</h3>
            <p>Um servidor centralizado trava sob carga e <strong>interrompe o serviço</strong> se cair durante uma tarefa longa.</p>
            <p style="margin-top:auto; padding-top:14px; border-top:1px solid rgba(148,163,184,0.12); font-size:18px;">
              Em redes universitárias e no Google Colab, <strong style="color:#f59e0b;">NAT e Firewalls</strong> bloqueiam conexões de entrada.
            </p>
          </div>
          <div class="card accent-violet">
            <div class="icon-box violet">{ICONS['globe']}</div>
            <h3>Custo de Transferência</h3>
            <p>Enviar vídeos ou bitmaps 4K brutos (~25 MB/frame) faz o <strong>gargalo virar a rede</strong>, anulando o ganho da GPU.</p>
            <p style="margin-top:auto; padding-top:14px; border-top:1px solid rgba(148,163,184,0.12); font-size:18px;">
              Solução: tarefas de <strong style="color:#c084fc;">alta intensidade aritmética</strong> (~200 bytes de entrada → bilhões de FLOPs).
            </p>
          </div>
        </div>
      </div>
    """, 2))

    # ===== SLIDE 3: ARQUITETURA DISTRIBUÍDA =====
    slides.append(wrap_slide(f"""
      <div class="kicker">02 • Visão Arquitetural</div>
      <h1>Arquitetura Distribuída Edge + Cluster Heterogêneo</h1>
      <p class="lead">Clientes e nós de processamento usam apenas conexões de saída (porta 443), coordenados por um Broker na Edge.</p>
      <div class="content" style="gap:24px;">
        <div class="card" style="padding:28px 32px; background:#121722;">
          <svg viewBox="0 0 1640 430" width="100%" height="410">
            <defs>
              <marker id="arrC" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto"><path d="M0,0 L0,6 L9,3 z" fill="#38bdf8"/></marker>
              <marker id="arrA" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto"><path d="M0,0 L0,6 L9,3 z" fill="#f59e0b"/></marker>
              <marker id="arrG" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto"><path d="M0,0 L0,6 L9,3 z" fill="#10b981"/></marker>
            </defs>

            <!-- Client Browser -->
            <rect x="20" y="125" width="320" height="175" rx="16" fill="#182030" stroke="#38bdf8" stroke-width="2"/>
            <text x="180" y="168" fill="#7dd3fc" font-size="16" font-weight="700" text-anchor="middle" letter-spacing="2">CLIENTE WEB</text>
            <text x="180" y="205" fill="#f8fafc" font-size="24" font-weight="700" text-anchor="middle">GPUR Studio UI</text>
            <text x="180" y="238" fill="#94a3b8" font-size="17" text-anchor="middle">Wireframe 3D • Buckets C4D</text>
            <text x="180" y="266" fill="#94a3b8" font-size="17" text-anchor="middle">Slider Antes/Depois • Corrida</text>

            <!-- Arrow Client <-> Edge -->
            <line x1="348" y1="212" x2="505" y2="212" stroke="#38bdf8" stroke-width="3" marker-end="url(#arrC)"/>
            <text x="426" y="196" fill="#7dd3fc" font-size="15" font-weight="600" text-anchor="middle">HTTPS / WSS 443</text>
            <text x="426" y="236" fill="#64748b" font-size="14" text-anchor="middle">JSON (~200 B) / JPEGs</text>

            <!-- Cloudflare Edge Broker -->
            <rect x="515" y="75" width="430" height="275" rx="18" fill="#1d1b2e" stroke="#f59e0b" stroke-width="2.5"/>
            <text x="730" y="118" fill="#fcd34d" font-size="16" font-weight="700" text-anchor="middle" letter-spacing="2">CLOUDFLARE EDGE</text>
            <text x="730" y="156" fill="#f8fafc" font-size="26" font-weight="800" text-anchor="middle">Worker + Durable Object</text>
            <rect x="550" y="180" width="360" height="52" rx="10" fill="#141824" stroke="rgba(245,158,11,0.35)"/>
            <text x="730" y="212" fill="#e2e8f0" font-size="17" text-anchor="middle">Work-Stealing Queue + Auto-Failover</text>
            <rect x="550" y="246" width="172" height="48" rx="10" fill="#141824" stroke="rgba(168,85,247,0.4)"/>
            <text x="636" y="276" fill="#d8b4fe" font-size="16" text-anchor="middle">SQLite History</text>
            <rect x="738" y="246" width="172" height="48" rx="10" fill="#141824" stroke="rgba(56,189,248,0.4)"/>
            <text x="824" y="276" fill="#7dd3fc" font-size="16" text-anchor="middle">WS Hibernation</text>
            <text x="730" y="328" fill="#94a3b8" font-size="15" text-anchor="middle">Auth Timing-Safe (SHA-256) • Static Assets</text>

            <!-- Arrow Edge <-> Colab GPU -->
            <path d="M950 165 L1120 102" stroke="#38bdf8" stroke-width="3" fill="none" marker-end="url(#arrC)"/>
            <text x="1032" y="106" fill="#7dd3fc" font-size="15" font-weight="600" text-anchor="middle">WSS 443 (Saída)</text>

            <!-- Node 1: Colab GPU -->
            <rect x="1130" y="18" width="490" height="176" rx="16" fill="#132230" stroke="#38bdf8" stroke-width="2"/>
            <text x="1158" y="54" fill="#38bdf8" font-size="15" font-weight="700" letter-spacing="1.5">NÓ REMOTO • GOOGLE COLAB</text>
            <text x="1158" y="88" fill="#f8fafc" font-size="23" font-weight="700">NVIDIA Tesla T4 (CUDA SM 7.5)</text>
            <rect x="1158" y="108" width="180" height="62" rx="9" fill="#0d1520" stroke="rgba(56,189,248,0.35)"/>
            <text x="1248" y="135" fill="#cbd5e1" font-size="15" font-weight="600" text-anchor="middle">node_agent.py</text>
            <text x="1248" y="156" fill="#64748b" font-size="13" text-anchor="middle">WSS ↔ TCP</text>
            <line x1="1342" y1="139" x2="1394" y2="139" stroke="#f59e0b" stroke-width="2.5" marker-end="url(#arrA)"/>
            <rect x="1402" y="108" width="194" height="62" rx="9" fill="#0d1520" stroke="#38bdf8"/>
            <text x="1499" y="135" fill="#7dd3fc" font-size="15" font-weight="700" text-anchor="middle">engine_cuda</text>
            <text x="1499" y="156" fill="#94a3b8" font-size="13" text-anchor="middle">Socket TCP :9000</text>

            <!-- Arrow Edge <-> Laptop CPU -->
            <path d="M950 265 L1120 326" stroke="#10b981" stroke-width="3" fill="none" marker-end="url(#arrG)"/>
            <text x="1032" y="330" fill="#6ee7b7" font-size="15" font-weight="600" text-anchor="middle">WSS 443 (Saída)</text>

            <!-- Node 2: Laptop CPU -->
            <rect x="1130" y="232" width="490" height="176" rx="16" fill="#132622" stroke="#10b981" stroke-width="2"/>
            <text x="1158" y="268" fill="#10b981" font-size="15" font-weight="700" letter-spacing="1.5">NÓ LOCAL • LAPTOP / PC</text>
            <text x="1158" y="302" fill="#f8fafc" font-size="23" font-weight="700">CPU Multi-Core (OpenMP + Bloom)</text>
            <rect x="1158" y="322" width="180" height="62" rx="9" fill="#0d1520" stroke="rgba(16,185,129,0.35)"/>
            <text x="1248" y="349" fill="#cbd5e1" font-size="15" font-weight="600" text-anchor="middle">node_agent.py</text>
            <text x="1248" y="370" fill="#64748b" font-size="13" text-anchor="middle">WSS + Plano B</text>
            <line x1="1342" y1="353" x2="1394" y2="353" stroke="#f59e0b" stroke-width="2.5" marker-end="url(#arrA)"/>
            <rect x="1402" y="322" width="194" height="62" rx="9" fill="#0d1520" stroke="#10b981"/>
            <text x="1499" y="349" fill="#6ee7b7" font-size="15" font-weight="700" text-anchor="middle">engine_cpu.exe</text>
            <text x="1499" y="370" fill="#94a3b8" font-size="13" text-anchor="middle">Socket TCP :9000</text>
          </svg>
        </div>

        <div class="grid-3">
          <div class="card" style="padding:20px 26px;">
            <p style="font-size:19px;"><strong style="color:#38bdf8;">Firewall-Safe:</strong> Zero portas abertas no Colab ou na faculdade (tráfego outbound 443).</p>
          </div>
          <div class="card" style="padding:20px 26px;">
            <p style="font-size:19px;"><strong style="color:#f59e0b;">Código Único C++17:</strong> Compila com <span class="mono">nvcc</span> (CUDA) no Linux e <span class="mono">g++</span> (OpenMP) no Windows.</p>
          </div>
          <div class="card" style="padding:20px 26px;">
            <p style="font-size:19px;"><strong style="color:#10b981;">Heterogêneo Real:</strong> GPU e CPU cooperam na mesma imagem com failover automático.</p>
          </div>
        </div>
      </div>
    """, 3))

    # ===== SLIDE 4: TECNOLOGIAS APLICADAS =====
    slides.append(wrap_slide(f"""
      <div class="kicker">03 • Stack e Requisitos da Disciplina</div>
      <h1>Tecnologias Aplicadas</h1>
      <p class="lead">Atende <strong>4 tecnologias da lista obrigatória</strong> (CUDA, OpenMP, Sockets e Threads) integradas à Edge.</p>
      <div class="content">
        <div class="grid-2x2">
          <div class="card accent-cyan">
            <div style="display:flex; align-items:center; gap:18px;">
              <div class="icon-box">{ICONS['zap']}</div>
              <div>
                <h3>CUDA Graphics (Paralelismo de Dados)</h3>
                <span class="mono" style="font-size:15px; color:#7dd3fc;">engine/src/pipeline_cuda.cu</span>
              </div>
            </div>
            <p>Kernels 2D (<span class="mono">16×16</span> threads/bloco) para Path Tracing iterativo + NLM em <strong>Memória Global</strong> e <strong>Shared Memory (Tiling)</strong>, medidos com <span class="mono">cudaEventRecord</span>.</p>
          </div>

          <div class="card accent-green">
            <div style="display:flex; align-items:center; gap:18px;">
              <div class="icon-box green">{ICONS['cpu']}</div>
              <div>
                <h3>OpenMP (Memória Compartilhada)</h3>
                <span class="mono" style="font-size:15px; color:#6ee7b7;">engine/src/pipeline_cpu.cpp</span>
              </div>
            </div>
            <p>Paralelismo multi-core (<span class="mono">#pragma omp parallel for schedule(dynamic)</span>) para baseline CPU, buckets cooperativos no laptop e filtro <strong>Bloom Cinematográfico</strong>.</p>
          </div>

          <div class="card accent-amber">
            <div style="display:flex; align-items:center; gap:18px;">
              <div class="icon-box amber">{ICONS['plug']}</div>
              <div>
                <h3>Sockets TCP Nativos + Threads</h3>
                <span class="mono" style="font-size:15px; color:#fcd34d;">engine/src/tcp_server.cpp • protocol.h</span>
              </div>
            </div>
            <p>Servidor TCP multiplataforma (Winsock2 / POSIX) com <strong>protocolo binário próprio</strong> (header packed de 88 bytes) e threads concorrentes (<span class="mono">std::thread</span> / Pthreads).</p>
          </div>

          <div class="card accent-violet">
            <div style="display:flex; align-items:center; gap:18px;">
              <div class="icon-box violet">{ICONS['layers']}</div>
              <div>
                <h3>Cloudflare Workers + Durable Objects</h3>
                <span class="mono" style="font-size:15px; color:#d8b4fe;">worker/src/broker.ts • public/viewport3d.js</span>
              </div>
            </div>
            <p>Coordenação stateful na Edge com <strong>WebSocket Hibernation</strong>, fila Work-Stealing, histórico em <strong>SQLite</strong> e interface Web com Wireframe 3D estilo Cinema 4D.</p>
          </div>
        </div>
      </div>
    """, 4))

    # ===== SLIDE 5: PIPELINE NA GPU (CUDA + SHARED MEMORY) =====
    slides.append(wrap_slide(f"""
      <div class="kicker">04 • Computação em GPU</div>
      <h1>Pipeline CUDA na VRAM &amp; Shared Memory Tiling</h1>
      <p class="lead">Path Tracing e Non-Local Means encadeados diretamente na GPU — zero cópia intermediária GPU↔CPU.</p>
      <div class="content">
        <div class="grid-2" style="gap:40px; align-items:center;">
          <div style="display:flex; flex-direction:column; gap:20px;">
            <div class="card accent-cyan" style="padding:26px 28px;">
              <h3 style="font-size:23px; color:#7dd3fc;">1. Path Tracing Determinístico (<span class="mono">PCG32</span>)</h3>
              <p style="font-size:19px;">Geometria da cena em <span class="mono">__constant__</span> memory (broadcast em cache). Mesmo RNG determinístico na CPU e GPU garante validação numérica exata.</p>
            </div>
            <div class="card accent-violet" style="padding:26px 28px;">
              <h3 style="font-size:23px; color:#d8b4fe;">2. NLM com Shared Memory Tiling</h3>
              <p style="font-size:19px;">Cada bloco <span class="mono">16×16</span> carrega cooperativamente o tile + borda (<em>halo</em>) na <span class="mono">__shared__</span> SRAM on-chip — eliminando leituras repetidas da VRAM e acelerando o NLM em até <strong>1,6×</strong> sobre Memória Global com <strong><span class="mono">MAE = 0</span></strong>.</p>
            </div>
            <div class="card" style="padding:22px 28px;">
              <p style="font-size:18px;"><strong style="color:#f59e0b;">Zero cópia intermediária:</strong> Kernel 2 lê direto o buffer <span class="mono">d_raw</span> deixado pelo Kernel 1 na VRAM — apenas <strong>1 transferência D2H</strong> no final.</p>
            </div>
          </div>

          <div style="display:flex; flex-direction:column; gap:20px;">
            <div class="frame" style="height:295px;">
              <img src="{img_cornell_raw}" alt="Cornell Raw" />
              <span class="caption-tag" style="color:#fca5a5;">ANTES • Path Tracing 24 SPP (Ruído Monte Carlo)</span>
            </div>
            <div class="frame" style="height:295px;">
              <img src="{img_cornell_dn}" alt="Cornell Denoised" />
              <span class="caption-tag" style="color:#6ee7b7;">DEPOIS • NLM Denoiser em CUDA Shared Memory</span>
            </div>
          </div>
        </div>
      </div>
    """, 5))

    # ===== SLIDE 6: PARALELISMO HETEROGÊNEO =====
    slides.append(wrap_slide(f"""
      <div class="kicker amber">05 • Sistemas Distribuídos na Prática</div>
      <h1>Paralelismo Heterogêneo: GPU + CPU Juntas</h1>
      <p class="lead">Duas camadas de cooperação simultânea entre o nó remoto (Colab T4) e o nó local (Laptop OpenMP).</p>
      <div class="content">
        <div class="grid-2" style="gap:38px;">
          <div class="card accent-amber" style="gap:20px;">
            <div style="display:flex; align-items:center; gap:16px;">
              <div class="icon-box amber">{ICONS['grid']}</div>
              <div>
                <h3>Estágio 1 — Buckets (Work-Stealing)</h3>
                <span style="font-size:16px; color:#fcd34d;">Estilo Cinema 4D Team Render</span>
              </div>
            </div>
            <p>A imagem (até <strong>4K UHD</strong>) é dividida em <strong>4 a 36 buckets</strong> ordenados do centro para fora.</p>
            <p>GPU e CPU puxam tiles dinamicamente da mesma fila: a GPU devora ~85% dos blocos enquanto a CPU contribui em paralelo, pintando o progresso ao vivo na tela.</p>
            <svg viewBox="0 0 640 160" width="100%" height="150" style="margin-top:auto;">
              <!-- 4x2 bucket illustration -->
              <rect x="10" y="12" width="145" height="62" rx="8" fill="rgba(56,189,248,0.18)" stroke="#38bdf8" stroke-width="2"/>
              <text x="82" y="48" fill="#7dd3fc" font-size="16" font-weight="700" text-anchor="middle">⚡ GPU #1</text>
              <rect x="168" y="12" width="145" height="62" rx="8" fill="rgba(56,189,248,0.18)" stroke="#38bdf8" stroke-width="2"/>
              <text x="240" y="48" fill="#7dd3fc" font-size="16" font-weight="700" text-anchor="middle">⚡ GPU #2</text>
              <rect x="326" y="12" width="145" height="62" rx="8" fill="rgba(16,185,129,0.18)" stroke="#10b981" stroke-width="2"/>
              <text x="398" y="48" fill="#6ee7b7" font-size="16" font-weight="700" text-anchor="middle">🟢 CPU #3</text>
              <rect x="484" y="12" width="145" height="62" rx="8" fill="rgba(56,189,248,0.18)" stroke="#38bdf8" stroke-width="2"/>
              <text x="556" y="48" fill="#7dd3fc" font-size="16" font-weight="700" text-anchor="middle">⚡ GPU #4</text>

              <rect x="10" y="86" width="145" height="62" rx="8" fill="rgba(56,189,248,0.18)" stroke="#38bdf8" stroke-width="2"/>
              <text x="82" y="122" fill="#7dd3fc" font-size="16" font-weight="700" text-anchor="middle">⚡ GPU #5</text>
              <rect x="168" y="86" width="145" height="62" rx="8" fill="rgba(56,189,248,0.18)" stroke="#38bdf8" stroke-width="2"/>
              <text x="240" y="122" fill="#7dd3fc" font-size="16" font-weight="700" text-anchor="middle">⚡ GPU #6</text>
              <rect x="326" y="86" width="145" height="62" rx="8" fill="rgba(56,189,248,0.18)" stroke="#38bdf8" stroke-width="2"/>
              <text x="398" y="122" fill="#7dd3fc" font-size="16" font-weight="700" text-anchor="middle">⚡ GPU #7</text>
              <rect x="484" y="86" width="145" height="62" rx="8" fill="rgba(16,185,129,0.18)" stroke="#10b981" stroke-width="2"/>
              <text x="556" y="122" fill="#6ee7b7" font-size="16" font-weight="700" text-anchor="middle">🟢 CPU #8</text>
            </svg>
          </div>

          <div class="card accent-violet" style="gap:20px;">
            <div style="display:flex; align-items:center; gap:16px;">
              <div class="icon-box pink">{ICONS['sparkles']}</div>
              <div>
                <h3>Estágio 2 — Pós-FX em Paralelo</h3>
                <span style="font-size:16px; color:#f9a8d4;">NLM (GPU) + Bloom (CPU) simultâneos</span>
              </div>
            </div>
            <p>Ao concluir os buckets, o Durable Object dispara <strong>simultaneamente</strong>:</p>
            <div style="display:grid; grid-template-columns:1fr 1fr; gap:14px;">
              <div style="background:#0f1724; border:1px solid rgba(56,189,248,0.3); border-radius:12px; padding:16px;">
                <div style="color:#7dd3fc; font-weight:700; font-size:17px;">⚡ GPU CUDA (Colab)</div>
                <div style="color:#94a3b8; font-size:16px; margin-top:4px;">NLM Denoising global sem emendas de borda</div>
              </div>
              <div style="background:#1c1424; border:1px solid rgba(236,72,153,0.3); border-radius:12px; padding:16px;">
                <div style="color:#f9a8d4; font-weight:700; font-size:17px;">✨ CPU OpenMP (Local)</div>
                <div style="color:#94a3b8; font-size:16px; margin-top:4px;">Bloom óptico (blur separável) + vinheta</div>
              </div>
            </div>
            <div class="frame" style="height:220px; margin-top:auto;">
              <img src="{img_planetary}" alt="Planetary Bloom" />
              <span class="caption-tag" style="font-size:14px;">Composição Final • NLM GPU + Bloom CPU</span>
            </div>
          </div>
        </div>
      </div>
    """, 6))

    # ===== SLIDE 7: PROBLEMAS ENFRENTADOS & SOLUÇÕES =====
    slides.append(wrap_slide(f"""
      <div class="kicker">06 • Engenharia na Prática</div>
      <h1>Problemas Enfrentados &amp; Soluções Aplicadas</h1>
      <p class="lead">Quatro desafios reais encontrados durante a construção e os testes distribuídos — e como foram resolvidos.</p>
      <div class="content">
        <div style="display:flex; flex-direction:column; gap:18px;">
          <div class="card" style="flex-direction:row; align-items:center; gap:28px; padding:24px 32px;">
            <div class="icon-box amber" style="flex-shrink:0;">{ICONS['globe']}</div>
            <div style="flex:0.95;"><h3 style="font-size:22px; color:#fcd34d;">Firewall / NAT &amp; Colab sem IP Público</h3><p style="font-size:18px;">Redes universitárias bloqueiam portas TCP de entrada.</p></div>
            <div style="font-size:28px; color:#475569;">→</div>
            <div style="flex:1.25;"><p style="font-size:19px; color:#e2e8f0;"><strong>Cloudflare Edge como Broker:</strong> tanto Colab quanto laptop abrem WebSocket <strong>de saída (porta 443)</strong> autenticados por token timing-safe.</p></div>
          </div>

          <div class="card" style="flex-direction:row; align-items:center; gap:28px; padding:24px 32px;">
            <div class="icon-box violet" style="flex-shrink:0;">{ICONS['layers']}</div>
            <div style="flex:0.95;"><h3 style="font-size:22px; color:#d8b4fe;">Limite de 1 MiB/frame WebSocket em 4K</h3><p style="font-size:18px;">Frames 4K não cabem crus em uma mensagem WS.</p></div>
            <div style="font-size:28px; color:#475569;">→</div>
            <div style="flex:1.25;"><p style="font-size:19px; color:#e2e8f0;"><strong>Buckets pequenos (~25 KB) + JPEG adaptativo:</strong> qualidade ajustada dinamicamente e fracionamento automático abaixo de 700 KB.</p></div>
          </div>

          <div class="card" style="flex-direction:row; align-items:center; gap:28px; padding:24px 32px;">
            <div class="icon-box" style="flex-shrink:0;">{ICONS['zap']}</div>
            <div style="flex:0.95;"><h3 style="font-size:22px; color:#7dd3fc;">Overhead de RTT &amp; Payload Duplicado</h3><p style="font-size:18px;">Rede chegou a ocupar ~43% do tempo em 16 buckets.</p></div>
            <div style="font-size:28px; color:#475569;">→</div>
            <div style="flex:1.25;"><p style="font-size:19px; color:#e2e8f0;"><strong>Double-Buffered Prefetch (2 buckets em voo na GPU)</strong> + remoção dos JPEGs duplicados na resposta HTTP.</p></div>
          </div>

          <div class="card" style="flex-direction:row; align-items:center; gap:28px; padding:24px 32px;">
            <div class="icon-box green" style="flex-shrink:0;">{ICONS['shield']}</div>
            <div style="flex:0.95;"><h3 style="font-size:22px; color:#6ee7b7;">Race Condition HTTP vs. WebSocket</h3><p style="font-size:18px;">Resposta HTTP chegava antes do último bucket WS (tile preto).</p></div>
            <div style="font-size:28px; color:#475569;">→</div>
            <div style="flex:1.25;"><p style="font-size:19px; color:#e2e8f0;"><strong>Barreira determinística no cliente:</strong> só costura o canvas e dispara o Estágio 2 após confirmar todos os <span class="mono">N/N</span> tiles pintados.</p></div>
          </div>
        </div>
      </div>
    """, 7))

    # ===== SLIDE 8: TOLERÂNCIA A FALHAS & PLANO B =====
    slides.append(wrap_slide(f"""
      <div class="kicker" style="color:#10b981;">07 • Resiliência e Disponibilidade</div>
      <h1>Tolerância a Falhas &amp; Plano B Offline</h1>
      <p class="lead">Eliminação do ponto único de falha tanto na nuvem (queda de nó GPU) quanto na sala de aula (queda de internet).</p>
      <div class="content">
        <div class="grid-2" style="gap:36px;">
          <div class="card accent-green" style="gap:20px;">
            <div style="display:flex; align-items:center; gap:16px;">
              <div class="icon-box green">{ICONS['shield']}</div>
              <h3>Failover Automático em Tempo Real</h3>
            </div>
            <div style="display:flex; flex-direction:column; gap:14px; margin-top:6px;">
              <div style="display:flex; gap:16px; align-items:flex-start;">
                <span class="mono" style="color:#f59e0b; font-weight:800; font-size:20px;">01</span>
                <p style="font-size:19px;"><strong>Detecção imediata:</strong> Durable Object captura <span class="mono">webSocketClose</span> se o Colab desconectar durante o render.</p>
              </div>
              <div style="display:flex; gap:16px; align-items:flex-start;">
                <span class="mono" style="color:#38bdf8; font-weight:800; font-size:20px;">02</span>
                <p style="font-size:19px;"><strong>Reenfileiramento seguro:</strong> o bucket em voo volta à frente da fila (<span class="mono">queue.unshift</span>) e o banner de failover avisa o usuário.</p>
              </div>
              <div style="display:flex; gap:16px; align-items:flex-start;">
                <span class="mono" style="color:#10b981; font-weight:800; font-size:20px;">03</span>
                <p style="font-size:19px;"><strong>Recuperação garantida:</strong> um loop de recuperação acorda o nó <strong>CPU OpenMP</strong> sobrevivente (mesmo que já estivesse ocioso) para concluir 100% do frame.</p>
              </div>
            </div>
          </div>

          <div class="card accent-amber" style="gap:20px;">
            <div style="display:flex; align-items:center; gap:16px;">
              <div class="icon-box amber">{ICONS['wifiOff']}</div>
              <h3>Plano B: Modo 100% Offline</h3>
            </div>
            <p style="font-size:20px;">Se o Wi-Fi cair totalmente durante uma apresentação ou em campo, o mesmo agente local sobe o servidor web embutido:</p>
            <div style="background:#0a0d14; border:1px solid rgba(245,158,11,0.35); border-radius:12px; padding:18px 20px; font-size:17px; color:#fcd34d;" class="mono">
              python node_agent.py --offline-ui --http-port 8000
            </div>
            <p style="font-size:19px;">Serve <strong>exatamente a mesma interface web</strong> (Wireframe 3D, Buckets, NLM e Bloom) em <span class="mono">127.0.0.1:8000</span>, falando via Socket TCP direto com o <span class="mono">engine_cpu.exe</span> compilado estaticamente.</p>
          </div>
        </div>
      </div>
    """, 8))

    # ===== SLIDE 9: RESULTADOS & BENCHMARKS REAIS =====
    slides.append(wrap_slide(f"""
      <div class="kicker">08 • Avaliação Experimental</div>
      <h1>Resultados &amp; Benchmarks Reais</h1>
      <p class="lead">Medições reais coletadas na GPU <strong>NVIDIA Tesla T4 (Google Colab)</strong> vs. <strong>CPU Local (16 threads OpenMP)</strong>.</p>
      <div class="content" style="gap:24px;">
        <!-- Top 3 KPI cards -->
        <div class="grid-3">
          <div class="card accent-cyan" style="padding:24px 28px; gap:6px;">
            <span style="font-size:16px; color:#7dd3fc; font-weight:700; text-transform:uppercase;">Speedup CUDA vs CPU Seq</span>
            <div class="mono" style="font-size:58px; font-weight:800; color:#f8fafc;">144×</div>
            <span style="font-size:17px; color:#94a3b8;">Self-test (113,9 ms → 0,79 ms • MAE = 0)</span>
          </div>
          <div class="card accent-violet" style="padding:24px 28px; gap:6px;">
            <span style="font-size:16px; color:#d8b4fe; font-weight:700; text-transform:uppercase;">GPU T4 vs CPU 16 Threads</span>
            <div class="mono" style="font-size:58px; font-weight:800; color:#f8fafc;">33,4×</div>
            <span style="font-size:17px; color:#94a3b8;">Computação pura 640×360 @ 48 SPP + NLM</span>
          </div>
          <div class="card accent-green" style="padding:24px 28px; gap:6px;">
            <span style="font-size:16px; color:#6ee7b7; font-weight:700; text-transform:uppercase;">HD 720p • 256 SPP + NLM</span>
            <div class="mono" style="font-size:58px; font-weight:800; color:#f8fafc;">0,96 s</div>
            <span style="font-size:17px; color:#94a3b8;">Ponta a ponta pela Cloudflare Edge na T4</span>
          </div>
        </div>

        <!-- Bottom 2 real benchmark charts -->
        <div class="grid-2" style="gap:28px;">
          <div class="card" style="padding:26px 30px; gap:16px;">
            <h3 style="font-size:21px;">Corrida ao Vivo via Cloudflare (640×360, 48 SPP + NLM)</h3>
            <svg viewBox="0 0 740 210" width="100%" height="200">
              <!-- CPU OpenMP 16T -->
              <text x="0" y="26" fill="#cbd5e1" font-size="16" font-weight="600">PC Local — CPU OpenMP (16 threads)</text>
              <rect x="0" y="38" width="520" height="36" rx="8" fill="#f59e0b"/>
              <rect x="520" y="38" width="155" height="36" rx="8" fill="#10b981"/>
              <text x="14" y="62" fill="#0b0f17" font-size="15" font-weight="800">Compute: 1.680 ms (RT 833 + NLM 847)</text>
              <text x="530" y="62" fill="#042015" font-size="14" font-weight="700">Rede 535 ms</text>
              <text x="684" y="62" fill="#f8fafc" font-size="16" font-weight="700">2,25 s</text>

              <!-- Colab CUDA T4 -->
              <text x="0" y="114" fill="#cbd5e1" font-size="16" font-weight="600">Google Colab — NVIDIA Tesla T4 (CUDA Shared)</text>
              <rect x="0" y="126" width="20" height="36" rx="6" fill="#38bdf8"/>
              <rect x="22" y="126" width="118" height="36" rx="8" fill="#10b981"/>
              <text x="150" y="150" fill="#7dd3fc" font-size="16" font-weight="700">Compute: 50,3 ms  |  Rede: 211 ms  →  457 ms total (4,92× ponta a ponta)</text>

              <!-- Legend -->
              <rect x="0" y="184" width="14" height="14" rx="3" fill="#f59e0b"/>
              <text x="22" y="196" fill="#94a3b8" font-size="14">Compute CPU</text>
              <rect x="140" y="184" width="14" height="14" rx="3" fill="#38bdf8"/>
              <text x="162" y="196" fill="#94a3b8" font-size="14">Compute CUDA GPU</text>
              <rect x="320" y="184" width="14" height="14" rx="3" fill="#10b981"/>
              <text x="342" y="196" fill="#94a3b8" font-size="14">Latência Rede + Encode</text>
            </svg>
          </div>

          <div class="card" style="padding:26px 30px; gap:14px;">
            <h3 style="font-size:21px;">Otimização na GPU &amp; Lei de Amdahl</h3>
            <svg viewBox="0 0 740 135" width="100%" height="128">
              <text x="0" y="22" fill="#94a3b8" font-size="15">NLM Memória Global (VRAM)</text>
              <rect x="0" y="32" width="460" height="26" rx="6" fill="#a855f7"/>
              <text x="472" y="51" fill="#e2e8f0" font-size="15" font-weight="700">0,40 ms (self-test)</text>

              <text x="0" y="88" fill="#94a3b8" font-size="15">NLM Memória Compartilhada (Tiling SRAM)</text>
              <rect x="0" y="98" width="280" height="26" rx="6" fill="#38bdf8"/>
              <text x="292" y="117" fill="#7dd3fc" font-size="15" font-weight="700">0,24–0,33 ms (até 1,66× mais rápido • MAE = 0)</text>
            </svg>
            <p style="font-size:17px; margin-top:auto;">
              <strong>Trade-off observado:</strong> em jobs curtos, a latência da rede limita o ganho total (Lei de Amdahl); em <strong>720p–4K / 256+ SPP</strong>, o ganho da GPU domina completamente.
            </p>
          </div>
        </div>
      </div>
    """, 9))

    # ===== SLIDE 10: DEMONSTRAÇÃO AO VIVO & CONCLUSÃO =====
    slides.append(wrap_slide(f"""
      <div class="kicker amber">09 • Encerramento</div>
      <h1>Demonstração ao Vivo &amp; Repositório</h1>
      <p class="lead">Sistema publicado, código aberto e pronto para execução em tempo real durante a apresentação.</p>
      <div class="content">
        <div class="grid-2" style="gap:40px; align-items:stretch;">
          <div class="card accent-cyan" style="gap:20px;">
            <div style="display:flex; align-items:center; gap:16px;">
              <div class="icon-box">{ICONS['play']}</div>
              <h3>Roteiro da Demo (5 min)</h3>
            </div>
            <div style="display:flex; flex-direction:column; gap:16px; margin-top:4px;">
              <p style="font-size:20px;"><strong style="color:#38bdf8;">1. Wireframe 3D:</strong> alternar entre as 6 cenas e posicionar a câmera sem clipping.</p>
              <p style="font-size:20px;"><strong style="color:#f59e0b;">2. Team Render por Buckets (4K):</strong> GPU Colab + CPU local preenchendo blocos ao vivo + Bloom paralelo.</p>
              <p style="font-size:20px;"><strong style="color:#10b981;">3. Corrida CPU vs. GPU:</strong> comparação instantânea lado a lado + slider Antes/Depois do NLM.</p>
              <p style="font-size:20px;"><strong style="color:#c084fc;">4. Failover ao Vivo:</strong> interromper a GPU no Colab no meio do render e ver a CPU assumir sem falha.</p>
            </div>
          </div>

          <div style="display:flex; flex-direction:column; gap:20px;">
            <div class="frame" style="height:290px;">
              <img src="{img_ui if img_ui else img_spheres}" alt="GPUR Studio Live" />
              <span class="caption-tag">GPUR Studio • Ao vivo na Cloudflare Edge</span>
            </div>
            <div class="card" style="padding:22px 28px; gap:14px; flex:1; justify-content:center;">
              <div style="display:flex; align-items:center; gap:14px;">
                <div class="icon-box" style="width:42px;height:42px;flex-shrink:0;">{ICONS['globe']}</div>
                <div>
                  <div style="font-size:14px; color:#94a3b8; text-transform:uppercase; font-weight:700;">Dashboard Web (Ao Vivo)</div>
                  <div class="mono" style="font-size:20px; color:#7dd3fc;">https://gpu-render-cluster.arkfx.workers.dev</div>
                </div>
              </div>
              <div style="display:flex; align-items:center; gap:14px;">
                <div class="icon-box amber" style="width:42px;height:42px;flex-shrink:0;">{ICONS['github']}</div>
                <div>
                  <div style="font-size:14px; color:#94a3b8; text-transform:uppercase; font-weight:700;">Código-Fonte + Colab + Slides</div>
                  <div class="mono" style="font-size:20px; color:#fcd34d;">https://github.com/arkfx/gpu-render-cluster</div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    """, 10))

    return slides


def main() -> int:
    browser = find_browser()
    OUT_PNG_DIR.mkdir(parents=True, exist_ok=True)
    tmp_html_dir = SLIDES_DIR / "_tmp_html"
    tmp_html_dir.mkdir(parents=True, exist_ok=True)

    slides = build_slides_html()
    png_paths: list[Path] = []

    print(f"[Slides] Rendering {len(slides)} slides at 1920x1080 using {browser}...")
    for i, html in enumerate(slides, start=1):
        html_path = tmp_html_dir / f"slide_{i:02d}.html"
        png_path = OUT_PNG_DIR / f"slide_{i:02d}.png"
        html_path.write_text(html, encoding="utf-8")

        url = html_path.resolve().as_uri()
        subprocess.run(
            [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--hide-scrollbars",
                "--force-device-scale-factor=1",
                "--window-size=1920,1080",
                f"--screenshot={png_path}",
                url,
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        png_paths.append(png_path)
        print(f"  [OK] {png_path.name} ({png_path.stat().st_size // 1024} KB)")

    # Also write a combined single-page HTML viewer for convenience
    combined_cards = "\n".join(
        f'<div class="page-wrap"><img src="rendered/slide_{i:02d}.png" alt="Slide {i:02d}" /></div>'
        for i in range(1, len(slides) + 1)
    )
    (SLIDES_DIR / "presentation.html").write_text(
        f"""<!DOCTYPE html><html lang="pt-BR"><head><meta charset="UTF-8"><title>GPUR Studio — Slides</title>
        <style>body{{margin:0;background:#070a10;display:flex;flex-direction:column;align-items:center;gap:24px;padding:24px;}}
        .page-wrap{{width:min(1280px,96vw);aspect-ratio:16/9;box-shadow:0 12px 40px rgba(0,0,0,.6);border-radius:10px;overflow:hidden;}}
        img{{width:100%;height:100%;display:block;}}</style></head><body>{combined_cards}</body></html>""",
        encoding="utf-8",
    )

    # Assemble pre-rendered raster slides into a crisp, zero-lag 16:9 PDF (1152 x 648 pt)
    print(f"[Slides] Compiling clean rasterized PDF -> {OUT_PDF}")
    page_w, page_h = 1152.0, 648.0  # Exact 16:9 widescreen (16 x 9 inches)
    pdf = rl_canvas.Canvas(str(OUT_PDF), pagesize=(page_w, page_h))
    pdf.setTitle("GPUR Studio — Sistemas Distribuídos (Apresentação)")
    pdf.setAuthor("Felipe Leal")

    for i, png_path in enumerate(png_paths, start=1):
        jpg_tmp = tmp_html_dir / f"slide_{i:02d}.jpg"
        with Image.open(png_path) as im:
            im.convert("RGB").save(jpg_tmp, format="JPEG", quality=94, optimize=True)
        pdf.drawImage(str(jpg_tmp), 0, 0, width=page_w, height=page_h)
        pdf.showPage()

    pdf.save()
    print(f"[Slides] DONE! PDF size: {OUT_PDF.stat().st_size // 1024} KB ({len(png_paths)} pages)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
