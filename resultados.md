# Resultados e Benchmarks — GPUR Studio

Este documento reúne todas as medições experimentais coletadas no cluster distribuído **GPUR Studio**, comparando **CPU Sequencial (1 thread)**, **CPU OpenMP (16 threads)**, **GPU NVIDIA CUDA (Google Colab T4)** e a **execução cooperativa heterogênea (GPU + CPU trabalhando juntas)** pela Cloudflare Edge.

---

## 1. Ambiente de Testes

| Componente | Especificação | Papel no Cluster |
| :--- | :--- | :--- |
| **Nó GPU Remoto** | Google Colab — **NVIDIA Tesla T4** (`sm_75`, 2.560 núcleos CUDA, 16 GB GDDR6, `nvcc 13.0`) | Path Tracing 3D (blocos centrais pesados) + NLM Denoising em CUDA |
| **Nó CPU Local** | PC Windows — **CPU Multi-Core 16 threads OpenMP** (`g++ 13.2.0 -O3 -fopenmp`, `GPUR_Studio_Node.exe`) | Baseline CPU (1T e 16T), blocos leves de canto, Bloom OpenMP paralelo e nó de failover |
| **Broker / Edge** | **Cloudflare Worker + Durable Object** (`ClusterBrokerDO` + SQLite) | Orquestração da fila de buckets, Backup Especulativo, failover e autenticação SHA-256 |
| **Rede** | Internet residencial ↔ Cloudflare Edge ↔ Google Colab (`WSS 443`, RTT típico ~120–160 ms) | Transporte de parâmetros (~200 B) e JPEGs renderizados (~25 KB/bucket) |

### Validação Numérica (Consistência CPU vs. GPU)
Antes de medir desempenho, o motor foi validado com o gerador pseudoaleatório determinístico **`PCG32`** compartilhado entre CPU e GPU:
- **Erro Médio Absoluto (`MAE`) CPU Sequencial vs. CPU OpenMP:** `0.000000` (Path Tracing e NLM).
- **Erro Médio Absoluto (`MAE`) CUDA Memória Global vs. CUDA Shared Memory:** `0.000000`.
- **Self-test de validação no Colab T4:** `CPU_SEQ 113,9 ms` → `CUDA_SHM 0,79 ms` (**144× de aceleração** no kernel de teste).

---

## 2. Benchmark I — CPU 1 Thread vs. CPU OpenMP (16T) vs. GPU CUDA T4 (HD 1280×720)

Comparação direta na mesma cena (**Esferas Clássicas**, `1280×720 HD`, `32 SPP`, `8 bounces`, `NLM Patch=2, Busca=6, h=0.11`):

| Backend | Path Tracing | NLM Denoiser | PCIe (H2D+D2H) | Tempo no Motor (Compute) | Tempo Ponta a Ponta (c/ WAN) | Speedup vs. CPU 1T | Speedup vs. CPU 16T |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **CPU Sequencial (1 thread)** | `10.362,4 ms` | `27.391,5 ms` | — | **`37.851,0 ms` (37,85 s)** | `37,85 s` (local) | `1,0×` | — |
| **CPU OpenMP (16 threads)** | `1.250,7 ms` | `3.018,4 ms` | — | **`4.362,2 ms` (4,36 s)** | `4,36 s` (local) | **`8,7×`** | `1,0×` |
| **GPU CUDA T4 (Memória Global)** | `21,8 ms` | `44,7 ms` | `7,2 ms` | **`201,7 ms` (0,20 s)** | `509,0 ms` (`0,51 s`) | `188×` (motor) / `74×` (WAN) | `21,6×` (motor) / `8,6×` (WAN) |
| **GPU CUDA T4 (Shared Memory)** | `39,1 ms` | `58,6 ms` | `6,8 ms` | **`198,6 ms` (0,20 s)** | **`466,0 ms` (`0,47 s`)** | **`190×` (motor) / `81×` (WAN)** | **`22,0×` (motor) / `9,4×` (WAN)** |

> **Observação:** mesmo somando toda a latência da internet até o Google Colab via Cloudflare Edge (`~267 ms` de transporte), a GPU remota ainda conclui o frame HD completo em **0,47 s** — **9,4× mais rápido** que uma CPU desktop de 16 threads rodando localmente e **81× mais rápido** que execução sequencial em 1 thread.

---

## 3. Benchmark II — Corrida ao Vivo via Cloudflare e Cenas HD de Alta Densidade

### Corrida ao Vivo (*Race Mode* — `Cornell Box`, `640×360 @ 48 SPP + NLM`)
Ambos os nós conectados simultaneamente ao Cloudflare Worker:

| Nó | Path Tracing | NLM Denoiser | Compute Total | Tempo Total (c/ Cloudflare WAN) | Ganho |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **PC Local — CPU OpenMP (16 threads)** | `833 ms` | `847 ms` | `1.680 ms` | `2.247 ms` (`2,25 s`) | `1,0×` |
| **Google Colab — NVIDIA Tesla T4 (CUDA Shared)** | — | — | **`50,3 ms`** | **`457 ms` (`0,46 s`)** | **`33,4×` compute / `4,92×` ponta a ponta** |

### Renders HD (`1280×720`) de Alta Qualidade na Tesla T4 via Cloudflare (`NLM h = 0.11`)

| Cena | Configuração | Path Tracing (GPU) | NLM (GPU) | Tempo Total (c/ WAN) |
| :--- | :--- | :---: | :---: | :---: |
| **Sistema Planetário** | `1280×720 • 128 SPP • 10 bounces` | `17,8 ms` | `36,0 ms` | **`297 ms` (0,30 s)** |
| **Estúdio Neon** | `1280×720 • 128 SPP • 10 bounces` | `153,7 ms` | `71,9 ms` | **`518 ms` (0,52 s)** |
| **Galeria de Vidro & Espelhos** | `1280×720 • 128 SPP • 10 bounces` | `69,3 ms` | `38,6 ms` | **`526 ms` (0,53 s)** |
| **Esferas Clássicas (Alta Densidade)** | `1280×720 • 256 SPP • 10 bounces` | `344,7 ms` | `36,1 ms` | **`771 ms` (0,77 s)** |

---

## 4. Benchmark III — GPU Sozinha vs. GPU + CPU Trabalhando Juntas (Team Render por Buckets)

Inicialmente, o escalonamento distribuído sofria de dois gargalos clássicos de Sistemas Distribuídos:
1. **Subutilização da GPU por latência de rede (*Pipeline Starvation*):** mantendo apenas 2 blocos em voo sobre ~140 ms de RTT, a T4 ficava ociosa esperando o próximo bloco.
2. **Efeito Retardatário (*Straggler / Tail Latency*):** quando a CPU puxava um bloco perto do fim da fila, a GPU já havia terminado o restante e ficava parada esperando a CPU concluir o último bloco.

### Otimizações Aplicadas (`worker/src/broker.ts` e `agent/node_agent.py`)
- **Fila Contínua na GPU (`slots = 3..8`):** mantém múltiplos blocos em voo simultaneamente na GPU e libera o semáforo TCP antes do upload WebSocket, saturando a T4 mesmo sobre WAN.
- **Escalonamento Heterogêneo (*Back-of-Queue* + *Tail-Cut Guard*):** a fila é ordenada do centro (vidro/metal pesados) para as bordas (céu/chão leves). A GPU puxa do início (`shift`), enquanto a CPU puxa blocos leves dos cantos (`pop`) e para de puxar novos blocos assim que o tempo restante estimado da GPU fica menor que 1 bloco de CPU.
- **Backup Especulativo (estilo MapReduce):** se a fila zerar enquanto a CPU ainda processa um bloco, a GPU ociosa executa uma cópia especulativa desse bloco; quem terminar primeiro encerra o estágio imediatamente.

### Resultados Medidos ao Vivo (`Colab T4` + `PC Local 16T`)

| Cenário (`Esferas Clássicas`) | Antes das Otimizações | Só GPU (otimizado) | **GPU + CPU (otimizado)** | Ganho vs. Antes | Ganho GPU+CPU vs. Só GPU | Divisão Real de Trabalho |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **720p @ 32 SPP** (`6×6`, 36 buckets) | `1.819 ms` | `467 ms` | **`407 ms`** | **`4,5×` (-77,6%)** | **`-12,8%`** | CPU `1/36` (canto) + GPU `35/36` |
| **1080p @ 512 SPP** (`4×3`, 12 buckets) | `4.358 ms` | `1.535 ms` | **`1.396 ms`** | **`3,1×` (-68,0%)** | **`-9,1%`** | *Backup Especulativo* (`specWins = 1`) zerou a cauda |
| **4K UHD @ 256 SPP** (`6×6`, 36 buckets) | — | `3.044 ms` (`3,04 s`) | **`2.786 ms` (`2,79 s`)** | — | **`-8,5%`** | CPU `1/36` (canto) + GPU `35/36` |

### Estágio 2 — Pós-Processamento Heterogêneo em Paralelo
Ao final dos buckets, o Broker dispara simultaneamente os dois filtros em nós diferentes:
- **GPU CUDA (Colab):** aplica **NLM Denoising** global na imagem costurada (`~4,6 ms` a `58,6 ms` em HD).
- **CPU OpenMP (PC Local):** aplica **Bloom Cinematográfico + Vinheta** (`~41,4 ms` em HD) **ao mesmo tempo**, sem somar o tempo de processamento da CPU ao da GPU.

---

## 5. Calibração do Filtro NLM Denoising (*Sweet Spot*)

Testes em HD (`1280×720`) demonstraram o equilíbrio entre remoção de ruído Monte Carlo e preservação de nitidez nas bordas/reflexos:

| Configuração (`Patch`, `Busca`, `h`) | Tempo NLM na T4 (`720p`) | Resultado Visual |
| :--- | :---: | :--- |
| `Patch=1 (3×3), Busca=5 (11×11), h=0.09` | `14,9 – 22,6 ms` | Bordas muito nítidas, mas mantém micro-ruído em paredes lisas |
| `Patch=1 (3×3), Busca=5 (11×11), h=0.12` | `12,5 – 22,6 ms` | Muito rápido e limpo; leve granulação residual na Cornell Box |
| **`Patch=2 (5×5), Busca=6 (13×13), h=0.11`** *(Padrão adotado)* | **`39,3 – 61,0 ms`** | **Melhor equilíbrio:** superfícies lisas e reflexos/xadrez totalmente nítidos |
| `Patch=2 (5×5), Busca=6 (13×13), h=0.20` *(Padrão antigo)* | `~65 ms` | Excessivamente suavizado (*blur* visível nas esferas e contornos) |

### Comparação Visual Real (HD `1280×720` — `Patch=2, Busca=6, h=0.11`)

| Antes (Path Tracing Bruto) | Depois (NLM Denoiser em CUDA) |
| :---: | :---: |
| ![Esferas 24 SPP Bruto](slides/assets/spheres_raw_hd.jpg) | ![Esferas 24 SPP com NLM h=0.11](slides/assets/spheres_nlm_hd.jpg) |
| *Esferas Clássicas — 24 SPP Bruto (ruído Monte Carlo)* | *Esferas Clássicas — NLM (`h = 0.11`), bordas e reflexos preservados* |
| ![Cornell Box 32 SPP Bruto](slides/assets/cornell_raw_hd.jpg) | ![Cornell Box 32 SPP com NLM h=0.11](slides/assets/cornell_nlm_hd.jpg) |
| *Cornell Box — 32 SPP Bruto* | *Cornell Box — NLM (`h = 0.11`)* |

---

## 6. Testes de Tolerância a Falhas e Modo Offline

- **Failover de nó GPU durante o render:** desconectando o nó CUDA em meio a uma renderização de buckets, o `ClusterBrokerDO` captura `webSocketClose`, devolve os blocos pendentes à fila (`queue.unshift`), notifica a interface e acorda o nó CPU OpenMP sobrevivente para finalizar 100% do frame.
- **Modo Offline isolado (`GPUR_Studio_Node.exe`):** validado em pasta vazia sem variáveis de ambiente e sem internet — inicia o `engine_cpu.exe` local, sobe a interface completa em `http://127.0.0.1:8000`, executa Path Tracing, Buckets, NLM e Bloom com fallback automático para `cpu_omp` e encerra o subprocesso C++ sem vazamento de PIDs ao fechar a janela (*Windows Job Object*).
