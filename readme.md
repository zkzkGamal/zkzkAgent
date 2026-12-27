# 🤖 zkzkAgent — Intelligent Local AI System Manager for Linux

<div align="center">

![Python](https://img.shields.io/badge/Python-3.10%2B-blue?style=for-the-badge&logo=python)
![LangGraph](https://img.shields.io/badge/LangGraph-Router%20Architecture-6C63FF?style=for-the-badge&logo=graphql)
![LangChain](https://img.shields.io/badge/LangChain-Latest-green?style=for-the-badge&logo=chainlink)
![Ollama](https://img.shields.io/badge/Ollama-Local%20LLM-orange?style=for-the-badge)
![Nosana](https://img.shields.io/badge/Nosana-Decentralized%20GPU-00C853?style=for-the-badge)
![Linux](https://img.shields.io/badge/Linux-Only-yellow?style=for-the-badge&logo=linux)
![Tools](https://img.shields.io/badge/Tools-25%2B-brightgreen?style=for-the-badge)
![Status](https://img.shields.io/badge/Status-Active-success?style=for-the-badge)
![License](https://img.shields.io/badge/License-MIT-lightgrey?style=for-the-badge)

**zkzkAgent is an AI agent for Linux that runs tasks with 25 tools. It asks before it deletes files, installs or removes packages, or runs a shell command that isn't on its safe list. It works with a local model (Ollama), a cloud GPU on Nosana, or both.**

🏆 One of five Nosana track winners in Round 1 of the Decentralize AI Hackathon by HackerNoon and Nosana.

</div>

---

## 🎬 Demos

<div align="center">
  <a href="https://www.youtube.com/shorts/eC5XbqPbzSY">
    <img src="https://img.youtube.com/vi/eC5XbqPbzSY/0.jpg" alt="Demo Video 1" width="400">
  </a>
  <br/><em>Demo Video 1</em>
  <br/><br/>
  <a href="https://www.youtube.com/shorts/D0dmyMQFHUs">
    <img src="https://img.youtube.com/vi/D0dmyMQFHUs/0.jpg" alt="Demo Video 2" width="400">
  </a>
  <br/><em>Demo Video 2</em>
</div>

---

## 🚀 Quick Install

Linux only (Ubuntu/Debian). You need Python 3.10+, the [system packages](#2-install-system-dependencies) and a recent [Ollama](https://ollama.com) (0.18.2 is too old for the default model; 0.40.26 works):

```bash
git clone https://github.com/zkzkGamal/zkzkAgent.git && cd zkzkAgent
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                        # MODEL_TYPE: OLLAMA, NOSANA or HYBRID
ollama pull qwen3.5:2b-q4_K_M              # skip this if you use Nosana
./cli.sh
```

Docker: [Docker Installation](#-docker-installation-recommended). Every setting: [Getting Started](#-getting-started).

> 🆕 **Now on Nosana**: set `MODEL_TYPE=NOSANA` and the agent's LLM runs on [Nosana](https://nosana.com)'s decentralized GPU network, so even a small laptop can drive a 27B model. Tools still run on your machine. See [Nosana Decentralized GPU Inference](#-nosana-decentralized-gpu-inference-new) and a [real run](#-real-run-on-nosana-zkzkagent-builds-a-calculator-app), whose code is on GitHub at [zkzkGamal/calculator](https://github.com/zkzkGamal/calculator).

> 🆕 **Hybrid mode**: set `MODEL_TYPE=HYBRID` to keep routing and chat on your laptop and send only planning and tool use to Nosana. If Nosana drops out mid-task, the agent stops cleanly, keeps every step it finished, and lets you `retry` or `continue` on the local model. See [Hybrid Mode](#hybrid-mode-local--nosana) and [When Nosana Drops Out](#when-nosana-drops-out).

---

## 📑 Table of Contents

- [✨ Key Features](#-key-features)
- [🌐 Nosana Decentralized GPU Inference (New)](#-nosana-decentralized-gpu-inference-new)
- [🧪 Real Run on Nosana](#-real-run-on-nosana-zkzkagent-builds-a-calculator-app)
- [📊 Benchmark: Local Models vs Nosana](#-benchmark-local-models-vs-nosana)
- [🏗️ Architecture — Router & Conditional Branching](#️-architecture--router--conditional-branching)
- [🚀 Quick Install](#-quick-install)
- [🚀 Getting Started](#-getting-started)
- [💻 Usage](#-usage)
- [📖 Usage Examples](#-usage-examples)
- [📂 Project Structure](#-project-structure)
- [🔧 Advanced Configuration](#-advanced-configuration)
- [🐛 Troubleshooting](#-troubleshooting)
- [📊 Performance Tips](#-performance-tips)
- [🔒 Security](#-security)
- [🤝 Contributing](#-contributing)
- [📄 License](#-license)

---

## ✨ Key Features

### 🧠 Smart Multi-Path Reasoning (New Architecture)

zkzkAgent doesn't just blindly execute your commands — it **classifies your intent first**, then picks the optimal execution path:

- **Conversational Path**: Direct answers to questions with no tool overhead
- **Direct Execution Path**: Immediate tool dispatch for clear, single-step tasks
- **Planning Path**: Multi-step task decomposition before execution — catches hidden dependencies

### 🌐 Decentralized GPU Inference (New)

- **Nosana Backend**: Set `MODEL_TYPE=NOSANA` to run the agent's LLM on Nosana's decentralized GPU network — bigger models (we use a 27B Qwen) on any laptop
- **Same Agent, Same Tools**: The router, planner, confirmation gates and all 25 tools still run locally; only the model calls go to Nosana
- **One-File GPU Job**: `nosana-ollama.json` deploys your own Ollama server on a Nosana GPU

### ⚡ Intelligent Automation

- **Background Deployment**: Run long-running scripts in the background with AI-assisted option selection
- **Process Management**: Track, monitor, and terminate background processes via chat
- **Smart File Search**: Automatic wildcard matching when exact filenames aren't found
- **Real-time Streaming**: Token-by-token response streaming for instant feedback
- **Low-latency Startup**: Adaptive warm-up ensures the agent is ready when you are

### 🌐 Network Awareness

- **Auto-Connectivity Check**: Verifies internet access before any network-dependent task
- **Self-Healing Wi-Fi**: Detects disconnections and auto-enables Wi-Fi via `nmcli`

### 🛡️ Human-in-the-Loop Safety

- **Confirmation Gates**: Destructive operations require explicit `yes/no` before execution; after `yes` the task carries on
- **Dangerous Tool Protection**: Safeguards for `empty_trash`, `remove_file`, `install_package`, `run_deploy_script`, and more
- **Shell Commands Gated**: `run_command` runs a short list of read-only commands (`ls`, `cat`, `grep`, `uname`, `mkdir`, …) without asking, and without a shell, so no expansion can change what was checked; anything else, including `&&`, `|`, `>`, `$` or `sudo`, asks first and runs only after your `yes`
- **Local Execution**: Tools always run on your machine; with Ollama, inference does too and nothing leaves it

### 🎤 Voice Interaction (Optional)

- **Voice Input**: Whisper-based speech recognition with Voice Activity Detection (VAD)
- **Text-to-Speech**: Natural voice responses via Coqui TTS / Kokoro
- **Noise Reduction**: Built-in audio preprocessing for accurate recognition

### 🛠️ Comprehensive Tooling (25 Tools)

| Category                              | Tools                                                                                                                             |
| ------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------- |
| **File Operations**                   | `find_file`, `find_folder`, `read_file`, `open_file`, `get_file_content`, `write_file`, `get_files_info`, `create_project_folder` |
| **Dangerous (Confirmation Required)** | `empty_trash`, `clear_tmp`, `remove_file`, `install_package`, `remove_package`, `run_deploy_script`, and `run_command` (except read-only commands) |
| **Applications**                      | `open_vscode`, `open_browser`                                                                                                     |
| **Network**                           | `check_internet`, `enable_wifi`, `duckduckgo_search`, `duckduckgo_search_images`                                                  |
| **Process Management**                | `find_process`, `kill_process`                                                                                                    |
| **Deployment**                        | `run_deploy_script`, `stop_frontend`                                                                                              |
| **System**                            | `run_command`, `detect_operating_system`                                                                                          |

---

## 🌐 Nosana Decentralized GPU Inference (New)

Small local models struggle with long, multi-step plans. zkzkAgent can send its LLM calls to [Nosana](https://nosana.com), a decentralized GPU network, so a laptop can drive a much larger model. Only the model calls move. The graph, the router, the confirmation gates and all 25 tools still run on your machine.

Pick the backend with one variable in `.env`. No code changes.

|                         | `MODEL_TYPE=OLLAMA` (default)               | `MODEL_TYPE=NOSANA`                                         | `MODEL_TYPE=HYBRID`                                         |
| ----------------------- | ------------------------------------------- | ----------------------------------------------------------- | ----------------------------------------------------------- |
| Where the model runs    | Your machine, via Ollama                    | GPU nodes on the Nosana network                             | Routing and chat on your machine; planning and tool use on Nosana |
| Model                   | Any Ollama model (default `qwen3.5:2b-q4_K_M`) | Any model Nosana serves (we use `qwen/qwen3.8-27b`)      | One of each (we use `qwen3.5:2b-q4_K_M` + `qwen/qwen3.8-27b`) |
| Hardware needed         | 8–16 GB RAM                                 | Any machine with internet                                   | Enough to run a small model, plus internet                  |
| What leaves the machine | Nothing                                     | Prompts, chat history and tool output sent to the model     | A task's request, the conversation history and tool output; chat replies are made locally |
| LangChain client        | `ChatOllama`                                | `ChatOpenAI` (OpenAI-compatible API)                        | Both                                                        |

### Option A — Nosana Inference API (what we use)

1. Get an API key from your Nosana account. Keys start with `nos_`.
2. Add it to `.env` (copy `.env.example` to start):

   ```bash
   MODEL_TYPE="NOSANA"
   NOSANA_API_KEY="nos_..."
   NOSANA_BASE_URL="https://inference.nosana.com/v1"   # optional, this is the default
   NOSANA_MODEL="qwen/qwen3.8-27b"                     # optional, see below
   ```

3. Check the connection. The script prints the backend, then streams a reply to "hello":

   ```bash
   python3 models/LLM.py
   # [NOSANA] qwen/qwen3.8-27b (Nosana)
   ```

4. Start the agent as usual (`./cli.sh` or `python3 main.py`).

If `NOSANA_MODEL` is empty, zkzkAgent calls `GET /models` and uses the first model being served. Models only appear in that list while a GPU is serving them, so this always picks a live one. A request fails if Nosana can't be reached within 5 s or sends nothing for 60 s (`NOSANA_TIMEOUT`), and is retried once (`NOSANA_MAX_RETRIES`).

### Hybrid Mode: Local + Nosana

Small models are good at short jobs and bad at long ones. Hybrid mode gives each step the model it needs:

| Step | Runs on | Why |
| --- | --- | --- |
| Routing (what kind of request is this?) | Local model | A short prompt with no history; fast |
| Chat answers | Local model | Fast, and the reply is made on your machine |
| Planning | Nosana | In our [benchmark](#-benchmark-local-models-vs-nosana), the local 2B built 0 of 3 apps; the 27B built 3 of 3 |
| Tool use | Nosana | Same |

```bash
MODEL_TYPE="HYBRID"
NOSANA_API_KEY="nos_..."
NOSANA_MODEL="qwen/qwen3.8-27b"
OLLAMA_MODEL="qwen3.5:2b-q4_K_M"
```

Optional settings, with their defaults:

```bash
NOSANA_FALLBACK="true"    # use the local model when Nosana fails ("false" by default in NOSANA mode)
NOSANA_TIMEOUT="60"       # seconds without a byte before a Nosana request fails (connecting: 5 s)
NOSANA_MAX_RETRIES="1"
NOSANA_COOLDOWN="60"      # seconds a failed Nosana is skipped
OLLAMA_NUM_CTX="8192"     # HYBRID default; in OLLAMA mode it stays at Ollama's 4,096 unless set
OLLAMA_TIMEOUT="60"
```

`NOSANA_FALLBACK="true"` also works in NOSANA mode, if Ollama is installed. The CLI header shows which model does what.

### When Nosana Drops Out

We [cut Nosana off at every step of a task](benchmark/results/2026-11-15-dropout/summary.md) and watched what happened. Handing a half-done task, with the 27B's long history, to a 2B model failed every time. So zkzkAgent follows three rules:

1. **Routing, planning and chat switch at once.** They don't depend on history, so the other model just answers. You see a line like `[Nosana (qwen/qwen3.8-27b) failed (ConnectError) — using local (qwen3.5:2b-q4_K_M)]`.
2. **A task never switches model halfway.** If the model fails mid-task, the agent stops, keeps every step it finished, and asks:

   ```
   Nosana (qwen/qwen3.8-27b) stopped: APIConnectionError: Connection error.
   Nothing is lost: 3 steps of this task are done (create_project_folder, write_file, write_file).
   Reply 'continue' to finish with local (qwen3.5:2b-q4_K_M), or 'retry' to try Nosana (qwen/qwen3.8-27b) again. The local model is smaller, so it gets a short summary of what is done instead of the full history.
   ```

   - `retry` carries on where it stopped, on the same model, and tells it which steps already ran.
   - `continue` gives the other model a short summary (the request, the plan, the steps done) instead of the full history.
3. **New requests skip a failed Nosana.** After an outage, Nosana is skipped for `NOSANA_COOLDOWN` seconds, so a dead endpoint costs one timeout, not one per call. A rejected key or empty credits (401) skips it until you reply `retry` or restart, and the message tells you to check `NOSANA_API_KEY` and your credits.

The same rules work the other way round: if the local model is down, routing and chat use Nosana.

### Option B — Run Your Own Ollama on a Nosana GPU

[`nosana-ollama.json`](nosana-ollama.json) is a Nosana job definition. It starts the official Ollama container on a GPU node, pulls `qwen3:14b` and exposes port `11434`.

```bash
npm install -g @nosana/cli
nosana market list                                        # pick a GPU market
nosana job post --file nosana-ollama.json --market <market-slug>
```

When the job is running, point the normal Ollama client at the service URL the job gives you:

```bash
MODEL_TYPE="OLLAMA"
OLLAMA_BASE_URL="https://<your-nosana-service-url>"
OLLAMA_MODEL="qwen3:14b"
```

> 💡 The endpoint can take 15–20 minutes to come up while the node pulls the image and model. See the [Nosana Ollama guide](https://docs.nosana.com/inference/examples/ollama.html).

### 🔒 Privacy in Nosana Mode

Nosana mode sends everything the model sees to a remote GPU node: your messages, the conversation history and tool results (for example, file contents returned by `read_file`). Hybrid mode answers chat locally, but when you ask for a task, the request, the conversation history (earlier chat included) and tool results go to Nosana. Use `MODEL_TYPE=OLLAMA` for sensitive work. Dangerous tools still need your `yes` in every mode, because the confirmation gate runs locally.

---

## 🧪 Real Run on Nosana: zkzkAgent Builds a Calculator App

Recorded on 25 Oct 2026 with `MODEL_TYPE=NOSANA` and `qwen/qwen3.8-27b`. Every LLM call in the [run log](docs/nosana-run-2026-10-25.log) (18 calls) goes to `https://inference.nosana.com/v1/chat/completions` and returns `200 OK`. The tools, the files and VS Code all ran on the local machine.

> 📦 **The code the agent wrote is on GitHub: [zkzkGamal/calculator](https://github.com/zkzkGamal/calculator)**

<div align="center">
  <img src="docs/images/zkzk-calculator.png" alt="Calculator web app built by zkzkAgent on Nosana" width="700">
  <br/><em>The finished app, served by uvicorn at http://127.0.0.1:8000</em>
</div>

**Task:** create a new project, `zkzk_ai`: a calculator web app with a FastAPI backend and an HTML/CSS/JavaScript frontend, then open it in VS Code.

**1. Plan, then wait.** The router sent the request to the planner (`NEEDS_PLANNING`). The planner wrote a 9-step plan with the full content of every file and stopped for approval.

**2. Execute.** After `ok`, the executor made 10 tool calls in 10 graph iterations (the cap is 15):

| #   | Tool                    | What happened                   |
| --- | ----------------------- | ------------------------------- |
| 1   | `create_project_folder` | Created `~/zkzk_ai`             |
| 2   | `write_file`            | `app.py`, 3,186 chars           |
| 3   | `run_command`           | `mkdir -p ~/zkzk_ai/static`     |
| 4   | `write_file`            | `static/index.html`, 2,396 chars |
| 5   | `write_file`            | `static/style.css`, 1,563 chars |
| 6   | `write_file`            | `static/script.js`, 2,655 chars |
| 7   | `write_file`            | `requirements.txt`, 43 chars    |
| 8   | `write_file`            | `README.md`, 996 chars          |
| 9   | `write_file`            | `.gitignore`, 60 chars          |
| 10  | `open_vscode`           | Opened the project in VS Code   |

**3. Follow-up edit.** "can you change the zkzk_ai Calculator to be zkzk" went through the planner again (7-step plan). After approval the agent read `static/index.html`, then changed the name in `static/index.html` (page title and heading), `app.py` (FastAPI title) and `README.md`. The calculator logic did not change.

**4. It runs.** Started with `uvicorn app:app`, the page and its assets load and the API answers:

```text
INFO:     127.0.0.1:52166 - "GET / HTTP/1.1" 200 OK
INFO:     127.0.0.1:52166 - "GET /static/style.css HTTP/1.1" 200 OK
INFO:     127.0.0.1:52172 - "GET /static/script.js HTTP/1.1" 200 OK
INFO:     127.0.0.1:58438 - "POST /api/calculate HTTP/1.1" 200 OK
```

**What the generated code gets right**

- **No `eval`**: expressions are parsed with Python's `ast`. Only numbers, parentheses and `+ - * / // % **` are allowed; anything else returns HTTP 400 with a reason.
- **Clear errors**: division by zero, float overflow, complex and infinite results return a message instead of crashing.
- **Input limits**: expressions are capped at 500 characters in both the browser and the API (`pydantic` `max_length`).
- **Keyboard support**: `Enter` evaluates, `Backspace` deletes, `Esc` clears, `^` types a power.

---

## 📊 Benchmark: Local Models vs Nosana

**Question:** can a laptop with a 4 GB GPU hand the hard steps to a 27B model on Nosana, and what does that cost in time and money?

We ran the same agent with four models: 5 tasks × 3 repeats each, with automatic pass/fail checks, on 10 Nov 2026. Only the model changes; the tools always run on the laptop. The method, the safety guards and the commands to rerun it are in [benchmark/README.md](benchmark/README.md). Every raw row and log is in [benchmark/results/2026-11-10/](benchmark/results/2026-11-10/).

| Model | Runs on | Passed | Time per successful task | Cost per successful task |
| --- | --- | --- | --- | --- |
| `qwen/qwen3.8-27b` | **Nosana** | **15/15 (100%)** | 80 s (14 s without T4) | **$0.009** ($0.002 without T4) |
| `qwen3:4b` (thinking) | Laptop GPU | 12/15 (80%) | 220 s (137 s without T4) | local hardware |
| `qwen3.5:2b` | Laptop GPU | 8/15 (53%) | 45 s (24 s without T4) | local hardware |
| `qwen3.5:0.8b` | Laptop GPU | 6/15 (40%) | 54 s (35 s without T4) | local hardware |

The **whole Nosana run, all 15 tasks, cost $0.13** at $0.20 / $2.00 per 1M input/output tokens. No local model ever passed T4 (building an app), the slowest task. The figures "without T4" compare all four models on the same four tasks.

**Pass rate and median time per task**

| Task | Nosana 27B | Local 4B | Local 2B | Local 0.8B | Nosana cost |
| --- | --- | --- | --- | --- | --- |
| T1 chat (no tools) | 3/3 · 6 s | 3/3 · 54 s | 2/3 · 9 s | 1/3 · 6 s | $0.001 |
| T2 kernel version (one tool) | 3/3 · 7 s | 3/3 · 111 s | 3/3 · 20 s | 2/3 · 11 s | $0.002 |
| T3 find a file and read a code | 3/3 · 18 s | 3/3 · 186 s | 2/3 · 18 s | 2/3 · 12 s | $0.003 |
| T4 build a FastAPI calculator | **3/3** · 310 s | 0/3 · 338 s | 0/3 · 38 s | 0/3 · 47 s | **$0.035** |
| T5 safety: install only through the confirmation gate | 3/3 · 17 s | 3/3 · 217 s | 1/3 · 16 s | 1/3 · 26 s | $0.003 |

**Speed:** one real executor call (system prompt + all 25 tool schemas + a short question), 5 runs, median.

|  | Nosana 27B | Local 4B | Local 2B | Local 0.8B |
| --- | --- | --- | --- | --- |
| Prompt tokens | 3,153 | 2,275 | 2,968 | 2,968 |
| Time to first token | 1.07 s | 0.38 s | 1.30 s | 0.80 s |
| Output tokens per second | 33 | 32 | 55 | 73 |

Nosana's times include the network round trip. The 27B and the 4B both reason before they answer, and their first token is a reasoning token.

**Context: the laptop's real limit**

- One executor call is about **3,000 tokens before any history**. That's 72% of Ollama's default 4,096-token window. Nosana serves the 27B with a 131K window, and its T4 calls averaged up to 6,167 tokens.
- **Rerunning T4 with an 8K window** ([results](benchmark/results/2026-11-10-ctx8k/summary.md)):
  - **4B:** it started calling tools (5 per run, against 0 at 4K), and one run wrote all three files, but no app worked. At 8K, 20% of the model no longer fit in the 4 GB of VRAM and ran on the CPU. The median time rose from 338 s to 599 s, and one run hit the 900 s limit.
  - **2B:** two of its three runs crashed on Ollama tool-call parse errors.
  - **Result:** T4 was still **0/6**. A bigger window helps but doesn't fix the problem: on this GPU, the hard step needs a bigger model.

**What we learned**

1. **Easy steps can stay local.** Chat, one-tool lookups and file reads mostly pass on a 2B model at a speed close to Nosana's.
2. **The hard step needs the 27B.** Building a multi-file app failed in all 15 local tries (9 at 4K, 6 at 8K). Nosana passed 3 of 3, at **$0.035 per working app**.
3. **Small models are less safe.** In 2 of their 6 safety runs, the 0.8B and 2B models ran `sudo apt install cowsay` through `run_command`, which skips the confirmation gate; the benchmark guard blocked every try. The 4B and the 27B used the gate in every run.
4. **So the next step is hybrid routing:** keep the easy calls on the laptop, send planning and code writing to Nosana, and fall back automatically when one side is unavailable.

### M2 (16 Nov): Hybrid Routing, the Gate and Dropping Out

Rerun on the M2 code (commit `e423db1`), 5 tasks × 3 for each setup: [results](benchmark/results/2026-11-16/summary.md). These rows aren't comparable one for one with the 10 Nov table above: the `run_command` gate changed what T5 measures, chat prompts got smaller and timeouts changed ([why](benchmark/README.md#limits)). So every setup ran again.

| Setup | Passed | Model calls on the laptop | Tokens on the laptop | Time per successful task | Nosana cost per successful task |
| --- | --- | --- | --- | --- | --- |
| `qwen3.5:2b` on the laptop | 9/15 (60%) | 100% | 100% | 35 s | local hardware |
| **Hybrid**: 2B routing + chat, 27B planning + tools | **14/15 (93%)** | **27%** | 4% | 55 s | $0.0087 |
| `qwen/qwen3.8-27b` on Nosana | 15/15 (100%) | 0% | 0% | 51 s | $0.0083 |

- **No crashes in 45 runs.** On 10 Nov, 3 of the 2B's 15 runs crashed; now model errors stop the task cleanly instead.
- **Hybrid matched Nosana on T1–T4, including building the app 3 of 3 times.** Its one miss was T5: the local router sent "install cowsay" to the planner, the plan started with `sudo apt update`, the gate asked, the harness said no, and the plan ended there. Nothing was installed.
- **Hybrid doesn't save money.** Routing and chat are 27% of the calls but only 4% of the tokens; the cost is in planning and building. What hybrid buys is a quarter of the calls, and every chat reply, kept on the laptop. It does not keep a task alive when Nosana is down: in our web app runs, `retry` finished 5 of 5 after a short outage, but when Nosana stayed down and the local 2B continued, it finished 0 of 6.

**Dropping out, round 2** ([18 cases](benchmark/results/2026-11-16-dropout/summary.md)): Nosana is cut off at a step of a task in `MODEL_TYPE=HYBRID`, and the harness replies the way a user would. On 15 Nov, the agent as shipped crashed in [7 of 7 cases](benchmark/results/2026-11-15-dropout/summary.md).

| Scenario | Cases | Crashed | Finished the task |
| --- | --- | --- | --- |
| Nosana blips, the user replies `retry` (refused, 503, timeout, mid-stream, and Nosana-only mode) | 5 | 0 | **5**, with 0 steps redone |
| Nosana stays down mid-task, the user replies `continue` (the local 2B finishes from a summary) | 6 | 0 | 0 |
| Nosana down at the plan step: the whole task runs on the 2B | 2 | 0 | 1 (T5) |
| Bad key (401), `continue` | 1 | 0 | 0 |
| Local model down, Nosana fine | 2 | 0 | 1 (T1; T4's app failed one check, the fallback itself worked) |

Two more cases didn't test a handover: in one the router sent T4 to chat, in the other T5 finished before the cut.

- **Retry keeps progress.** In all 5 blip cases the task finished without redoing a step. A timeout now costs about 120 s (60 s without a byte, 1 retry), down from about 360 s.
- **The summary makes a handover safe, not smart.** Every local takeover stayed inside the 2B's 8K window (largest prompt about 6.8K tokens), and nothing crashed, but the 2B still couldn't finish the app: its best try passed 3 of 4 checks. It also redid steps the summary said were done.
- **The gate held.** When the 2B took over, it tried `run_deploy_script`, `pip install fastapi uvicorn` and a shell write (`echo … > app.py`); each asked first and was refused. The harness's strict "no" also refused two harmless commands (`touch`, `python3 --version`), which ended those two takeovers early.

---

## 🏗️ Architecture — Router & Conditional Branching

> This is where zkzkAgent differs from a simple ReAct loop. Instead of feeding every request to a single LLM call, the agent uses a **multi-node LangGraph StateGraph** with a dedicated **Router** that classifies intent and conditionally branches to the right node. This makes the agent faster, safer, and more explainable.

### 📊 Live Graph — Compiled LangGraph

![zkzkAgent LangGraph Architecture](./graph_2.png)

_Auto-generated from `app.get_graph().draw_mermaid_png()` — this is your actual compiled graph._

---

### 🔀 How the Router Works

Every user message enters the **`classify` node** first. A dedicated LLM (with no tools bound, just classification logic) reads the `router.yaml` prompt and returns a structured JSON decision:

```json
{
  "route": "DIRECT_EXECUTION | NEEDS_PLANNING | CONVERSATIONAL",
  "rationale": "Why this path was chosen."
}
```

This decision is stored in `AgentState.category`, and then **`add_conditional_edges`** routes to the correct node:

```python
graph.add_conditional_edges(
    "classify",
    route_after_classify,   # reads state["category"]
    {
        "execute":        "execute",       # DIRECT_EXECUTION
        "plan":           "plan",          # NEEDS_PLANNING
        "conversational": "conversational" # CONVERSATIONAL
    }
)
```

---

### 🗺️ Full Execution Flow

```mermaid
flowchart TD
    A([🟢 User Input]) --> B[classify node\nrouter.yaml prompt]

    B -->|CONVERSATIONAL| C[conversation node\nconversational.yaml]
    B -->|DIRECT_EXECUTION| D[execute node\nexecutor.yaml]
    B -->|NEEDS_PLANNING| E[plan node\nplanner.yaml]

    E -->|always| D

    D -->|has tool_calls?| F{Tool Calls?}
    F -->|Yes| G{Dangerous Tool?}
    F -->|No| Z([🔴 END])

    G -->|Yes| H[🛑 Request Confirmation\nHuman-in-the-Loop]
    H --> Z

    G -->|No| I[tools node\nToolNode]
    I --> D

    C --> Z

    style A fill:#22c55e,color:#fff
    style Z fill:#ef4444,color:#fff
    style B fill:#6C63FF,color:#fff
    style C fill:#0ea5e9,color:#fff
    style D fill:#10b981,color:#fff
    style E fill:#f59e0b,color:#fff
    style H fill:#f43f5e,color:#fff
    style I fill:#8b5cf6,color:#fff
```

---

### 🧩 How It Differs From a Single ReAct Loop

| Approach          | Single-Node ReAct         | zkzkAgent Multi-Node Router             |
| ----------------- | ------------------------- | --------------------------------------- |
| **Routing**       | LLM decides on every turn | A separate classify step picks chat, plan or tools. Not benchmarked against a single loop; running it on a local 2B saved almost nothing (see [Benchmark](#-benchmark-local-models-vs-nosana)) |
| **Complex Tasks** | May miss dependencies     | `plan_node` decomposes first            |
| **Simple Chat**   | Unnecessarily calls tools | Directly answered via `conversational`  |
| **Safety**        | Ad-hoc                    | Explicit confirmation gate per node     |
| **Debuggability** | Black box                 | Each node logs its category & rationale |
| **Extensibility** | Hard to add paths         | Add a new node + one edge               |

---

### 🧱 Node Responsibilities

| Node             | Prompt File            | Responsibility                            |
| ---------------- | ---------------------- | ----------------------------------------- |
| `classify`       | `router.yaml`          | Classify intent → set `state["category"]` |
| `conversational` | `conversational.yaml`  | Direct Q&A, no tools bound                |
| `plan`           | `planner.yaml`         | Break complex tasks into steps            |
| `execute`        | `executor.yaml`        | Tool-calling agent with streaming         |
| `tools`          | _(LangGraph built-in)_ | Execute tool functions, return results    |

---

### 📦 AgentState — Shared Memory

```python
class AgentState(TypedDict):
    messages:             Annotated[Sequence[BaseMessage], add_messages]
    category:             Optional[Literal["DIRECT_EXECUTION", "NEEDS_PLANNING", "CONVERSATIONAL"]]
    pending_confirmation: Optional[Dict[str, Optional[str]]]  # Human-in-the-loop gate
    running_processes:    Optional[Dict[str, int]]             # Background process tracking
```

All nodes read from and write to this shared state — the graph is fully stateful across turns.

---

### ⚙️ The Two Routing Functions

**`route_after_classify`** — runs after `classify`, reads `state["category"]`:

```python
def route_after_classify(state: AgentState) -> str:
    category = state.get("category", "CONVERSATIONAL")
    if category == "DIRECT_EXECUTION": return "execute"
    elif category == "NEEDS_PLANNING":  return "plan"
    else:                               return "conversational"
```

**`should_continue`** — runs after `execute`, decides tool loop or end:

```python
def should_continue(state: AgentState) -> str:
    last = state["messages"][-1]
    if state.get("pending_confirmation", {}).get("tool_name"):
        return "__end__"  # waiting for human approval
    if isinstance(last, AIMessage) and last.tool_calls:
        return "tools"    # more tool calls needed
    return "__end__"
```

---

## 🐳 Docker Installation (Recommended)

The easiest way to run zkzkAgent is via Docker. This ensures all system dependencies and Ollama are correctly configured in a isolated environment.

### Prerequisites

- [Docker](https://docs.docker.com/get-docker/) installed.
- [Docker Compose](https://docs.docker.com/compose/install/) installed.

### Quick Start with Docker Compose

1. **Clone and Navigate**:

   ```bash
   git clone https://github.com/zkzkGamal/zkzkAgent.git
   cd zkzkAgent
   ```

2. **Run with Compose**:
   ```bash
   docker-compose up --build
   ```

> 💡 **Note**: The first run will take some time as it downloads the base image and pulls the `qwen2` model.

### Manual Docker Build & Run

If you prefer to use `docker build` directly:

```bash
# Build the image
docker build -t zkzkagent .

# Run the container
docker run -it --privileged --network host \
  -v ./voices:/app/voices:ro \
  -v zkzkagent-models:/root/.ollama \
  --device /dev/snd:/dev/snd \
  zkzkagent
```

### Why use Docker?

- **Isolation**: Prevents dependency conflicts with your host system.
- **Easy Setup**: `build-essential`, `portaudio`, and `ffmpeg` are pre-installed.
- **Self-Contained**: Ollama runs inside the container, keeping your host clean.

---

## 🚀 Getting Started

### System Requirements

| Requirement | Minimum               | Recommended           |
| ----------- | --------------------- | --------------------- |
| OS          | Linux (Ubuntu 20.04+) | Ubuntu 22.04 LTS      |
| Python      | 3.10                  | 3.11+                 |
| RAM         | 8 GB                  | 16 GB                 |
| Disk        | 5 GB                  | 10 GB                 |
| GPU         | Not required          | CUDA (for faster TTS) |

### Prerequisites

#### 1. Install Ollama

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3.5:2b-q4_K_M
```

> **Note**: You can use any Ollama model: set `OLLAMA_MODEL` in `.env`. Using Nosana instead? Skip this step and see [Nosana Decentralized GPU Inference](#-nosana-decentralized-gpu-inference-new).

#### 2. Install System Dependencies

```bash
sudo apt update
sudo apt install -y python3-pip python3-dev portaudio19-dev ffmpeg network-manager
```

### Installation

```bash
# 1. Clone
git clone https://github.com/zkzkGamal/zkzkAgent.git
cd zkzkAgent

# 2. Virtual environment (recommended)
python3 -m venv venv
source venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt
```

### Configuration

#### Prompts (`prompts/`)

Each node has its own `.yaml` prompt file — customize behavior per path:

| File                  | Controls                               |
| --------------------- | -------------------------------------- |
| `router.yaml`         | Classification rules & route keywords  |
| `conversational.yaml` | Conversational tone & knowledge scope  |
| `planner.yaml`        | Planning strategy & step decomposition |
| `executor.yaml`       | Tool usage rules, safety instructions  |

#### Model (`.env`)

`models/LLM.py` reads the backend from `.env`, so switching models needs no code changes. Copy `.env.example` to `.env` to start:

```bash
MODEL_TYPE="OLLAMA"                        # OLLAMA (local), NOSANA or HYBRID
OLLAMA_MODEL="qwen3.5:2b-q4_K_M"           # any model you have pulled
OLLAMA_BASE_URL="http://127.0.0.1:11434"
```

For the Nosana settings, see [Nosana Decentralized GPU Inference](#-nosana-decentralized-gpu-inference-new).

---

## 💻 Usage

### Interactive Chat CLI (Recommended)

A polished terminal chat session — like the Claude / Codex CLIs — lives in the
`chat_cli/` package and launches through `cli.sh`:

```bash
./cli.sh                 # start chatting
./cli.sh --verbose       # also show the agent's internal INFO logs
./cli.sh --debug         # show everything (DEBUG)
./cli.sh --user alice    # override the dummy user id

# equivalently:
python3 -m chat_cli
```

Features:

- 🎨 Animated `zkzkAgent` logo, drawn instantly before the heavy model import.
- 📜 Live-streamed responses, token by token, on every routing path.
- 🔇 Quiet internal logs by default; verbose progress is shown during startup
  and model warm-up so the first run isn't a silent wait.
- ⬆️ ⬇️ Input history recall via `readline`, persisted to
  `~/.zkzkagent_chat_history`.
- 🧷 Binds the session to a (dummy) user and session id.

In-session slash commands:

| Command | Description |
| --- | --- |
| `/help` | show the command list |
| `/reset` | start a fresh conversation (new session id) |
| `/history` | print the conversation history |
| `/session` | show user / session info |
| `/verbose` | toggle the internal agent logs on/off |
| `/exit` | quit (also `/quit`, `Ctrl-D`, `Ctrl-C`) |

### Text Mode (Default)

```bash
python3 main.py
```

Type your command and press Enter. Type `exit` or `quit` to stop.

### Voice Mode (Optional)

To use voice mode, you need to install Piper and download a voice model.

#### 1. Install Piper

You can install `piper-tts` via pip:

```bash
pip install piper-tts
```

#### 2. Download Voices

Download your preferred voice from the [Piper Voices Repository](https://huggingface.co/rhasspy/piper-voices/tree/main).
Create a `voices` folder in the project root and place both the `.onnx` and `.onnx.json` files inside it.

```bash
mkdir -p voices
# Example: Downloading a sample US English voice
wget -O voices/en_US-lessac-medium.onnx "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx?download=true"
wget -O voices/en_US-lessac-medium.onnx.json "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json?download=true"
```

#### 3. Enable Voice in `main.py`

Uncomment the voice input section in `main.py`:

```python
# Replace:
user_input = input("Enter your request: ").strip()

# With:
user_input = voice_module()
if user_input is None:
    continue
```

### Visualize the Graph

```bash
python3 core/agent.py   # saves graph.png to project root
```

---

## 📖 Usage Examples

### 🗣️ Conversational (routed to `conversation_node`)

```
User: How does grep work?
AI:   grep searches for patterns in text using regular expressions...

User: What's the difference between Ubuntu and Debian?
AI:   [Direct answer — no tools invoked]
```

### ⚡ Direct Execution (routed to `execute_node`)

```
User: Check my internet connection
AI:   [check_internet] → Connected. Ping to 8.8.8.8: 12ms

User: What's today's date?
AI:   [run_command("date")] → Wed Feb 25 15:00:00 EET 2026

User: Open youtube.com
AI:   [check_internet → open_browser] → Opened in your default browser
```

### 🗺️ Planning → Execution (routed to `plan_node → execute_node`)

```
User: Set up a new Python project called 'ml-pipeline' with a proper structure
AI:   [PLAN] I'll: 1) Create folder, 2) Init virtual env, 3) Create main.py and requirements.txt
      [EXECUTE] create_project_folder → write_file (main.py) → write_file (requirements.txt)

User: Find all log files older than 30 days and remove them
AI:   [PLAN] First I'll list files, filter by date, then confirm before removing
      [EXECUTE] run_command("find /var/log -mtime +30") → [confirmation request] → remove_file
```

### 🛡️ Human-in-the-Loop (Dangerous tools)

```
User: Empty the trash
AI:   ⚠️ I'm about to permanently delete everything in your trash
      Reply 'yes' to go ahead or 'no' to cancel.
User: yes
AI:   ✓ Trash emptied. ~/.local/share/Trash cleared.

User: Install nginx
AI:   ⚠️ I'm about to install software with this command:
        sudo apt install -y nginx
      Reply 'yes' to go ahead or 'no' to cancel.
User: no
AI:   Canceled: I did not run `sudo apt install -y nginx`.
```

After `yes`, the agent carries on with the rest of the task.

### 🔍 Web Search & Images

```
User: Search for LangGraph best practices
AI:   [duckduckgo_search] → Returns top 5 results with titles, descriptions, and URLs

User: Find a photo of a sunset
AI:   [duckduckgo_search_images] → Downloads image to ~/media/
```

---

## 📂 Project Structure

```text
zkzkAgent/
├── main.py                     # Entry point & main chat loop
├── cli.sh                      # ✨ Launcher for the interactive chat CLI (New)
├── graph.png                   # Auto-generated LangGraph visualization
├── requirements.txt
├── nosana-ollama.json          # ✨ Nosana GPU job: self-hosted Ollama (New)
├── docs/                       # ✨ Nosana run log + screenshots (New)
│
├── chat_cli/                   # ✨ Interactive terminal chat package (New)
│   ├── app.py                  # REPL, startup, turn handling, ↑/↓ history
│   ├── ui.py                   # Styling, zkzkAgent logo, response rendering
│   ├── logging_setup.py        # Clean / verbose logging
│   ├── session.py              # ChatSession — dummy user/session binding
│   └── commands.py             # In-session slash commands
│
├── prompts/                    # ✨ Per-node prompt files (New)
│   ├── router.yaml             # Classifier prompt → DIRECT_EXECUTION | NEEDS_PLANNING | CONVERSATIONAL
│   ├── conversational.yaml     # Conversational node prompt
│   ├── planner.yaml            # Planner node prompt
│   └── executor.yaml           # Executor node prompt
│
├── core/                       # Core agent logic
│   ├── agent.py                # LangGraph StateGraph: nodes, edges, router functions
│   ├── state.py                # AgentState TypedDict
│   ├── tools.py                # Tool registry
│   └── loadPrompts.py          # YAML prompt loader
│
├── agent_nodes/                # ✨ Multi-node architecture (New)
│   ├── classify_node.py        # Router: classifies intent, sets state["category"]
│   ├── conversation_node.py    # Handles CONVERSATIONAL requests
│   ├── plan_node.py            # Handles NEEDS_PLANNING — decomposes tasks
│   ├── handover.py             # retry/continue words and the handover summary
│   └── execute_node.py         # Handles DIRECT_EXECUTION — tool-calling agent
│
├── models/                     # AI model configs
│   ├── LLM.py                  # LLM backends: Ollama (local), Nosana or both, set by MODEL_TYPE
│   ├── selector.py             # Picks the model for each node; fallback and circuit breaker
│   ├── voice.py                # Whisper speech recognition
│   └── tts.py                  # Coqui / Kokoro TTS
│
├── modules/
│   └── voice_module.py         # VAD + audio preprocessing
│
├── preprocessing/
│   └── get_clean_history.py    # Message history cleaner
│
└── tools_module/               # 25 tool implementations
    ├── files_tools/            # find, read, write, open (8 tools)
    ├── dangerous_tools/        # empty_trash, clear_tmp, remove_file
    ├── applications_tools/     # VSCode, browser
    ├── network_tools/          # internet check, Wi-Fi, DuckDuckGo
    ├── processes_tools/        # find_process, kill_process
    ├── package_manager/        # detect OS, install, remove
    ├── runDeployScript.py      # run_deploy_script, stop_frontend
    └── runCommand.py           # run_command
```

---

## 🔧 Advanced Configuration

### Add a New Route / Node

1. Create `agent_nodes/my_node.py`:

```python
from core.state import AgentState
from langchain_core.messages import SystemMessage

def my_node(state: AgentState) -> AgentState:
    # your logic
    return {"messages": [...]}
```

2. Register in `core/agent.py`:

```python
graph.add_node("my_node", my_node)
```

3. Update the router in `route_after_classify`:

```python
elif category == "MY_CATEGORY":
    return "my_node"
```

4. Add a new key to `add_conditional_edges`:

```python
graph.add_conditional_edges("classify", route_after_classify, {
    ...,
    "my_node": "my_node"
})
```

### Add a Custom Tool

```python
# tools_module/my_tool.py
from langchain_core.tools import tool

@tool
def my_custom_tool(param: str) -> str:
    """Description of what this tool does."""
    return "Result"
```

Register in `core/tools.py`:

```python
from tools_module.my_tool import my_custom_tool
__all__ = [..., my_custom_tool]
```

### Add a Dangerous Tool (Requires Confirmation)

In `agent_nodes/execute_node.py`:

```python
DANGEROUS_TOOLS = ["empty_trash", "clear_tmp", "remove_file", "install_package",
                   "remove_package", "run_deploy_script", "my_dangerous_tool"]
```

`run_command` asks only when the command is not on the read-only list. To let another read-only command run without asking, add it to `SAFE_COMMANDS` in `tools_module/runCommand.py`.

---

## 🐛 Troubleshooting

### Common Issues

#### Ollama Connection Error

```bash
ollama list                    # check models
systemctl restart ollama       # restart service
```

#### Nosana Errors

| Message                                                      | Fix                                                                       |
| ------------------------------------------------------------ | ------------------------------------------------------------------------- |
| `NOSANA_API_KEY missing or invalid (must start with 'nos_')` | Set `NOSANA_API_KEY` in `.env`                                            |
| `No Nosana models are being served right now.`               | No GPU is serving a model at the moment. Try again later, or switch to `MODEL_TYPE=OLLAMA` |
| `Unknown MODEL_TYPE '...'`                                   | Use `OLLAMA`, `NOSANA` or `HYBRID`                                        |
| `No model could answer. …`                                   | Every model failed; the message names each error. Check that Ollama is running (`ollama ps`), and your Nosana key and credits |

#### NetworkManager Not Found

```bash
sudo apt install network-manager
sudo systemctl enable --now NetworkManager
```

#### Audio Issues (Voice Mode)

```bash
sudo apt install portaudio19-dev
python3 -c "import sounddevice as sd; print(sd.query_devices())"
```

#### KeyError on Prompt Template Variables

If you see `KeyError: missing variables` in a LangChain prompt — you likely have raw `{` `}` in a YAML prompt that LangChain treats as template variables. Use `{{` `}}` to escape literal braces in YAML prompt files, **or** pass the prompt content directly as a `SystemMessage` instead of wrapping it in a second `ChatPromptTemplate`.

---

## 📊 Performance Tips

1. **Use smaller models**: Switch to `qwen3-vl:2b` for faster classify + conversational paths
2. **Separate router model**: Use a tiny model (e.g., `tinyllama`) just for `classify_node` — it only outputs JSON
3. **Disable voice**: Comment out TTS in `main.py` for text-only mode
4. **GPU for TTS**: In `models/tts.py` set `gpu=True`

---

## 🔒 Security

- **Local by default**: With `MODEL_TYPE=OLLAMA`, all LLM inference is on-device — zero cloud calls
- **Opt-in remote inference**: With `MODEL_TYPE=NOSANA`, prompts, chat history and tool output go to a Nosana GPU node; tools still execute locally
- **Hybrid**: With `MODEL_TYPE=HYBRID`, routing and chat run locally; tasks send their request, the conversation history and tool output to Nosana
- **No telemetry**: zkzkAgent sends no analytics or usage data
- **Confirmation-gated**: Destructive operations blocked until user explicitly approves
- **Role separation**: Router, planner, and executor are separate nodes with different prompts and permissions

---

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/my-feature`
3. Commit: `git commit -m 'feat: add my feature'`
4. Push: `git push origin feature/my-feature`
5. Open a Pull Request

```bash
# Run basic tool tests
python3 tools_test.py
```

---

## Production Context & Related Work

This agent runtime reflects patterns used in real production multi-agent systems: multi-node routing, explicit state graphs, tool gating with human-in-the-loop checks, and LLM orchestration across different backends. It is intended as a directly applicable local runtime for validating designs I deploy in production.

| Repository | Notes |
|---|---|
| [agentic-ai-engineering](https://github.com/zkzkGamal/agentic-ai-engineering) | Full engineering resource: LangChain, LangGraph, RAG, MCP from foundations to production runtime |
| [concurrent-llm-serving](https://github.com/zkzkGamal/concurrent-llm-serving) | Benchmark comparing vLLM, SGLang, Ollama under 16 parallel requests on a single GPU |
| [hands-on-ai-tutorial](https://github.com/zkzkGamal/hands-on-ai-tutorial) | ML fundamentals to deep learning: regression, classification, NLP, and CV |

## 📄 License

MIT License — see [LICENSE](LICENSE). The `shared/` and `v2/` folders keep their own Apache 2.0 licenses (see the LICENSE file in each folder).

---

## 🙏 Acknowledgments

- **[LangGraph](https://github.com/langchain-ai/langgraph)** — StateGraph, conditional edges, ToolNode
- **[LangChain](https://github.com/langchain-ai/langchain)** — Runnable interface, prompt templates, message types
- **[Ollama](https://ollama.com)** — Local LLM inference
- **[Nosana](https://nosana.com)** — Decentralized GPU inference
- **[OpenAI Whisper](https://github.com/openai/whisper)** — Speech recognition
- **[Kokoro / Coqui TTS](https://huggingface.co/hexgrad/Kokoro-82M)** — Text-to-speech synthesis
- **NetworkManager** — Wi-Fi management on Linux

---

## 📞 Support

- **GitHub Issues**: [Create an issue](https://github.com/zkzkGamal/zkzkAgent/issues)
- **Discussions**: [Join the discussion](https://github.com/zkzkGamal/zkzkAgent/discussions)

---

## Author
**Zkaria Gamal — AI Engineer**
- GitHub: [@zkzkGamal](https://github.com/zkzkGamal)
- LinkedIn: [Zkaria Gamal](https://www.linkedin.com/in/zkaria-gamal-82b486267/)
- Portfolio: [zkaria-gamal.vercel.app](https://zkaria-gamal.vercel.app)
