# GPUR Studio — Cluster Distribuído de Path Tracing 3D & NLM Denoising

Plataforma distribuída de renderização fotorrealista (**Path Tracing 3D** até **4K UHD / 2048 SPP / 24 Bounces**), remoção de ruído em GPU (**Non-Local Means — NLM Denoising**) e pós-processamento paralelo em CPU (**Bloom Cinematográfico + Vinheta**), desenvolvida para a disciplina de **Sistemas Distribuídos**.

- **Dashboard Web ao vivo (Cloudflare Edge):** https://gpu-render-cluster.arkfx.workers.dev
- **Slides da Apresentação (PDF):** [`slides/Apresentacao_Sistemas_Distribuidos.pdf`](slides/Apresentacao_Sistemas_Distribuidos.pdf)
- **Notebook GPU (Google Colab T4):** [`colab/apresentacao_colab.ipynb`](colab/apresentacao_colab.ipynb)

---

## Principais Recursos
- **Wireframe 3D Interativo (estilo Cinema 4D):** 6 cenas 3D (*Cornell Box*, *Esferas Clássicas*, *Estúdio Neon*, *Sistema Planetário*, *Galeria de Vidro & Espelhos*, *Pirâmide de Materiais*) com Gizmo X/Y/Z e limites de câmera por cena (sem clipping).
- **Team Render por Buckets (Work-Stealing Distribuído):** divide a imagem em `4` a `36` buckets espirais (do centro para fora); GPU CUDA e CPU OpenMP puxam blocos da fila em paralelo com *double-buffered prefetch* (2 buckets em voo na GPU) e progresso ao vivo estilo Cinema 4D.
- **Pós-Processamento Heterogêneo Paralelo (Estágio 2):** executa **NLM Denoising na GPU CUDA** (`cuda_shared` com *Shared Memory Tiling*, `MAE = 0`) simultaneamente ao **Bloom Cinematográfico na CPU OpenMP** (`OP_POSTFX_BLOOM`).
- **Modo Corrida (*Race*):** dispara `CPU Local (OpenMP)` vs. `Google Colab Remoto (CUDA T4)` lado a lado com revelação instantânea do vencedor e slider interativo **Antes / Depois**.
- **Tolerância a Falhas + Plano B Offline:** failover automático em tempo real quando a GPU desconecta durante a renderização (re-enfileirando buckets para o nó CPU sobrevivente) + modo `--offline-ui` local sobre Socket TCP.

---

## Tecnologias da Disciplina Aplicadas
| Tecnologia | Implementação |
| :--- | :--- |
| **CUDA Graphics** | [`engine/src/pipeline_cuda.cu`](engine/src/pipeline_cuda.cu) — Kernels 2D (`16×16`) de Path Tracing + NLM (Memória Global e Shared Memory Tiling), 100% encadeados na VRAM |
| **OpenMP** | [`engine/src/pipeline_cpu.cpp`](engine/src/pipeline_cpu.cpp) — Paralelismo multi-core (`schedule(dynamic)`), baseline CPU e filtro Bloom Cinematográfico |
| **Sockets TCP + Threads** | [`engine/src/tcp_server.cpp`](engine/src/tcp_server.cpp) e [`engine/include/protocol.h`](engine/include/protocol.h) — Servidor TCP nativo (Winsock2/POSIX), protocolo binário `GPUR v1` (88 bytes) e threads concorrentes |
| **Edge / Orquestração** | [`worker/src/broker.ts`](worker/src/broker.ts) — Cloudflare Worker + Durable Object (WebSocket Hibernation API + histórico SQLite + Auth SHA-256 timing-safe) |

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
├── agent/                   # Ponte WebSocket (WSS 443) <-> Socket TCP local + Plano B Offline
│   ├── tcp_client.py
│   ├── node_agent.py
│   ├── standalone_launcher.py   # Launcher tudo-em-um (Online + Offline + Híbrido)
│   ├── build_standalone_exe.py  # Empacota GPUR_Studio_Node.exe (PyInstaller --onefile)
│   └── test_e2e_cluster.py
├── worker/                  # Cloudflare Worker + Durable Object (SQLite) + Dashboard Web
│   ├── wrangler.jsonc
│   ├── src/                 # index.ts, broker.ts
│   └── public/              # index.html, styles.css, viewport3d.js, app.js
├── colab/
│   └── apresentacao_colab.ipynb
└── slides/
    ├── Apresentacao_Sistemas_Distribuidos.pdf
    ├── build_slides.py
    └── assets/
```

---

## Como Executar

### 1. Motor C++ Local (Windows / Linux)
```powershell
cd engine
.\build_windows.bat
.\engine_cpu.exe --self-test
.\engine_cpu.exe --port 9000
```
*(No Linux/Colab com GPU NVIDIA: `make -C engine cuda ARCH=sm_75 && ./engine/engine_cuda --self-test`)*

### 2. Cloudflare Worker + Durable Object
```powershell
cd worker
npm install
npm run cf-typegen
npx wrangler login
npx wrangler secret put NODE_AUTH_TOKEN
npx wrangler deploy
```

### 3. Executável Tudo-em-Um (Windows — 1 clique, sem precisar instalar Python)
Para gerar o executável único [`GPUR_Studio_Node.exe`](agent/build_standalone_exe.py) contendo `engine_cpu.exe` + ponte Cloudflare + interface Web Offline:
```powershell
pip install -r agent/requirements.txt pyinstaller
python agent/build_standalone_exe.py
.\dist\GPUR_Studio_Node.exe
```
Ao abrir o `GPUR_Studio_Node.exe`, um menu interativo permite escolher:
1. **Conectar na Cloudflare** (Cluster Remoto + GPU Colab);
2. **Modo Offline Local** (Plano B — 100% sem internet em `http://127.0.0.1:8000`);
3. **Modo Híbrido** (Cloudflare + Painel Offline rodando simultaneamente);
4. **Autoteste C++/OpenMP** (`--self-test`).

*(Alternativamente, via Python direto: `python agent/node_agent.py --worker-url wss://gpu-render-cluster.<subdominio>.workers.dev/ws/node --token <SEU_NODE_AUTH_TOKEN>` ou `python agent/node_agent.py --offline-ui`.)*

### 4. Conectar o Nó GPU no Google Colab
Abra [`colab/apresentacao_colab.ipynb`](colab/apresentacao_colab.ipynb) com runtime **GPU T4**, cole seu `NODE_AUTH_TOKEN` na **Célula 1** e execute (a célula baixa o código, compila `engine_cuda`, inicia o servidor TCP e conecta automaticamente ao cluster).
