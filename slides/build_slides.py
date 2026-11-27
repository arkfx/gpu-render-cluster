"""Generate 15 minimalist 16:9 HTML/SVG slides, pre-render to 1920x1080 PNG via Chrome headless,
and compile into a clean, lag-free rasterized PDF."""

from __future__ import annotations

import base64
import subprocess
from pathlib import Path

from PIL import Image
from reportlab.pdfgen import canvas as rl_canvas

SLIDES_DIR = Path(__file__).resolve().parent
ASSETS_DIR = SLIDES_DIR / "assets"
OUT_PNG_DIR = SLIDES_DIR / "rendered"
OUT_PDF = SLIDES_DIR / "Apresentacao_Sistemas_Distribuidos.pdf"

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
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
    mime = "image/jpeg" if ext in ("jpg", "jpeg") else ("image/svg+xml" if ext == "svg" else f"image/{ext}")
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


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
    "sun": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>',
    "server": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="2" width="20" height="8" rx="2"/><rect x="2" y="14" width="20" height="8" rx="2"/><line x1="6" y1="6" x2="6.01" y2="6"/><line x1="6" y1="18" x2="6.01" y2="18"/></svg>',
    "monitor": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="3" width="20" height="14" rx="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/></svg>',
    "alert": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>',
    "github": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M15 22v-4a4.8 4.8 0 0 0-1-3.5c3 0 6-2 6-5.5.08-1.25-.27-2.48-1-3.5.28-1.15.28-2.35 0-3.5 0 0-1 0-3 1.5-2.64-.5-5.36-.5-8 0C6 2 5 2 5 2c-.3 1.15-.3 2.35 0 3.5A5.403 5.403 0 0 0 4 9c0 3.5 3 5.5 6 5.5-.39.49-.68 1.05-.85 1.65-.17.6-.22 1.23-.15 1.85v4"/><path d="M9 18c-4.51 2-5-2-7-2"/></svg>',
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
    padding: 74px 104px 86px;
    background:
      radial-gradient(900px 520px at 88% 10%, rgba(56,189,248,0.08), transparent 65%),
      radial-gradient(760px 480px at 10% 92%, rgba(245,158,11,0.07), transparent 65%),
      #0d1117;
    display: flex; flex-direction: column;
  }
  .kicker {
    font-size: 16px; font-weight: 700; letter-spacing: 0.16em; text-transform: uppercase;
    color: #38bdf8; margin-bottom: 12px;
  }
  .kicker.amber { color: #f59e0b; }
  .kicker.green { color: #10b981; }
  .kicker.violet { color: #c084fc; }
  h1 {
    font-size: 50px; font-weight: 800; letter-spacing: -0.025em; line-height: 1.12;
    color: #f8fafc; margin-bottom: 12px;
  }
  .lead {
    font-size: 22px; color: #94a3b8; line-height: 1.48; max-width: 1280px;
  }
  .content { flex: 1; display: flex; flex-direction: column; justify-content: center; margin-top: 30px; }
  .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 36px; align-items: stretch; }
  .grid-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 28px; align-items: stretch; }
  .grid-2x2 { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }
  .card {
    background: rgba(22, 27, 36, 0.88);
    border: 1px solid rgba(148, 163, 184, 0.14);
    border-radius: 18px;
    padding: 30px 32px;
    display: flex; flex-direction: column; gap: 14px;
  }
  .card.accent-cyan { border-color: rgba(56,189,248,0.35); }
  .card.accent-amber { border-color: rgba(245,158,11,0.35); }
  .card.accent-green { border-color: rgba(16,185,129,0.35); }
  .card.accent-violet { border-color: rgba(168,85,247,0.35); }
  .icon-box {
    width: 50px; height: 50px; border-radius: 13px;
    display: grid; place-items: center; flex-shrink: 0;
    background: rgba(56,189,248,0.12); color: #38bdf8;
    border: 1px solid rgba(56,189,248,0.25);
  }
  .icon-box svg { width: 25px; height: 25px; }
  .icon-box.amber { background: rgba(245,158,11,0.12); color: #f59e0b; border-color: rgba(245,158,11,0.28); }
  .icon-box.green { background: rgba(16,185,129,0.12); color: #10b981; border-color: rgba(16,185,129,0.28); }
  .icon-box.violet { background: rgba(168,85,247,0.12); color: #c084fc; border-color: rgba(168,85,247,0.28); }
  .icon-box.pink { background: rgba(236,72,153,0.12); color: #f472b6; border-color: rgba(236,72,153,0.28); }
  .card h3 { font-size: 25px; font-weight: 700; color: #f8fafc; letter-spacing: -0.01em; }
  .card p { font-size: 19.5px; color: #94a3b8; line-height: 1.5; }
  .card p strong, li strong { color: #e2e8f0; }
  .bullet-list { list-style: none; display: flex; flex-direction: column; gap: 12px; }
  .bullet-list li {
    position: relative; padding-left: 22px;
    font-size: 19px; color: #94a3b8; line-height: 1.46;
  }
  .bullet-list li::before {
    content: ""; position: absolute; left: 0; top: 10px;
    width: 8px; height: 8px; border-radius: 50%; background: #38bdf8;
  }
  .bullet-list.amber li::before { background: #f59e0b; }
  .bullet-list.green li::before { background: #10b981; }
  .bullet-list.violet li::before { background: #c084fc; }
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
    border: 1px solid rgba(148,163,184,0.22);
    background: #070a10; position: relative;
  }
  .frame img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .caption-tag {
    position: absolute; bottom: 14px; left: 14px;
    padding: 7px 14px; border-radius: 8px;
    background: rgba(13, 17, 23, 0.86); border: 1px solid rgba(255,255,255,0.14);
    font-size: 15.5px; font-weight: 700; color: #f8fafc;
  }
  .footer {
    position: absolute; left: 104px; right: 104px; bottom: 32px;
    display: flex; justify-content: space-between; align-items: center;
    font-size: 15px; color: #64748b; letter-spacing: 0.03em;
  }
  .progress-bar {
    position: absolute; left: 0; bottom: 0; height: 4px;
    background: linear-gradient(90deg, #f59e0b, #38bdf8);
  }
"""


def wrap_slide(body_html: str, idx: int, total: int, show_footer: bool = True) -> str:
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
    img_studio = img_data_uri("studio_hd.jpg")
    img_prism = img_data_uri("prism_hd.jpg")
    img_planetary = img_data_uri("planetary_hd.jpg")
    img_sph_4 = img_data_uri("spheres_4spp_hd.jpg")
    img_sph_256 = img_data_uri("spheres_256spp_hd.jpg")
    img_sph_raw = img_data_uri("spheres_raw_hd.jpg")
    img_sph_nlm = img_data_uri("spheres_nlm_hd.jpg")
    img_cor_raw = img_data_uri("cornell_raw_hd.jpg")
    img_cor_nlm = img_data_uri("cornell_nlm_hd.jpg")
    qr_dash = img_data_uri("qr_dashboard.svg")
    qr_git = img_data_uri("qr_github.svg")

    raw_slides: list[tuple[str, bool]] = []

    # ===== 01. CAPA =====
    raw_slides.append((f"""
      <div style="flex:1; display:grid; grid-template-columns: 1.06fr 0.94fr; gap:56px; align-items:center;">
        <div style="display:flex; flex-direction:column; gap:24px;">
          <div style="display:inline-flex; align-items:center; gap:12px;">
            <div style="width:14px;height:14px;border-radius:4px;background:linear-gradient(135deg,#f59e0b,#38bdf8);"></div>
            <span class="kicker" style="margin:0;">Atividade Prática • Sistemas Distribuídos</span>
          </div>
          <h1 style="font-size:74px; line-height:1.04; margin:0;">GPUR Studio</h1>
          <p style="font-size:30px; color:#cbd5e1; line-height:1.38; font-weight:500;">
            Renderização 3D Distribuída com <span style="color:#38bdf8;">Path Tracing</span>,
            <span style="color:#c084fc;">NLM Denoising</span> e Pós-Processamento Paralelo
          </p>
          <p class="lead" style="font-size:21px;">
            Orquestrando GPU remota (Google Colab T4) e CPU local (OpenMP) em tempo real através da Cloudflare Edge.
          </p>
          <div class="pill-row" style="margin-top:8px;">
            <span class="pill cyan">NVIDIA CUDA</span>
            <span class="pill green">OpenMP</span>
            <span class="pill amber">Sockets TCP</span>
            <span class="pill violet">Cloudflare Workers + DO</span>
          </div>
          <div style="margin-top:26px; padding-top:22px; border-top:1px solid rgba(148,163,184,0.16); display:flex; gap:40px; color:#94a3b8; font-size:19px;">
            <span><strong style="color:#f8fafc;">Aluno:</strong> Felipe Leal</span>
            <span><strong style="color:#f8fafc;">Disciplina:</strong> Sistemas Distribuídos</span>
          </div>
        </div>

        <div style="display:flex; flex-direction:column; gap:18px;">
          <div class="frame" style="height:445px;">
            <img src="{img_studio}" alt="Estúdio Neon HD" />
            <span class="caption-tag">Estúdio Neon (HD) • Path Tracing + NLM</span>
          </div>
          <div style="display:grid; grid-template-columns:1fr 1fr; gap:18px;">
            <div class="frame" style="height:225px;">
              <img src="{img_prism}" alt="Galeria de Vidro HD" />
              <span class="caption-tag" style="font-size:14px;">Galeria de Vidro</span>
            </div>
            <div class="frame" style="height:225px;">
              <img src="{img_planetary}" alt="Sistema Planetário HD" />
              <span class="caption-tag" style="font-size:14px;">Eclipse Planetário</span>
            </div>
          </div>
        </div>
      </div>
    """, False))

    # ===== 02. O PROBLEMA E MOTIVAÇÃO =====
    raw_slides.append((f"""
      <div class="kicker amber">01 • Motivação</div>
      <h1>Por que um único computador não basta?</h1>
      <p class="lead">Gerar imagens 3D fotorrealistas expõe três gargalos clássicos que motivam o uso de Sistemas Distribuídos.</p>
      <div class="content">
        <div class="grid-3">
          <div class="card accent-cyan">
            <div class="icon-box">{ICONS['zap']}</div>
            <h3>Custo Computacional Alto</h3>
            <p>Uma cena 3D realista exige simular <strong>milhões a bilhões de raios de luz</strong> para cada quadro.</p>
            <p style="margin-top:auto; padding-top:14px; border-top:1px solid rgba(148,163,184,0.12); font-size:18px;">
              Um notebook comum sem GPU dedicada leva <strong style="color:#38bdf8;">dezenas de segundos</strong> para um único frame em HD.
            </p>
          </div>
          <div class="card accent-amber">
            <div class="icon-box amber">{ICONS['alert']}</div>
            <h3>Ponto Único de Falha &amp; Rede</h3>
            <p>Depender de uma única máquina significa <strong>parar todo o trabalho</strong> caso ela desconecte ou trave.</p>
            <p style="margin-top:auto; padding-top:14px; border-top:1px solid rgba(148,163,184,0.12); font-size:18px;">
              Além disso, <strong style="color:#f59e0b;">firewalls universitários e o Colab</strong> bloqueiam conexões diretas de entrada.
            </p>
          </div>
          <div class="card accent-violet">
            <div class="icon-box violet">{ICONS['globe']}</div>
            <h3>Gargalo de Transferência</h3>
            <p>Enviar arquivos pesados pela internet desperdiça tempo de rede e pode anular o ganho da GPU remota.</p>
            <p style="margin-top:auto; padding-top:14px; border-top:1px solid rgba(148,163,184,0.12); font-size:18px;">
              Ideal para computação remota: <strong style="color:#c084fc;">~200 bytes de entrada</strong> geram bilhões de cálculos na GPU.
            </p>
          </div>
        </div>
      </div>
    """, True))

    # ===== 03. O QUE É PATH TRACING 3D =====
    raw_slides.append((f"""
      <div class="kicker">02 • Fundamentos</div>
      <h1>O que é Path Tracing 3D?</h1>
      <p class="lead">Uma técnica de renderização que simula o caminho físico real da luz rebatendo pela cena.</p>
      <div class="content">
        <div class="grid-2" style="gap:38px; align-items:center;">
          <div style="display:flex; flex-direction:column; gap:20px;">
            <div class="card accent-cyan" style="padding:26px 30px;">
              <div style="display:flex; align-items:center; gap:14px;">
                <div class="icon-box">{ICONS['sun']}</div>
                <h3>Como funciona na prática</h3>
              </div>
              <ul class="bullet-list" style="margin-top:4px;">
                <li>Para cada pixel da tela, a câmera dispara vários <strong>raios de luz</strong> (<em>Samples Per Pixel</em> — SPP).</li>
                <li>Cada raio rebate em superfícies foscas, reflete em metais e atravessa vidros até atingir uma fonte de luz.</li>
                <li><strong>O dilema:</strong> poucos raios deixam a imagem granulada; para cortar o ruído pela metade, são necessários <strong>4× mais raios</strong>.</li>
              </ul>
            </div>

            <!-- Minimalist Ray Bounce SVG Diagram -->
            <div class="card" style="padding:20px 26px; background:#121722;">
              <svg viewBox="0 0 740 175" width="100%" height="158">
                <defs>
                  <marker id="rayArr" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto"><path d="M0,0 L0,6 L8,3 z" fill="#38bdf8"/></marker>
                  <marker id="rayGold" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto"><path d="M0,0 L0,6 L8,3 z" fill="#f59e0b"/></marker>
                </defs>
                <!-- Camera -->
                <rect x="18" y="54" width="108" height="50" rx="10" fill="#182232" stroke="#38bdf8" stroke-width="2"/>
                <text x="72" y="85" fill="#7dd3fc" font-size="16" font-weight="700" text-anchor="middle">Câmera</text>
                <!-- Pixel plane -->
                <line x1="168" y1="24" x2="168" y2="136" stroke="#475569" stroke-width="2" stroke-dasharray="5,5"/>
                <text x="168" y="16" fill="#94a3b8" font-size="13" text-anchor="middle">Pixel</text>
                <!-- Ray 1: Camera -> Glass sphere -->
                <line x1="126" y1="80" x2="318" y2="98" stroke="#38bdf8" stroke-width="2.5" marker-end="url(#rayArr)"/>
                <circle cx="352" cy="100" r="28" fill="#1e293b" stroke="#38bdf8" stroke-width="2"/>
                <text x="352" y="105" fill="#e2e8f0" font-size="13" font-weight="700" text-anchor="middle">Vidro</text>
                <!-- Ray 2: Bounce -> Metal sphere -->
                <line x1="378" y1="86" x2="494" y2="56" stroke="#38bdf8" stroke-width="2.5" marker-end="url(#rayArr)"/>
                <circle cx="526" cy="48" r="26" fill="#262015" stroke="#f59e0b" stroke-width="2"/>
                <text x="526" y="53" fill="#fcd34d" font-size="13" font-weight="700" text-anchor="middle">Metal</text>
                <!-- Ray 3: Bounce -> Light -->
                <line x1="552" y1="44" x2="646" y2="44" stroke="#f59e0b" stroke-width="2.5" marker-end="url(#rayGold)"/>
                <circle cx="684" cy="44" r="25" fill="rgba(250,204,21,0.22)" stroke="#facc15" stroke-width="2.5"/>
                <text x="684" y="49" fill="#fef08a" font-size="14" font-weight="800" text-anchor="middle">Luz</text>
                <text x="370" y="164" fill="#94a3b8" font-size="14.5" text-anchor="middle">Cada pixel é independente → ideal para milhares de núcleos em paralelo na GPU</text>
              </svg>
            </div>
          </div>

          <div style="display:flex; flex-direction:column; gap:18px;">
            <div class="frame" style="height:312px;">
              <img src="{img_sph_4}" alt="4 SPP ruidoso" />
              <span class="caption-tag" style="color:#fca5a5;">4 SPP (4 raios/pixel) • Rápido, porém com muito ruído</span>
            </div>
            <div class="frame" style="height:312px;">
              <img src="{img_sph_256}" alt="256 SPP limpo" />
              <span class="caption-tag" style="color:#6ee7b7;">256 SPP (64× mais raios) • Sombras e reflexos convergidos</span>
            </div>
          </div>
        </div>
      </div>
    """, True))

    # ===== 04. O QUE É NLM DENOISING =====
    raw_slides.append((f"""
      <div class="kicker violet">03 • Fundamentos</div>
      <h1>O que é NLM Denoising (Remoção de Ruído)?</h1>
      <p class="lead"><em>Non-Local Means</em> limpa a granulação do Path Tracing sem precisar disparar centenas de raios extras.</p>
      <div class="content">
        <div class="grid-2" style="gap:38px; align-items:center;">
          <div style="display:flex; flex-direction:column; gap:20px;">
            <div class="card accent-violet" style="padding:26px 30px;">
              <div style="display:flex; align-items:center; gap:14px;">
                <div class="icon-box violet">{ICONS['sparkles']}</div>
                <h3>Por que não usar um Blur comum?</h3>
              </div>
              <ul class="bullet-list violet" style="margin-top:4px;">
                <li>Um filtro de desfoque simples mistura pixels vizinhos indiscriminadamente, <strong>borrando bordas e reflexos</strong>.</li>
                <li>O <strong>NLM</strong> compara pequenos blocos (<em>patches</em> <span class="mono">5×5</span>) dentro de uma janela (<span class="mono">13×13</span>) ao redor de cada pixel.</li>
                <li>Ele dá peso alto apenas a regiões com <strong>textura semelhante</strong> — limpando o ruído mantendo contornos nítidos.</li>
              </ul>
            </div>

            <div class="card accent-cyan" style="padding:22px 28px;">
              <h3 style="font-size:21px; color:#7dd3fc;">Ponto Ideal Calibrado (Padrão no GPUR Studio)</h3>
              <p style="font-size:18.5px;">
                Força <span class="mono" style="color:#f8fafc;">h</span> muito baixa deixa ruído; alta demais borra detalhes.
                Após testes em HD, definimos <strong style="color:#6ee7b7;">Patch = 2 (5×5) • Busca = 6 (13×13) • h = 0.11</strong> como padrão equilibrado.
              </p>
            </div>
          </div>

          <div style="display:flex; flex-direction:column; gap:18px;">
            <div class="frame" style="height:312px;">
              <img src="{img_sph_raw}" alt="Esferas 24 SPP Raw" />
              <span class="caption-tag" style="color:#fca5a5;">ANTES • 24 SPP Bruto (Ruído granulado nas esferas e piso)</span>
            </div>
            <div class="frame" style="height:312px;">
              <img src="{img_sph_nlm}" alt="Esferas NLM Sweet Spot" />
              <span class="caption-tag" style="color:#6ee7b7;">DEPOIS • NLM (h = 0.11) • Superfícies lisas e reflexos nítidos</span>
            </div>
          </div>
        </div>
      </div>
    """, True))

    # ===== 05. ARQUITETURA — VISÃO GERAL =====
    raw_slides.append((f"""
      <div class="kicker">04 • Arquitetura — Visão Geral</div>
      <h1>Arquitetura Distribuída: Edge + Cluster Heterogêneo</h1>
      <p class="lead">Três camadas independentes conectadas apenas por conexões seguras de saída (porta 443).</p>
      <div class="content" style="gap:24px;">
        <div class="card" style="padding:28px 32px; background:#121722;">
          <svg viewBox="0 0 1640 430" width="100%" height="405">
            <defs>
              <marker id="arrC" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto"><path d="M0,0 L0,6 L9,3 z" fill="#38bdf8"/></marker>
              <marker id="arrA" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto"><path d="M0,0 L0,6 L9,3 z" fill="#f59e0b"/></marker>
              <marker id="arrG" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto"><path d="M0,0 L0,6 L9,3 z" fill="#10b981"/></marker>
            </defs>

            <!-- Client Browser -->
            <rect x="20" y="125" width="320" height="175" rx="16" fill="#182030" stroke="#38bdf8" stroke-width="2"/>
            <text x="180" y="168" fill="#7dd3fc" font-size="16" font-weight="700" text-anchor="middle" letter-spacing="2">CLIENTE WEB</text>
            <text x="180" y="205" fill="#f8fafc" font-size="24" font-weight="700" text-anchor="middle">GPUR Studio UI</text>
            <text x="180" y="238" fill="#94a3b8" font-size="17" text-anchor="middle">Wireframe 3D • Buckets ao Vivo</text>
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
            <text x="730" y="212" fill="#e2e8f0" font-size="17" text-anchor="middle">Fila de Buckets + Failover Automático</text>
            <rect x="550" y="246" width="172" height="48" rx="10" fill="#141824" stroke="rgba(168,85,247,0.4)"/>
            <text x="636" y="276" fill="#d8b4fe" font-size="16" text-anchor="middle">Histórico SQLite</text>
            <rect x="738" y="246" width="172" height="48" rx="10" fill="#141824" stroke="rgba(56,189,248,0.4)"/>
            <text x="824" y="276" fill="#7dd3fc" font-size="16" text-anchor="middle">WebSockets</text>
            <text x="730" y="328" fill="#94a3b8" font-size="15" text-anchor="middle">Autenticação por Token (SHA-256) • Site Estático</text>

            <!-- Arrow Edge <-> Colab GPU -->
            <path d="M950 165 L1120 102" stroke="#38bdf8" stroke-width="3" fill="none" marker-end="url(#arrC)"/>
            <text x="1032" y="106" fill="#7dd3fc" font-size="15" font-weight="600" text-anchor="middle">WSS 443 (Saída)</text>

            <!-- Node 1: Colab GPU -->
            <rect x="1130" y="18" width="490" height="176" rx="16" fill="#132230" stroke="#38bdf8" stroke-width="2"/>
            <text x="1158" y="54" fill="#38bdf8" font-size="15" font-weight="700" letter-spacing="1.5">NÓ REMOTO • GOOGLE COLAB</text>
            <text x="1158" y="88" fill="#f8fafc" font-size="23" font-weight="700">NVIDIA Tesla T4 (CUDA)</text>
            <rect x="1158" y="108" width="180" height="62" rx="9" fill="#0d1520" stroke="rgba(56,189,248,0.35)"/>
            <text x="1248" y="135" fill="#cbd5e1" font-size="15" font-weight="600" text-anchor="middle">node_agent.py</text>
            <text x="1248" y="156" fill="#64748b" font-size="13" text-anchor="middle">Ponte WSS ↔ TCP</text>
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
            <text x="1248" y="349" fill="#cbd5e1" font-size="15" font-weight="600" text-anchor="middle">GPUR_Studio_Node</text>
            <text x="1248" y="370" fill="#64748b" font-size="13" text-anchor="middle">WSS + Modo Offline</text>
            <line x1="1342" y1="353" x2="1394" y2="353" stroke="#f59e0b" stroke-width="2.5" marker-end="url(#arrA)"/>
            <rect x="1402" y="322" width="194" height="62" rx="9" fill="#0d1520" stroke="#10b981"/>
            <text x="1499" y="349" fill="#6ee7b7" font-size="15" font-weight="700" text-anchor="middle">engine_cpu.exe</text>
            <text x="1499" y="370" fill="#94a3b8" font-size="13" text-anchor="middle">Socket TCP :9000</text>
          </svg>
        </div>

        <div class="grid-3">
          <div class="card" style="padding:20px 26px;">
            <p style="font-size:19px;"><strong style="color:#38bdf8;">Sem abrir portas:</strong> Tanto o Colab quanto o laptop iniciam a conexão de saída (porta 443).</p>
          </div>
          <div class="card" style="padding:20px 26px;">
            <p style="font-size:19px;"><strong style="color:#f59e0b;">Mesmo motor C++17:</strong> Compilado com CUDA no Linux (Colab) e com OpenMP no Windows (laptop).</p>
          </div>
          <div class="card" style="padding:20px 26px;">
            <p style="font-size:19px;"><strong style="color:#10b981;">Cooperação Real:</strong> GPU e CPU trabalham na mesma imagem com failover automático.</p>
          </div>
        </div>
      </div>
    """, True))

    # ===== 06. ARQUITETURA DETALHADA I: CLIENTE WEB & BROKER CLOUDFLARE =====
    raw_slides.append((f"""
      <div class="kicker">05 • Arquitetura em Detalhe (Parte 1)</div>
      <h1>Cliente Web &amp; Coordenador na Cloudflare Edge</h1>
      <p class="lead">Como o navegador envia pedidos e como o Broker centraliza o estado do cluster sem precisar de servidor dedicado.</p>
      <div class="content" style="gap:26px;">
        <div class="grid-2" style="gap:34px;">
          <div class="card accent-cyan">
            <div style="display:flex; align-items:center; gap:16px;">
              <div class="icon-box">{ICONS['monitor']}</div>
              <div>
                <h3>Nó 1 — Cliente Web (Navegador)</h3>
                <span style="font-size:16px; color:#7dd3fc;">HTML5 Canvas + JavaScript puro</span>
              </div>
            </div>
            <ul class="bullet-list" style="margin-top:6px;">
              <li><strong>Pré-visualização 3D leve:</strong> Wireframe interativo para posicionar câmera e escolher entre 6 cenas sem travar o navegador.</li>
              <li><strong>Dois canais de comunicação:</strong> envia comandos por <strong>HTTP POST</strong> (<span class="mono">/api/render-buckets</span>, <span class="mono">/api/finalize</span>) e recebe cada bloco concluído ao vivo por <strong>WebSocket</strong> (<span class="mono">/ws/client</span>).</li>
              <li><strong>Montagem local:</strong> pinta cada bloco na tela conforme chega, costura a imagem final e exibe o comparador <strong>Antes / Depois</strong>.</li>
            </ul>
          </div>

          <div class="card accent-amber">
            <div style="display:flex; align-items:center; gap:16px;">
              <div class="icon-box amber">{ICONS['server']}</div>
              <div>
                <h3>Nó 2 — Broker na Cloudflare Edge</h3>
                <span style="font-size:16px; color:#fcd34d;">Worker + Durable Object com SQLite</span>
              </div>
            </div>
            <ul class="bullet-list amber" style="margin-top:6px;">
              <li><strong>Registro &amp; Segurança:</strong> autentica nós de computação em <span class="mono">/ws/node</span> usando comparação segura por hash <strong>SHA-256</strong>.</li>
              <li><strong>Orquestração com estado:</strong> conhece em tempo real quais nós têm GPU ou CPU, quantas threads possuem e quem está disponível.</li>
              <li><strong>Persistência integrada:</strong> registra cada execução e seus tempos em uma tabela <strong>SQLite</strong> interna para gráficos e exportação CSV.</li>
            </ul>
          </div>
        </div>

        <!-- Clean Message Exchange Bar -->
        <div class="card" style="padding:22px 32px; background:#121722; flex-direction:row; align-items:center; justify-content:center; gap:22px;">
          <span class="pill cyan">1. Usuário clica Render</span>
          <span style="color:#475569; font-size:24px;">→</span>
          <span class="pill amber">2. Broker divide em N blocos</span>
          <span style="color:#475569; font-size:24px;">→</span>
          <span class="pill green">3. Nós devolvem JPEGs via WSS</span>
          <span style="color:#475569; font-size:24px;">→</span>
          <span class="pill violet">4. Browser pinta ao vivo</span>
        </div>
      </div>
    """, True))

    # ===== 07. ARQUITETURA DETALHADA II: NÓS DE COMPUTAÇÃO & PROTOCOLO TCP =====
    raw_slides.append((f"""
      <div class="kicker green">06 • Arquitetura em Detalhe (Parte 2)</div>
      <h1>Nós de Computação (GPU / CPU) &amp; Protocolo Binário</h1>
      <p class="lead">Cada nó combina um agente de rede (Python) com um motor nativo de alto desempenho (C++17) falando via Socket TCP.</p>
      <div class="content" style="gap:24px;">
        <div class="grid-2" style="gap:34px;">
          <div class="card accent-cyan">
            <div style="display:flex; align-items:center; gap:16px;">
              <div class="icon-box">{ICONS['zap']}</div>
              <div>
                <h3>Nó Remoto GPU (Google Colab)</h3>
                <span style="font-size:16px; color:#7dd3fc;">Linux • NVIDIA Tesla T4 (2.560 núcleos CUDA)</span>
              </div>
            </div>
            <ul class="bullet-list" style="margin-top:4px;">
              <li><strong>Setup em 1 célula:</strong> baixa o código, compila <span class="mono">engine_cuda</span> com <span class="mono">nvcc</span> e conecta automaticamente na Cloudflare.</li>
              <li><strong>Papel no cluster:</strong> assume a maior parte dos blocos de Path Tracing (especialmente o centro pesado) e executa o <strong>NLM Denoising</strong> na GPU.</li>
              <li><strong>Pipelining local:</strong> recebe o próximo bloco da fila enquanto envia o JPEG do bloco anterior.</li>
            </ul>
          </div>

          <div class="card accent-green">
            <div style="display:flex; align-items:center; gap:16px;">
              <div class="icon-box green">{ICONS['cpu']}</div>
              <div>
                <h3>Nó Local CPU (Laptop Windows)</h3>
                <span style="font-size:16px; color:#6ee7b7;">Executável único GPUR_Studio_Node.exe</span>
              </div>
            </div>
            <ul class="bullet-list green" style="margin-top:4px;">
              <li><strong>Zero instalação:</strong> empacota <span class="mono">engine_cpu.exe</span> (OpenMP), ponte WebSocket e site offline em um único arquivo de 16 MB.</li>
              <li><strong>Detecção automática:</strong> informa ao cluster o número real de threads da máquina (<span class="mono">omp_get_max_threads</span>).</li>
              <li><strong>Papel no cluster:</strong> renderiza blocos leves de canto, aplica <strong>Bloom + Vinheta</strong> em paralelo com a GPU e atua como reserva em caso de queda.</li>
            </ul>
          </div>
        </div>

        <!-- Binary Protocol Diagram -->
        <div class="card accent-amber" style="padding:22px 30px; background:#121722;">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">
            <h3 style="font-size:21px; color:#fcd34d;">Comunicação Interna: Protocolo Binário <span class="mono">GPUR v1</span> sobre Socket TCP (<span class="mono">127.0.0.1:9000</span>)</h3>
            <span class="mono" style="font-size:15px; color:#94a3b8;">Header fixo: 88 bytes (Req) / 284 bytes (Resp)</span>
          </div>
          <svg viewBox="0 0 1560 92" width="100%" height="88">
            <rect x="0" y="14" width="180" height="58" rx="10" fill="#1e293b" stroke="#f59e0b" stroke-width="1.8"/>
            <text x="90" y="39" fill="#fcd34d" font-size="14" font-weight="700" text-anchor="middle">Magic + Versão</text>
            <text x="90" y="59" fill="#94a3b8" font-size="13" text-anchor="middle">"GPUR" v1 (8 B)</text>

            <rect x="192" y="14" width="230" height="58" rx="10" fill="#1e293b" stroke="#38bdf8" stroke-width="1.8"/>
            <text x="307" y="39" fill="#7dd3fc" font-size="14" font-weight="700" text-anchor="middle">Operação &amp; Modo</text>
            <text x="307" y="59" fill="#94a3b8" font-size="13" text-anchor="middle">PT / NLM / Bloom • CUDA/OMP</text>

            <rect x="434" y="14" width="290" height="58" rx="10" fill="#1e293b" stroke="#10b981" stroke-width="1.8"/>
            <text x="579" y="39" fill="#6ee7b7" font-size="14" font-weight="700" text-anchor="middle">Cena, Resolução &amp; Câmera</text>
            <text x="579" y="59" fill="#94a3b8" font-size="13" text-anchor="middle">6 cenas • até 4K • SPP • Yaw/Pitch/Dist</text>

            <rect x="736" y="14" width="240" height="58" rx="10" fill="#1e293b" stroke="#c084fc" stroke-width="1.8"/>
            <text x="856" y="39" fill="#d8b4fe" font-size="14" font-weight="700" text-anchor="middle">Recorte do Bucket</text>
            <text x="856" y="59" fill="#94a3b8" font-size="13" text-anchor="middle">tileX, tileY, tileW, tileH</text>

            <rect x="988" y="14" width="260" height="58" rx="10" fill="#1e293b" stroke="#f472b6" stroke-width="1.8"/>
            <text x="1118" y="39" fill="#f9a8d4" font-size="14" font-weight="700" text-anchor="middle">Parâmetros NLM + Seed</text>
            <text x="1118" y="59" fill="#94a3b8" font-size="13" text-anchor="middle">Patch=2, Busca=6, h=0.11</text>

            <rect x="1260" y="14" width="296" height="58" rx="10" fill="#132230" stroke="#38bdf8" stroke-width="1.8"/>
            <text x="1408" y="39" fill="#f8fafc" font-size="14" font-weight="700" text-anchor="middle">Payload Opcional</text>
            <text x="1408" y="59" fill="#94a3b8" font-size="13" text-anchor="middle">Bytes da imagem (NLM / Bloom)</text>
          </svg>
        </div>
      </div>
    """, True))

    # ===== 08. TECNOLOGIAS APLICADAS =====
    raw_slides.append((f"""
      <div class="kicker">07 • Requisitos da Disciplina</div>
      <h1>Tecnologias Aplicadas</h1>
      <p class="lead">Combina <strong>4 tecnologias da lista obrigatória</strong> (CUDA, OpenMP, Sockets e Threads) em um sistema completo.</p>
      <div class="content">
        <div class="grid-2x2">
          <div class="card accent-cyan">
            <div style="display:flex; align-items:center; gap:16px;">
              <div class="icon-box">{ICONS['zap']}</div>
              <div>
                <h3>CUDA Graphics (GPU)</h3>
                <span class="mono" style="font-size:15px; color:#7dd3fc;">engine/src/pipeline_cuda.cu</span>
              </div>
            </div>
            <p>Milhares de threads rodando em paralelo em blocos <span class="mono">16×16</span> para Path Tracing e NLM, usando memória rápida interna da GPU para evitar acessos repetidos à VRAM.</p>
          </div>

          <div class="card accent-green">
            <div style="display:flex; align-items:center; gap:16px;">
              <div class="icon-box green">{ICONS['cpu']}</div>
              <div>
                <h3>OpenMP (CPU Multi-Core)</h3>
                <span class="mono" style="font-size:15px; color:#6ee7b7;">engine/src/pipeline_cpu.cpp</span>
              </div>
            </div>
            <p>Distribui automaticamente as linhas da imagem entre todos os núcleos da CPU (<span class="mono">schedule(dynamic)</span>) para comparação de desempenho, buckets locais e efeito <strong>Bloom</strong>.</p>
          </div>

          <div class="card accent-amber">
            <div style="display:flex; align-items:center; gap:16px;">
              <div class="icon-box amber">{ICONS['plug']}</div>
              <div>
                <h3>Sockets TCP Nativos + Threads</h3>
                <span class="mono" style="font-size:15px; color:#fcd34d;">engine/src/tcp_server.cpp • protocol.h</span>
              </div>
            </div>
            <p>Servidor TCP em C++17 (Winsock2 no Windows e POSIX no Linux) com protocolo binário enxuto e atendimento concorrente via threads (<span class="mono">std::thread</span> / Pthreads).</p>
          </div>

          <div class="card accent-violet">
            <div style="display:flex; align-items:center; gap:16px;">
              <div class="icon-box violet">{ICONS['layers']}</div>
              <div>
                <h3>Cloudflare Workers + Durable Object</h3>
                <span class="mono" style="font-size:15px; color:#d8b4fe;">worker/src/broker.ts • public/</span>
              </div>
            </div>
            <p>Orquestrador global na Edge responsável pela fila distribuída de blocos, failover automático, histórico em <strong>SQLite</strong> e entrega da interface Web.</p>
          </div>
        </div>
      </div>
    """, True))

    # ===== 09. PIPELINE CUDA NA GPU (COM NOVA IMAGEM HD NÍTIDA!) =====
    raw_slides.append((f"""
      <div class="kicker">08 • Processamento na GPU</div>
      <h1>Pipeline CUDA Encadeado na Memória da GPU</h1>
      <p class="lead">Path Tracing e NLM executam em sequência direta dentro da GPU — sem idas e vindas desnecessárias pela CPU.</p>
      <div class="content">
        <div class="grid-2" style="gap:40px; align-items:center;">
          <div style="display:flex; flex-direction:column; gap:20px;">
            <div class="card accent-cyan" style="padding:26px 28px;">
              <h3 style="font-size:23px; color:#7dd3fc;">1. Path Tracing Determinístico</h3>
              <p style="font-size:19px;">A cena inteira fica na memória constante da GPU (acesso rápido em cache). O mesmo gerador aleatório na CPU e na GPU garante resultados idênticos para validação.</p>
            </div>
            <div class="card accent-violet" style="padding:26px 28px;">
              <h3 style="font-size:23px; color:#d8b4fe;">2. NLM em Memória Compartilhada</h3>
              <p style="font-size:19px;">Cada bloco <span class="mono">16×16</span> carrega sua região e a borda vizinha para a memória interna rápida do chip, reduzindo leituras lentas da VRAM com <strong>erro zero (<span class="mono">MAE = 0</span>)</strong>.</p>
            </div>
            <div class="card" style="padding:22px 28px;">
              <p style="font-size:18.5px;"><strong style="color:#f59e0b;">Zero cópia intermediária:</strong> o filtro NLM lê direto o resultado do Path Tracing na GPU — apenas <strong>1 envio final</strong> volta para a CPU.</p>
            </div>
          </div>

          <div style="display:flex; flex-direction:column; gap:18px;">
            <div class="frame" style="height:310px;">
              <img src="{img_cor_raw}" alt="Cornell HD Raw" />
              <span class="caption-tag" style="color:#fca5a5;">ANTES (HD) • Cornell Box 32 SPP Bruto</span>
            </div>
            <div class="frame" style="height:310px;">
              <img src="{img_cor_nlm}" alt="Cornell HD NLM" />
              <span class="caption-tag" style="color:#6ee7b7;">DEPOIS (HD) • NLM em CUDA (h = 0.11 • Bordas preservadas)</span>
            </div>
          </div>
        </div>
      </div>
    """, True))

    # ===== 10. COOPERAÇÃO HETEROGÊNEA: GPU + CPU =====
    raw_slides.append((f"""
      <div class="kicker amber">09 • Paralelismo Heterogêneo</div>
      <h1>GPU e CPU Trabalhando Juntas na Mesma Imagem</h1>
      <p class="lead">Duas etapas de cooperação simultânea entre a GPU remota do Colab e a CPU local do laptop.</p>
      <div class="content">
        <div class="grid-2" style="gap:38px;">
          <div class="card accent-amber" style="gap:18px;">
            <div style="display:flex; align-items:center; gap:16px;">
              <div class="icon-box amber">{ICONS['grid']}</div>
              <div>
                <h3>Etapa 1 — Render por Blocos (Buckets)</h3>
                <span style="font-size:16px; color:#fcd34d;">Divisão dinâmica inspirada no Cinema 4D</span>
              </div>
            </div>
            <p>A imagem (até <strong>4K UHD</strong>) é dividida em <strong>4 a 36 blocos</strong> ordenados do centro (mais complexo) para as bordas (mais leves).</p>
            <p>A <strong>GPU</strong> puxa os blocos pesados do centro enquanto a <strong>CPU</strong> ajuda pegando blocos leves nos cantos — cada bloco aparece na tela assim que termina.</p>
            <svg viewBox="0 0 640 160" width="100%" height="150" style="margin-top:auto;">
              <rect x="10" y="12" width="145" height="62" rx="8" fill="rgba(16,185,129,0.18)" stroke="#10b981" stroke-width="2"/>
              <text x="82" y="48" fill="#6ee7b7" font-size="15.5" font-weight="700" text-anchor="middle">🟢 CPU (Canto)</text>
              <rect x="168" y="12" width="145" height="62" rx="8" fill="rgba(56,189,248,0.18)" stroke="#38bdf8" stroke-width="2"/>
              <text x="240" y="48" fill="#7dd3fc" font-size="15.5" font-weight="700" text-anchor="middle">⚡ GPU (Centro)</text>
              <rect x="326" y="12" width="145" height="62" rx="8" fill="rgba(56,189,248,0.18)" stroke="#38bdf8" stroke-width="2"/>
              <text x="398" y="48" fill="#7dd3fc" font-size="15.5" font-weight="700" text-anchor="middle">⚡ GPU (Centro)</text>
              <rect x="484" y="12" width="145" height="62" rx="8" fill="rgba(56,189,248,0.18)" stroke="#38bdf8" stroke-width="2"/>
              <text x="556" y="48" fill="#7dd3fc" font-size="15.5" font-weight="700" text-anchor="middle">⚡ GPU</text>

              <rect x="10" y="86" width="145" height="62" rx="8" fill="rgba(56,189,248,0.18)" stroke="#38bdf8" stroke-width="2"/>
              <text x="82" y="122" fill="#7dd3fc" font-size="15.5" font-weight="700" text-anchor="middle">⚡ GPU</text>
              <rect x="168" y="86" width="145" height="62" rx="8" fill="rgba(56,189,248,0.18)" stroke="#38bdf8" stroke-width="2"/>
              <text x="240" y="122" fill="#7dd3fc" font-size="15.5" font-weight="700" text-anchor="middle">⚡ GPU (Centro)</text>
              <rect x="326" y="86" width="145" height="62" rx="8" fill="rgba(56,189,248,0.18)" stroke="#38bdf8" stroke-width="2"/>
              <text x="398" y="122" fill="#7dd3fc" font-size="15.5" font-weight="700" text-anchor="middle">⚡ GPU (Centro)</text>
              <rect x="484" y="86" width="145" height="62" rx="8" fill="rgba(56,189,248,0.18)" stroke="#38bdf8" stroke-width="2"/>
              <text x="556" y="122" fill="#7dd3fc" font-size="15.5" font-weight="700" text-anchor="middle">⚡ GPU</text>
            </svg>
          </div>

          <div class="card accent-violet" style="gap:18px;">
            <div style="display:flex; align-items:center; gap:16px;">
              <div class="icon-box pink">{ICONS['sparkles']}</div>
              <div>
                <h3>Etapa 2 — Pós-Processamento Paralelo</h3>
                <span style="font-size:16px; color:#f9a8d4;">GPU e CPU executando filtros diferentes ao mesmo tempo</span>
              </div>
            </div>
            <p>Quando todos os blocos terminam, o Broker envia a imagem montada <strong>ao mesmo tempo</strong> para:</p>
            <div style="display:grid; grid-template-columns:1fr 1fr; gap:14px;">
              <div style="background:#0f1724; border:1px solid rgba(56,189,248,0.3); border-radius:12px; padding:16px;">
                <div style="color:#7dd3fc; font-weight:700; font-size:17px;">⚡ GPU CUDA (Colab)</div>
                <div style="color:#94a3b8; font-size:16px; margin-top:4px;">Limpa o ruído (NLM) na imagem inteira sem marcas de emenda</div>
              </div>
              <div style="background:#1c1424; border:1px solid rgba(236,72,153,0.3); border-radius:12px; padding:16px;">
                <div style="color:#f9a8d4; font-weight:700; font-size:17px;">✨ CPU OpenMP (Local)</div>
                <div style="color:#94a3b8; font-size:16px; margin-top:4px;">Aplica brilho óptico (<em>Bloom</em>) nas luzes + vinheta suave</div>
              </div>
            </div>
            <div class="frame" style="height:225px; margin-top:auto;">
              <img src="{img_planetary}" alt="Planetary HD" />
              <span class="caption-tag" style="font-size:14px;">Resultado Final (HD) • NLM na GPU + Bloom na CPU</span>
            </div>
          </div>
        </div>
      </div>
    """, True))

    # ===== 11. PROBLEMAS ENFRENTADOS & SOLUÇÕES (LINGUAGEM CLARA!) =====
    raw_slides.append((f"""
      <div class="kicker">10 • Engenharia na Prática</div>
      <h1>Problemas Enfrentados &amp; Soluções</h1>
      <p class="lead">Quatro desafios reais encontrados durante o desenvolvimento e os testes — resolvidos de forma prática.</p>
      <div class="content">
        <div style="display:flex; flex-direction:column; gap:18px;">
          <div class="card" style="flex-direction:row; align-items:center; gap:26px; padding:24px 32px;">
            <div class="icon-box amber">{ICONS['globe']}</div>
            <div style="flex:0.95;"><h3 style="font-size:22px; color:#fcd34d;">Firewall e Colab sem IP público</h3><p style="font-size:18px;">Não é possível conectar direto no Colab ou na rede da faculdade.</p></div>
            <div style="font-size:28px; color:#475569;">→</div>
            <div style="flex:1.25;"><p style="font-size:19px; color:#e2e8f0;"><strong>Broker na nuvem (Cloudflare):</strong> os dois nós abrem conexões seguras <strong>de saída (porta 443)</strong>, atravessando qualquer firewall.</p></div>
          </div>

          <div class="card" style="flex-direction:row; align-items:center; gap:26px; padding:24px 32px;">
            <div class="icon-box violet">{ICONS['layers']}</div>
            <div style="flex:0.95;"><h3 style="font-size:22px; color:#d8b4fe;">Limite de 1 MB por mensagem em 4K</h3><p style="font-size:18px;">Imagens 4K inteiras estouravam o limite do WebSocket.</p></div>
            <div style="font-size:28px; color:#475569;">→</div>
            <div style="flex:1.25;"><p style="font-size:19px; color:#e2e8f0;"><strong>Divisão em blocos (~25 KB) + JPEG adaptativo:</strong> cada bloco trafega leve e a qualidade ajusta automaticamente para caber com folga.</p></div>
          </div>

          <div class="card" style="flex-direction:row; align-items:center; gap:26px; padding:24px 32px;">
            <div class="icon-box">{ICONS['zap']}</div>
            <div style="flex:0.95;"><h3 style="font-size:22px; color:#7dd3fc;">GPU ociosa e CPU atrasando o final</h3><p style="font-size:18px;">A rede deixava a GPU parada e a CPU segurava o último bloco.</p></div>
            <div style="font-size:28px; color:#475569;">→</div>
            <div style="flex:1.25;"><p style="font-size:19px; color:#e2e8f0;"><strong>Fila contínua na GPU (até 8 blocos) + Resgate automático:</strong> se a GPU terminar antes, ela refaz o bloco pendente da CPU (<em>Backup Especulativo</em>).</p></div>
          </div>

          <div class="card" style="flex-direction:row; align-items:center; gap:26px; padding:24px 32px;">
            <div class="icon-box green">{ICONS['shield']}</div>
            <div style="flex:0.95;"><h3 style="font-size:22px; color:#6ee7b7;">Bloco faltando ao finalizar o quadro</h3><p style="font-size:18px;">O aviso de fim chegava antes de o último bloco desenhar na tela.</p></div>
            <div style="font-size:28px; color:#475569;">→</div>
            <div style="flex:1.25;"><p style="font-size:19px; color:#e2e8f0;"><strong>Sincronização no cliente:</strong> o navegador só monta a imagem final depois de confirmar que todos os <span class="mono">N/N</span> blocos foram desenhados.</p></div>
          </div>
        </div>
      </div>
    """, True))

    # ===== 12. TOLERÂNCIA A FALHAS & MODO OFFLINE =====
    raw_slides.append((f"""
      <div class="kicker green">11 • Resiliência e Disponibilidade</div>
      <h1>Tolerância a Falhas &amp; Modo Offline</h1>
      <p class="lead">O sistema continua funcionando mesmo se a GPU remota cair no meio do render ou se não houver internet.</p>
      <div class="content">
        <div class="grid-2" style="gap:36px;">
          <div class="card accent-green" style="gap:18px;">
            <div style="display:flex; align-items:center; gap:16px;">
              <div class="icon-box green">{ICONS['shield']}</div>
              <h3>Failover Automático em Tempo Real</h3>
            </div>
            <div style="display:flex; flex-direction:column; gap:16px; margin-top:6px;">
              <div style="display:flex; gap:16px; align-items:flex-start;">
                <span class="mono" style="color:#f59e0b; font-weight:800; font-size:20px;">01</span>
                <p style="font-size:19px;"><strong>Detecção imediata:</strong> o Broker percebe na hora se a GPU do Colab desconectar durante a renderização.</p>
              </div>
              <div style="display:flex; gap:16px; align-items:flex-start;">
                <span class="mono" style="color:#38bdf8; font-weight:800; font-size:20px;">02</span>
                <p style="font-size:19px;"><strong>Redistribuição dos blocos:</strong> todos os blocos que estavam na GPU voltam para a fila e um aviso aparece no painel.</p>
              </div>
              <div style="display:flex; gap:16px; align-items:flex-start;">
                <span class="mono" style="color:#10b981; font-weight:800; font-size:20px;">03</span>
                <p style="font-size:19px;"><strong>Continuidade garantida:</strong> a <strong>CPU local (OpenMP)</strong> assume automaticamente os blocos restantes até completar 100% da imagem.</p>
              </div>
            </div>
          </div>

          <div class="card accent-amber" style="gap:18px;">
            <div style="display:flex; align-items:center; gap:16px;">
              <div class="icon-box amber">{ICONS['wifiOff']}</div>
              <h3>Modo Offline (100% Local)</h3>
            </div>
            <p style="font-size:19.5px;">Sem depender de internet ou nuvem, o executável único <strong>GPUR_Studio_Node.exe</strong> oferece três modos em 1 clique:</p>
            <div style="background:#0a0d14; border:1px solid rgba(245,158,11,0.35); border-radius:12px; padding:18px 22px; font-size:17.5px; color:#fcd34d; line-height:1.65;" class="mono">
              [1] Conectar na Cloudflare (Cluster Remoto)<br/>
              [2] Modo Offline Local (http://127.0.0.1:8000)<br/>
              [3] Modo Híbrido (Cloudflare + Offline juntos)
            </div>
            <p style="font-size:19px;">No <strong>Modo Offline</strong>, o navegador abre exatamente a mesma interface (Wireframe 3D, Buckets, NLM e Bloom) comunicando direto via Socket TCP local.</p>
          </div>
        </div>
      </div>
    """, True))

    # ===== 13. BENCHMARKS I — CPU vs GPU EM HD (ATUALIZADO!) =====
    raw_slides.append((f"""
      <div class="kicker">12 • Resultados e Benchmarks (Parte 1)</div>
      <h1>Desempenho em HD: CPU 1 Thread vs. OpenMP vs. GPU CUDA</h1>
      <p class="lead">Medição direta na mesma cena (<strong>Esferas Clássicas • 1280×720 HD • 32 SPP + NLM h = 0.11</strong>).</p>
      <div class="content" style="gap:24px;">
        <div class="grid-3">
          <div class="card accent-green" style="padding:22px 28px; gap:6px;">
            <span style="font-size:15.5px; color:#6ee7b7; font-weight:700; text-transform:uppercase;">OpenMP (16T) vs. CPU 1 Thread</span>
            <div class="mono" style="font-size:56px; font-weight:800; color:#f8fafc;">8,7×</div>
            <span style="font-size:17px; color:#94a3b8;">37,85 s → 4,36 s (apenas CPU local)</span>
          </div>
          <div class="card accent-cyan" style="padding:22px 28px; gap:6px;">
            <span style="font-size:15.5px; color:#7dd3fc; font-weight:700; text-transform:uppercase;">GPU T4 vs. CPU 1 Thread (Motor)</span>
            <div class="mono" style="font-size:56px; font-weight:800; color:#f8fafc;">190×</div>
            <span style="font-size:17px; color:#94a3b8;">37,85 s → 0,20 s (81× mesmo com internet!)</span>
          </div>
          <div class="card accent-violet" style="padding:22px 28px; gap:6px;">
            <span style="font-size:15.5px; color:#d8b4fe; font-weight:700; text-transform:uppercase;">GPU T4 Remota vs. CPU 16T Local</span>
            <div class="mono" style="font-size:56px; font-weight:800; color:#f8fafc;">9,4×</div>
            <span style="font-size:17px; color:#94a3b8;">4,36 s local → 0,47 s ponta a ponta via Cloudflare</span>
          </div>
        </div>

        <div class="card" style="padding:28px 34px; gap:14px;">
          <h3 style="font-size:22px;">Tempo Total por Backend — Cena HD 1280×720 @ 32 SPP + NLM Denoiser</h3>
          <svg viewBox="0 0 1560 280" width="100%" height="265">
            <!-- Row 1: CPU Seq -->
            <text x="0" y="30" fill="#e2e8f0" font-size="18" font-weight="700">CPU Sequencial (1 thread)</text>
            <rect x="0" y="42" width="380" height="38" rx="8" fill="#38bdf8"/>
            <rect x="384" y="42" width="1006" height="38" rx="8" fill="#a855f7"/>
            <text x="16" y="67" fill="#0b0f17" font-size="15.5" font-weight="800">Path Tracing: 10,36 s</text>
            <text x="404" y="67" fill="#f8fafc" font-size="15.5" font-weight="800">NLM Denoiser: 27,39 s</text>
            <text x="1406" y="68" fill="#fca5a5" font-size="21" font-weight="800" font-family="Consolas, monospace">37,85 s</text>

            <!-- Row 2: CPU OpenMP -->
            <text x="0" y="122" fill="#e2e8f0" font-size="18" font-weight="700">CPU OpenMP (16 threads)</text>
            <rect x="0" y="134" width="52" height="38" rx="6" fill="#38bdf8"/>
            <rect x="55" y="134" width="112" height="38" rx="8" fill="#a855f7"/>
            <text x="184" y="160" fill="#fcd34d" font-size="18" font-weight="700">RT: 1,25 s  +  NLM: 3,02 s  →  4,36 s total  (8,7× mais rápido que 1 thread)</text>

            <!-- Row 3: GPU CUDA T4 -->
            <text x="0" y="214" fill="#e2e8f0" font-size="18" font-weight="700">GPU CUDA T4 (Google Colab via Cloudflare Edge)</text>
            <rect x="0" y="226" width="12" height="38" rx="4" fill="#38bdf8"/>
            <rect x="14" y="226" width="12" height="38" rx="4" fill="#10b981"/>
            <text x="42" y="252" fill="#6ee7b7" font-size="19" font-weight="800">Motor GPU: 0,20 s (RT 39 ms + NLM 59 ms + JPEG)  |  Com Rede WAN: 0,47 s total  (81× vs 1T • 9,4× vs 16T)</text>
          </svg>
        </div>
      </div>
    """, True))

    # ===== 14. BENCHMARKS II — ESCALONAMENTO DISTRIBUÍDO (GPU vs GPU+CPU) =====
    raw_slides.append((f"""
      <div class="kicker amber">13 • Resultados e Benchmarks (Parte 2)</div>
      <h1>Ganho Real do Escalonamento Distribuído (GPU + CPU)</h1>
      <p class="lead">Comparativo antes vs. depois das otimizações de fila contínua e resgate especulativo em <strong>720p, 1080p e 4K</strong>.</p>
      <div class="content" style="gap:24px;">
        <div class="grid-2" style="gap:32px;">
          <!-- Chart 1: Before vs After Optimization -->
          <div class="card accent-cyan" style="padding:26px 30px; gap:14px;">
            <h3 style="font-size:22px;">Impacto das Otimizações de Rede e Escalonamento</h3>
            <p style="font-size:17.5px;">Mesma cena e mesmos nós (Colab T4 + PC Local 16T), medidos ao vivo:</p>
            <svg viewBox="0 0 740 310" width="100%" height="300">
              <!-- Scenario A: 720p 32SPP 36 buckets -->
              <text x="0" y="26" fill="#e2e8f0" font-size="16.5" font-weight="700">720p @ 32 SPP (36 blocos • 6×6)</text>
              <rect x="0" y="38" width="540" height="30" rx="6" fill="#475569"/>
              <text x="12" y="59" fill="#f8fafc" font-size="14.5" font-weight="700">Antes (2 slots, sem proteção): 1.819 ms</text>
              <rect x="0" y="76" width="121" height="30" rx="6" fill="#10b981"/>
              <text x="132" y="97" fill="#6ee7b7" font-size="15.5" font-weight="800">Depois (GPU+CPU): 407 ms  (4,5× mais rápido!)</text>

              <!-- Scenario B: 1080p 512SPP 12 buckets -->
              <text x="0" y="152" fill="#e2e8f0" font-size="16.5" font-weight="700">1080p @ 512 SPP (12 blocos • 4×3)</text>
              <rect x="0" y="164" width="640" height="30" rx="6" fill="#ef4444" fill-opacity="0.72"/>
              <text x="12" y="185" fill="#fff" font-size="14.5" font-weight="700">Antes (CPU travou o último bloco): 4.358 ms</text>
              <rect x="0" y="202" width="205" height="30" rx="6" fill="#38bdf8"/>
              <text x="218" y="223" fill="#7dd3fc" font-size="15.5" font-weight="800">Depois (Backup Especulativo): 1.396 ms  (3,1×!)</text>

              <rect x="0" y="256" width="740" height="46" rx="10" fill="#121722" stroke="rgba(56,189,248,0.25)"/>
              <text x="370" y="285" fill="#cbd5e1" font-size="15.5" text-anchor="middle">Eliminar espera de rede + efeito retardatário reduziu o tempo em até <tspan fill="#6ee7b7" font-weight="800">78%</tspan>.</text>
            </svg>
          </div>

          <!-- Chart 2: GPU-only vs GPU+CPU across resolutions -->
          <div class="card accent-green" style="padding:26px 30px; gap:14px;">
            <h3 style="font-size:22px;">GPU Sozinha vs. GPU + CPU Cooperando</h3>
            <p style="font-size:17.5px;">Com a GPU saturada no centro e a CPU nos cantos leves, <strong>os dois juntos vencem</strong>:</p>
            <svg viewBox="0 0 740 310" width="100%" height="300">
              <!-- 720p -->
              <text x="0" y="24" fill="#e2e8f0" font-size="16" font-weight="700">720p • 32 SPP (36 blocos)</text>
              <rect x="0" y="34" width="160" height="24" rx="5" fill="#38bdf8"/>
              <text x="170" y="51" fill="#7dd3fc" font-size="14.5" font-weight="700">Só GPU: 467 ms</text>
              <rect x="0" y="64" width="139" height="24" rx="5" fill="#10b981"/>
              <text x="149" y="81" fill="#6ee7b7" font-size="14.5" font-weight="800">GPU+CPU: 407 ms (-12,8% • CPU 1/36)</text>

              <!-- 1080p -->
              <text x="0" y="122" fill="#e2e8f0" font-size="16" font-weight="700">1080p • 512 SPP (12 blocos)</text>
              <rect x="0" y="132" width="330" height="24" rx="5" fill="#38bdf8"/>
              <text x="340" y="149" fill="#7dd3fc" font-size="14.5" font-weight="700">Só GPU: 1.535 ms</text>
              <rect x="0" y="162" width="300" height="24" rx="5" fill="#10b981"/>
              <text x="310" y="179" fill="#6ee7b7" font-size="14.5" font-weight="800">GPU+CPU: 1.396 ms (-9,1% • Resgate ativo)</text>

              <!-- 4K UHD -->
              <text x="0" y="220" fill="#e2e8f0" font-size="16" font-weight="700">4K UHD (3840×2160) • 256 SPP (36 blocos)</text>
              <rect x="0" y="230" width="540" height="26" rx="5" fill="#38bdf8"/>
              <text x="550" y="248" fill="#7dd3fc" font-size="14.5" font-weight="700">Só GPU: 3,04 s</text>
              <rect x="0" y="262" width="494" height="26" rx="5" fill="#10b981"/>
              <text x="504" y="280" fill="#6ee7b7" font-size="14.5" font-weight="800">GPU+CPU: 2,79 s (-8,5% • CPU 1/36)</text>
            </svg>
          </div>
        </div>
      </div>
    """, True))

    # ===== 15. CONCLUSÃO & QR CODES =====
    raw_slides.append((f"""
      <div class="kicker">14 • Conclusão &amp; Acesso</div>
      <h1>Conclusão e Repositório do Projeto</h1>
      <p class="lead">Um cluster heterogêneo funcional, acessível pelo navegador e pronto para demonstrar ao vivo.</p>
      <div class="content">
        <div class="grid-2" style="gap:44px; align-items:center;">
          <div style="display:flex; flex-direction:column; gap:18px;">
            <div class="card accent-cyan" style="padding:26px 30px;">
              <h3 style="font-size:24px; color:#7dd3fc;">Principais Entregas</h3>
              <ul class="bullet-list" style="margin-top:6px;">
                <li><strong>4 tecnologias obrigatórias integradas:</strong> CUDA, OpenMP, Sockets TCP binários e Threads em código C++17 próprio.</li>
                <li><strong>Aceleração comprovada em HD e 4K:</strong> até <strong>190×</strong> no motor (<strong>81×</strong> com rede WAN) e cooperação GPU + CPU superando GPU sozinha.</li>
                <li><strong>Resiliência real:</strong> failover automático em queda de nó GPU e <strong>Modo Offline</strong> completo via executável único (<span class="mono">GPUR_Studio_Node.exe</span>).</li>
                <li><strong>Acesso aberto:</strong> interface Web publicada 24/7 na Cloudflare Edge e código-fonte completo no GitHub.</li>
              </ul>
            </div>
            <div style="display:flex; align-items:center; gap:18px; padding:18px 24px; border-radius:14px; background:rgba(245,158,11,0.08); border:1px solid rgba(245,158,11,0.28);">
              <div class="icon-box amber">{ICONS['sparkles']}</div>
              <div>
                <div style="font-size:21px; font-weight:700; color:#f8fafc;">Obrigado! Vamos à demonstração ao vivo.</div>
                <div style="font-size:17px; color:#94a3b8; margin-top:2px;">Aponte a câmera para acessar o painel ou o código-fonte.</div>
              </div>
            </div>
          </div>

          <div style="display:grid; grid-template-columns:1fr 1fr; gap:26px;">
            <div class="card accent-cyan" style="align-items:center; text-align:center; padding:30px 24px; gap:18px;">
              <div style="display:flex; align-items:center; gap:10px; color:#7dd3fc; font-weight:700; font-size:19px;">
                <span style="width:24px;height:24px;display:inline-flex;">{ICONS['globe']}</span>
                Dashboard Web
              </div>
              <div style="background:#ffffff; padding:16px; border-radius:16px; width:270px; height:270px; display:grid; place-items:center; box-shadow:0 12px 30px rgba(0,0,0,0.4);">
                <img src="{qr_dash}" alt="QR Code Dashboard" style="width:100%; height:100%; display:block;" />
              </div>
              <div class="mono" style="font-size:14.5px; color:#cbd5e1; word-break:break-all; line-height:1.4;">
                gpu-render-cluster<br/>.arkfx.workers.dev
              </div>
            </div>

            <div class="card accent-violet" style="align-items:center; text-align:center; padding:30px 24px; gap:18px;">
              <div style="display:flex; align-items:center; gap:10px; color:#d8b4fe; font-weight:700; font-size:19px;">
                <span style="width:24px;height:24px;display:inline-flex;">{ICONS['github']}</span>
                Código no GitHub
              </div>
              <div style="background:#ffffff; padding:16px; border-radius:16px; width:270px; height:270px; display:grid; place-items:center; box-shadow:0 12px 30px rgba(0,0,0,0.4);">
                <img src="{qr_git}" alt="QR Code GitHub" style="width:100%; height:100%; display:block;" />
              </div>
              <div class="mono" style="font-size:14.5px; color:#cbd5e1; word-break:break-all; line-height:1.4;">
                github.com/arkfx/<br/>gpu-render-cluster
              </div>
            </div>
          </div>
        </div>
      </div>
    """, True))

    total = len(raw_slides)
    return [wrap_slide(html, i + 1, total, show_footer=sf) for i, (html, sf) in enumerate(raw_slides)]


def main() -> None:
    browser = find_browser()
    OUT_PNG_DIR.mkdir(parents=True, exist_ok=True)
    tmp_html_dir = SLIDES_DIR / "_tmp_html"
    tmp_html_dir.mkdir(parents=True, exist_ok=True)

    # Clean stale PNGs if slide count changed
    for old in OUT_PNG_DIR.glob("slide_*.png"):
        old.unlink()

    slides = build_slides_html()
    png_paths: list[Path] = []
    for i, html in enumerate(slides, start=1):
        html_path = tmp_html_dir / f"slide_{i:02d}.html"
        png_path = OUT_PNG_DIR / f"slide_{i:02d}.png"
        html_path.write_text(html, encoding="utf-8")

        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--force-device-scale-factor=1",
            "--window-size=1920,1080",
            f"--screenshot={png_path}",
            html_path.as_uri(),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if res.returncode != 0 or not png_path.is_file():
            raise RuntimeError(f"Failed rendering slide {i}: {res.stderr}")
        with Image.open(png_path) as im:
            if im.size != (1920, 1080):
                im.resize((1920, 1080), Image.Resampling.LANCZOS).save(png_path)
        png_paths.append(png_path)
        print(f"[Slides] Rendered {png_path.name} (1920x1080)", flush=True)

    # Compile pre-rendered raster images into crisp 16:9 PDF
    page_w, page_h = 960.0, 540.0
    c = rl_canvas.Canvas(str(OUT_PDF), pagesize=(page_w, page_h))
    c.setTitle("GPUR Studio — Sistemas Distribuídos")
    c.setAuthor("Felipe Leal")
    for p in png_paths:
        c.drawImage(str(p), 0, 0, width=page_w, height=page_h, preserveAspectRatio=False)
        c.showPage()
    c.save()
    size_mb = OUT_PDF.stat().st_size / (1024 * 1024)
    print(f"[Slides] Built PDF: {OUT_PDF} ({len(png_paths)} slides, {size_mb:.2f} MB)", flush=True)


if __name__ == "__main__":
    main()
