<p align="center">
  <img src="docs/assets/hero.svg" alt="BTC Quant OS — Local intelligence. Explicit risk. Every decision traceable." width="100%" />
</p>

<p align="center">
  <a href="docs/START_HERE.md"><strong>Start here</strong></a> ·
  <a href="docs/STATUS.md"><strong>Project status</strong></a> ·
  <a href="docs/ARCHITECTURE.md"><strong>Architecture</strong></a> ·
  <a href="docs/R3_ROADMAP.md"><strong>R3 roadmap</strong></a>
</p>

<p align="center">
  <img alt="Stage: R3.3 OKX DEMO" src="https://img.shields.io/badge/stage-R3.3_OKX_DEMO-4fe0b6?style=flat-square" />
  <img alt="Platform target: Windows" src="https://img.shields.io/badge/platform-Windows-56c7ff?style=flat-square" />
  <img alt="Initial mode: PAPER" src="https://img.shields.io/badge/initial_mode-PAPER-4fe0b6?style=flat-square" />
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-a6b7d0?style=flat-square" /></a>
</p>

# A complete operating environment for BTC research and execution

**BTC Quant OS** is a local-first platform connecting Bitcoin market data, systematic decisions, independent risk controls and quantitative analytics in one desktop trading terminal.

The target: a Windows server that collects data around the clock, trades in a realistic internal paper environment, explains each decision and remains observable through a React dashboard. Local AI structures news and events; deterministic code owns orders, accounting and risk.

> **Current stage — R3.3 OKX DEMO.** START_DEMO_30H.bat runs the multifactor strategy on a dedicated OKX demo account. PAPER stays locked. Read reports at 30 and 198 hours. Qwen3 1.7B Q4_K_M extracts claims locally. Xeon acceptance, strategy evaluation and DEMO eligibility remain open. LIVE is disabled. [Status and evidence](docs/STATUS.md)

## The terminal we are building

<p align="center">
  <img src="docs/assets/terminal-concept.svg" alt="Concept of the planned BTC Quant OS terminal. Illustrative curves only; no real market data, orders or returns." width="100%" />
</p>

<sub>DESIGN CONCEPT · Illustrative layout and curves · Not an application screenshot · No measured performance</sub>

## One platform. Three separate responsibilities.

| Market & execution | Intelligence & research | Operations & visibility |
| :--- | :--- | :--- |
| OKX regional REST/WebSocket adapters | Macro, cross-asset and crypto context | React + TypeScript terminal |
| Internal paper broker on live prices | RSS and optional authorized X collection | Orders, positions and decision audit |
| Long / short / flat target exposure | Local Ollama structured extraction | Equity, drawdown and cost analytics |
| Idempotent orders and reconciliation | Provenance, freshness and deduplication | Process, feed and backup health |
| Independent exposure and loss limits | Versioned scores and model evaluation | Windows startup and crash recovery |

## The architecture

```mermaid
flowchart TD
    M["OKX market feeds"] --> C["Market collector"]
    N["Authorized news and macro sources"] --> I["R2 collectors and optional Ollama"]
    C --> D["PAPER decision engine"]
    C --> S["R2 shadow evaluation"]
    I --> S
    D --> R["Independent risk engine"]
    R --> B["Internal PAPER broker"]
    B --> P["PostgreSQL ledger and audit"]
    C --> P
    S --> P
    P --> U["FastAPI and React terminal"]
```

R2 writes its suggested target and reasoning to the audit trail. The deterministic PAPER engine and independent risk controls remain in charge. The experimental R2 cap on automatic PAPER entries requires explicit opt-in.

## From first simulation to evaluated live capability

| Milestone | What it delivers | Current state |
| :--- | :--- | :--- |
| **Foundation** | Repository identity, documentation, handoff and autonomous development instructions | Available |
| **R1 · Paper core** | Live public feed, internal broker, ledger, risk controls, first UI and guided Windows setup | Published as `v0.1.0-paper`; core checks passed on the Windows server |
| **R2 · Intelligence** | Optional local AI, collectors, shadow scores, weekly market profiles and research views | Model selected; PAPER integration, news coverage and calibration open |
| **R3 · Operations** | Anticipatory News in shadow, Windows recovery, isolated OKX DEMO orders and live-readiness gates | Software implemented · [Xeon acceptance and evidence](docs/R3_ROADMAP.md) |
| **R3.3 · OKX DEMO** | Automated simulation on OKX, separate journal, private stream and two checkpoints | [Setup](docs/START_HERE.md) · Account validation pending |
| **R3.2 · Combined PAPER trial** | Multifactor decisions, paired target estimates and a 30-hour monitor | [Upgrade](docs/START_HERE.md) · Xeon validation pending |
| **R3.1 · PAPER audit** | Decision thresholds, time-windowed costs, provider diagnostics and guarded Windows upgrade | [Upgrade from R3.0](docs/START_HERE.md) · Xeon validation pending |

Development agents are authorized to implement, verify and merge their own requested changes. Passing applicable checks is required; a merge does not automatically deploy software to the server or activate real-money trading.

## Upgrade the R3.0 Windows installation

[Download the R3.3 ZIP and checksum](https://github.com/MatCuns/BTC-Trading-OS/releases/tag/v0.3.3-live-gated). Follow [the upgrade instructions](docs/START_HERE.md) to stop the old instance safely and run **START_DEMO_30H.bat** from a new folder. The compiled UI is included. Keep API keys local.

## Start the stable R1 PAPER build on a new Windows machine

Download **BTC-Quant-OS-v0.1.0-paper.zip** from the [PAPER release](https://github.com/MatCuns/BTC-Trading-OS/releases/tag/v0.1.0-paper), extract it on Windows, then double-click **START_PAPER.bat**.

The wizard checks Python 3.12 and PostgreSQL, points to official installers where required, asks for local folders and configures the database without exposing credentials. The release ZIP includes the compiled terminal; no Node server or OKX key is needed. Start with the kill switch engaged and strategy OFF. LIVE remains disabled.

[Guida per Matteo →](docs/START_HERE.md) · [Server operations →](docs/OPERATIONS.md) · [Acceptance gates →](docs/ACCEPTANCE.md)

If you already run the R2 candidate, use [START_HERE](docs/START_HERE.md) to resume validation. Use **STOP_PAPER.bat** in the candidate folder to stop that instance. Overview shows PAPER controls and timestamp-aligned directional scores. Markets shows the live top of book and compares it with the same weekday and local time slot in PostgreSQL.

## Built around the hardware already available

| Component | Initial design target |
| :--- | :--- |
| Host | Windows x64 · Intel Xeon E3-1220 v3 · 16 GB DDR3 |
| Local model | Ollama `qwen3:1.7b` (Q4_K_M) · one extraction request at a time · validated JSON |
| Inference settings | `num_ctx=2048`, `num_predict=256`, `temperature=0.1`, `think=false`, `keep_alive=2m` |
| GPU | GTX 1050 Ti 4 GB · benchmarked on the host · integrated PAPER validation pending |
| Storage | Existing 128 GB system SSD + mirrored HDD data volume |
| Stack | Python 3.12 · FastAPI · PostgreSQL · React · TypeScript |
| Access | Localhost dashboard through Chrome Remote Desktop |

No mandatory Docker, WSL, new GPU or paid social feed. The local model extracts and cites facts and filters for Bitcoin relevance in shadow. The deterministic engine and risk controls own PAPER execution.

## Engineering principles

- **Evidence before confidence.** Missing or stale data is visible. Probabilities are not presented as calibrated without out-of-sample evidence.
- **Costs belong in the ledger.** Fees, spread, simulated slippage and funding are accounted for explicitly.
- **Regional compatibility is a requirement.** The actual OKX account and instrument must be verified against official documentation. No silent substitution with a global perpetual contract.
- **Durable state before new exposure.** Unknown order state, failed persistence or critical stale feeds block new entries.
- **Autonomous development, explicit live activation.** Agents own code delivery. Capital deployment remains separate.

## Find the right document

| Question | Document |
| :--- | :--- |
| What do I do now? | [START_HERE](docs/START_HERE.md) |
| What is actually implemented? | [STATUS](docs/STATUS.md) |
| What should an agent read first? | [AGENTS](AGENTS.md) |
| How do the components connect? | [ARCHITECTURE](docs/ARCHITECTURE.md) |
| How do we add, change or remove features? | [DEVELOPMENT](docs/DEVELOPMENT.md) |
| How is the Windows server operated? | [OPERATIONS](docs/OPERATIONS.md) |
| Which news sources are planned? | [News sources and X watchlist](docs/NEWS_SOURCES.md) |
| Which full prompt comes next? | [R1](docs/prompts/01_R1_PAPER.md) · [R2](docs/prompts/02_R2_INTELLIGENCE.md) · [R3](docs/prompts/03_R3_OPERATIONS.md) |
| What changed? | [CHANGELOG](docs/CHANGELOG.md) |

<details>
<summary><strong>Execution environments and real-money scope</strong></summary>

**INTERNAL_PAPER** simulates execution against live market input, with explicit assumptions. **OKX_DEMO** tests supported exchange API behavior using demo credentials. **OKX_LIVE** is planned and remains disabled until account eligibility, instrument specifications, operations and forward evidence have been evaluated.

The technical exposure ceiling is 5×, with a lower initial default. This is an application limit, not a guarantee of product availability or a recommendation to use leverage. X-Perps have expiry and product-specific mechanics. Stop orders do not guarantee a maximum loss. No return, profitability or OKX certification is claimed.

</details>

---

<p align="center"><strong>LOCAL INTELLIGENCE · EXPLICIT RISK · TRACEABLE DECISIONS</strong><br/><sub>Created by Matteo Cunsolo · Independent project, not affiliated with OKX · MIT licensed</sub></p>
