# GPUR Studio — Cluster Distribuído de Path Tracing 3D & NLM Denoising

Plataforma distribuída de renderização fotorrealista (**Path Tracing 3D** até **4K UHD / 2048 SPP / 24 Bounces**), remoção de ruído em GPU (**Non-Local Means — NLM Denoising**, padrão calibrado `Patch=2, Busca=6, h=0.11`) e pós-processamento paralelo em CPU (**Bloom Cinematográfico + Vinheta**), desenvolvida para a disciplina de **Sistemas Distribuídos**.

- **Dashboard Web ao vivo (Cloudflare Edge):** https://gpu-render-cluster.arkfx.workers.dev
- **Resultados e Benchmarks Completos:** [`resultados.md`](resultados.md)
- **Slides da Apresentação (15 slides em PDF):** [`slides/Apresentacao_Sistemas_Distribuidos.pdf`](slides/Apresentacao_Sistemas_Distribuidos.pdf)
- **Notebook GPU (Google Colab T4):** [`colab/apresentacao_colab.ipynb`](colab/apresentacao_colab.ipynb)

---

## Principais Recursos
- **Wireframe 3D Interativo (estilo Cinema 4D):** 6 cenas 3D (*Cornell Box*, *Esferas Clássicas*, *Estúdio Neon*, *Sistema Planetário*, *Galeria de Vidro & Espelhos*, *Pirâmide de Materiais*) com Gizmo X/Y/Z e limites de câmera por cena (sem clipping).
- **Team Render por Buckets (Escalonamento Heterogêneo + Backup Especulativo):** divide a imagem em `4` a `36` blocos; a GPU CUDA puxa blocos pesados do centro em fila contínua (até 8 blocos em voo), a CPU OpenMP puxa blocos leves dos cantos e, caso a GPU zere a fila antes, resgata especulativamente blocos pendentes da CPU (eliminando latência de cauda).
- **Pós-Processamento Heterogêneo Paralelo (Estágio 2):** executa **NLM Denoising na GPU CUDA** (`cuda_shared` com *Shared Memory*, `MAE = 0`) simultaneamente ao **Bloom Cinematográfico na CPU OpenMP** (`OP_POSTFX_BLOOM`).
- **Modo Corrida (*Race*):** dispara `CPU Local (OpenMP)` vs. `Google Colab Remoto (CUDA T4)` lado a lado com revelação instantânea do vencedor e slider interativo **Antes / Depois**.
- **Tolerância a Falhas + Modo Offline:** failover automático em tempo real se a GPU desconectar durante a renderização + **Modo Offline** 100% local sobre Socket TCP.

---

## Resumo dos Resultados
- **HD `1280×720 @ 32 SPP + NLM`:** CPU 1 thread `37,85 s` → CPU OpenMP 16T `4,36 s` (**8,7×**) → GPU Colab T4 `0,20 s` no motor (**190×**) / `0,47 s` ponta a ponta via Cloudflare (**81× vs 1T • 9,4× vs 16T**).
- **Cooperação GPU + CPU (Team Render):** **-12,8%** em 720p (`407 ms` vs `467 ms`), **-9,1%** em 1080p (`1.396 ms` vs `1.535 ms` com *Backup Especulativo*) e **-8,5%** em 4K UHD (`2,79 s` vs `3,04 s`).

Veja todas as tabelas, gráficos comparativos e imagens Antes/Depois em **[`resultados.md`](resultados.md)**.

---

## Tecnologias da Disciplina Aplicadas
| Tecnologia | Implementação |
| :--- | :--- |
| **CUDA Graphics** | [`engine/src/pipeline_cuda.cu`](engine/src/pipeline_cuda.cu) — Kernels 2D (`16×16`) de Path Tracing + NLM (Memória Global e Shared Memory), 100% encadeados na VRAM |
| **OpenMP** | [`engine/src/pipeline_cpu.cpp`](engine/src/pipeline_cpu.cpp) — Paralelismo multi-core (`schedule(dynamic)`), baseline CPU e filtro Bloom Cinematográfico |
| **Sockets TCP + Threads** | [`engine/src/tcp_server.cpp`](engine/src/tcp_server.cpp) e [`engine/include/protocol.h`](engine/include/protocol.h) — Servidor TCP nativo (Winsock2/POSIX), protocolo binário `GPUR v1` (88 bytes) e threads concorrentes |
| **Edge / Orquestração** | [`worker/src/broker.ts`](worker/src/broker.ts) — Cloudflare Worker + Durable Object (WebSockets, fila distribuída, histórico SQLite e autenticação SHA-256) |

---

## Estrutura do Repositório

```text
gpu-render-cluster/
├── engine/                  # Motor C++17 / OpenMP / CUDA + Servidor Socket TCP nativo
│   ├── include/             # protocol.h, math_scene.h (6 cenas + PCG32), pipeline.h
│   ├── src/                 # pipeline_cpu.cpp, pipeline_cuda.cu, tcp_server.cpp
│   ├── third_party/         # stb_image.h, stb_image_write.h
│   ├── Makefile             # make cpu | make cuda ARCH=sm_75
│   └── build_windows.bat    # Build standalone Windows (MinGW g++ + OpenMP + Winsock2)
├── agent/                   # Ponte WebSocket (WSS 443) <-> Socket TCP local + Modo Offline
│   ├── tcp_client.py
│   ├── node_agent.py
│   ├── standalone_launcher.py   # Launcher tudo-em-um (Cloudflare + Offline + Híbrido)
│   ├── build_standalone_exe.py  # Empacota GPUR_Studio_Node.exe (PyInstaller --onefile)
│   └── test_e2e_cluster.py
├── worker/                  # Cloudflare Worker + Durable Object (SQLite) + Dashboard Web
│   ├── wrangler.jsonc
│   ├── src/                 # index.ts, broker.ts
│   └── public/              # index.html, styles.css, viewport3d.js, app.js
├── colab/
│   └── apresentacao_colab.ipynb
├── slides/
│   ├── Apresentacao_Sistemas_Distribuidos.pdf
│   ├── build_slides.py
│   └── assets/
└── resultados.md            # Benchmarks completos (CPU 1T vs OpenMP vs CUDA vs GPU+CPU)
```

---

## Como Executar

> Cada bloco abaixo é **independente** — escolha apenas o cenário que você quer rodar. O dashboard oficial já está hospedado em **https://gpu-render-cluster.arkfx.workers.dev** (você não precisa fazer deploy do Worker para usar o sistema).

### Opção A — Executável Tudo-em-Um no Windows (Recomendado)
*Independente: já embute o motor C++ (`engine_cpu.exe`), a ponte Cloudflare e o site do Modo Offline em um único `.exe` — na máquina final não precisa instalar Python nem compilador.*

Se você ainda não tem o `.exe` pronto, gere-o uma única vez em uma máquina com MinGW (`g++`) e Python:
```powershell
cd engine && .\build_windows.bat && cd ..
pip install -r agent/requirements.txt pyinstaller
python agent/build_standalone_exe.py
```
*(Opcional: passe `--embed-token` para embutir o `NODE_AUTH_TOKEN` de `worker/.dev.vars` dentro do binário local.)*

Depois, basta abrir **`dist\GPUR_Studio_Node.exe`** e escolher no menu:
- **`[1]` Conectar na Cloudflare** — registra a CPU local no cluster online;
- **`[2]` Modo Offline Local** — abre a interface completa em `http://127.0.0.1:8000` (100% sem internet);
- **`[3]` Modo Híbrido** — conecta na Cloudflare e mantém o Modo Offline pronto simultaneamente;
- **`[4]` Autoteste C++/OpenMP** — executa o `--self-test` do motor.

---

### Opção B — Execução Manual (Desenvolvimento / Linux / Sem gerar `.exe`)
*Alternativa à Opção A caso queira rodar o motor C++ e o agente Python separadamente em dois terminais.*

**Terminal 1 — Compilar e iniciar o motor C++ (Socket TCP `:9000`):**
```powershell
# Windows (MinGW g++ com OpenMP):
cd engine
.\build_windows.bat
.\engine_cpu.exe --port 9000
```
*(No Linux com GPU NVIDIA: `make -C engine cuda ARCH=sm_75 && ./engine/engine_cuda --port 9000`)*

**Terminal 2 — Iniciar o agente Python (escolha Online OU Offline):**
```powershell
pip install -r agent/requirements.txt

# Para conectar ao cluster na Cloudflare:
python agent/node_agent.py `
  --worker-url wss://gpu-render-cluster.arkfx.workers.dev/ws/node `
  --token <SEU_NODE_AUTH_TOKEN>

# OU para rodar 100% local (Modo Offline em http://127.0.0.1:8000):
python agent/node_agent.py --offline-ui --http-port 8000 --engine-port 9000
```

---

### Nó GPU Remoto — Google Colab (Tesla T4)
*Independente das opções acima: pode ser usado sozinho ou em conjunto com o nó CPU local.*

1. Abra [`colab/apresentacao_colab.ipynb`](colab/apresentacao_colab.ipynb) no Google Colab com ambiente **GPU T4**.
2. Cole seu `NODE_AUTH_TOKEN` na **Célula 1** e clique em executar.
3. A célula baixa o código-fonte, compila `engine_cuda`, inicia o servidor TCP local e conecta a GPU automaticamente ao dashboard.

---

### (Opcional) Hospedar sua Própria Instância na Cloudflare
*Necessário apenas se você quiser publicar seu próprio Worker/URL em outra conta Cloudflare.*
```powershell
cd worker
npm install
npm run cf-typegen
npx wrangler login
npx wrangler secret put NODE_AUTH_TOKEN
npx wrangler deploy
```
