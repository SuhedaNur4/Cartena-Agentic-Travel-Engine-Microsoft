# Cartena

*An offline-first agentic travel planning engine for constraint-aware multi-city itinerary generation.*

Instead of treating itinerary generation as a single text-generation task, Cartena models it as a structured planning workflow. The local model proposes itinerary content. The application resolves destination context, derives constraints, builds transport legs, retrieves knowledge, parses and optimizes the result, validates it against deterministic rules, and can regenerate only the affected segments when validation fails.


## 🎥 Project Presentation

A comprehensive technical presentation of **Cartena — Agentic Travel Engine**, covering the project's architecture, AI-powered itinerary generation pipeline, RAG-based knowledge grounding, constraint and validation engine, state-graph orchestration, geographic and weather-aware planning, partial replanning, human-in-the-loop design, and agentic observability and evaluation.

The presentation also covers the engineering decisions behind the system, end-to-end workflow, validation strategy, grounding and fidelity measurements, and the evolution of Cartena throughout the development process.

**▶️** [**Watch the Full Project Presentation on YouTube**](https://youtu.be/6HE-n0a1BwI)


## 🎥 Project Demo

A 1-minute demonstration of Cartena's AI-powered travel planning workflow,
including itinerary generation, map visualization, weather-aware planning,
and itinerary validation.

[▶️ Watch the Application Demo](./asset/demo/Microsoft%20Project%20Cartena-ai-generate.mp4)

compressed vers:

https://github.com/user-attachments/assets/43c03939-6340-4fed-91d9-569de65db7f4



### At a Glance

| Phase | Responsibility | Key Achievement |
|---|---|---|
| **1. Orchestration** | State Graph & Data flow | 11-node deterministic workflow ensuring strict state transitions. |
| **2. Generation** | Context & Proposal | Local ChromaDB + Wikipedia fallback powering RAG-augmented generation. |
| **3. Validation** | Domain Constraints | 5 strict deterministic checks (Budget, Duration, Duplicates, Routes, Transport). |
| **4. Repair** | Targeted Regeneration | Single-segment repair loop preserving valid days. |

### Table of Contents
- [The Core Idea](#the-core-idea)
- [Single LLM Call vs. Cartena](#single-llm-call-vs-cartena)
- [What the LLM Does vs. What Python Does](#what-the-llm-does-vs-what-python-does)
- [Architecture](#architecture)
- [The Planning Workflow](#the-planning-workflow)
- [Validation](#validation)
- [Targeted Repair](#targeted-repair)
- [Multi-City Planning](#multi-city-planning)
- [Knowledge Retrieval (RAG)](#knowledge-retrieval-rag)
- [Microsoft & Local AI Context](#microsoft--local-ai-context)
- [Quality Assurance (QA)](#quality-assurance-qa)
- [Engineering Trade-offs](#engineering-trade-offs)
- [Known Limitations](#known-limitations)

---

## The Core Idea

```mermaid
flowchart TD
    U([User Request]) --> R[Resolver]
    R --> CA[Constraint Analysis]
    CA --> TR[Transport Research]
    TR --> PL[Planner]
    PL --> RET[Retriever]
    RET --> GEN[Generator\nLocal SLM]
    GEN --> PAR[Parser]
    PAR --> OPT[Optimizer]
    OPT --> VAL{Validator}

    VAL -->|PASS| FIN([Finalize])
    VAL -->|FAIL| REP[Repair]
    REP -->|rebuild prompt| GEN
```

The model proposes. The application coordinates and decides.

LLMs are effective at structured proposal generation, but applications still need explicit mechanisms for enforcing constraints and managing workflow state. The validator is not the model re-checking its own output — it is a deterministic Python function that either accepts or rejects a generated itinerary based on domain rules.

---

## Single LLM Call vs. Cartena

**Without a workflow:**

```
User Request → Prompt → LLM → Output
```

The model might generate a 6-day trip when 7 were requested, repeat the same restaurant across days, or suggest a ground route between cities separated by an ocean. There is no gate between what the model returns and what the user sees.

**With Cartena's workflow:**

```mermaid
flowchart LR
    U([User]) --> CTX[Context\nResolution]
    CTX --> CON[Constraint\nAnalysis]
    CON --> TRP[Transport\nResearch]
    TRP --> RAG[Knowledge\nRetrieval]
    RAG --> SLM[Local SLM\nGeneration]
    SLM --> PRS[Parse &\nOptimize]
    PRS --> VLD{Validate}
    VLD -->|Pass| ACC([Accept])
    VLD -->|Fail| RPR[Targeted\nRepair]
    RPR --> SLM
```

---

## What the LLM Does vs. What Python Does

| Responsibility | LLM | Python |
|---|:---:|:---:|
| Natural-language interpretation of preferences | ✓ | |
| Structured itinerary proposal (JSON) | ✓ | |
| POI and activity suggestions | ✓ | |
| Repair instruction execution | ✓ | |
| Constraint map construction | | ✓ |
| JSON extraction and schema validation | | ✓ |
| Duration consistency enforcement | | ✓ |
| Duplicate venue detection | | ✓ |
| Budget adherence checks | | ✓ |
| Geographic activity clustering (K-Means / TSP) | | ✓ |
| Travel leg construction | | ✓ |
| Day-to-city allocation | | ✓ |
| Workflow state transitions | | ✓ |
| Repair targeting (which days to regenerate) | | ✓ |
| SQLite persistence | | ✓ |

---

## Architecture

```mermaid
flowchart TB
    FE["React Frontend\nSSE consumer"]
    API["FastAPI API\nStreamingResponse"]
    APP["Application Layer\nState Graph / Use Cases"]
    DOMAIN["Domain Layer\nTripContext · ConstraintMap · Itinerary"]

    OLLAMA["Ollama\nLocal SLM + Embeddings"]
    CHROMA["ChromaDB\nVector Store"]
    SQLITE[("SQLite\nPersistence")]
    WIKI["WikipediaProvider\nFallback knowledge"]
    TRANS["Transport Registry\n22 countries"]

    FE <-->|SSE + REST| API
    API --> APP
    APP --> DOMAIN
    DOMAIN --> APP

    APP --> OLLAMA
    APP --> CHROMA
    APP --> SQLITE
    APP --> WIKI
    APP --> TRANS
```

**Architecture boundaries:** The domain layer (`TripContext`, `ConstraintMap`, `Itinerary`, `Day`, `TravelLeg`) has no dependency on infrastructure. The application layer coordinates the workflow through ports (`ILLMClient`, `IVectorStore`, `IEmbeddingClient`). Infrastructure adapters implement those ports. The local model is swappable without changing business logic.

---

## The Planning Workflow

```mermaid
flowchart LR
    R([Resolver])
    CA([Constraint\nAnalysis])
    TR([Transport\nResearch])
    PL([Planner])
    RET([Retriever])
    GEN([Generator])
    PAR([Parser])
    OPT([Optimizer])
    VAL([Validator])
    REP([Repair])
    FIN([Finalize])

    R --> CA --> TR --> PL --> RET --> GEN --> PAR --> OPT --> VAL

    VAL -->|PASS| FIN
    VAL -->|FAIL · attempts remaining| REP
    REP -->|targeted repair prompt| GEN
    VAL -->|FAIL · attempts exhausted| ERR([Error])
```

| Node | What it does |
|---|---|
| **Resolver** | Looks up each destination in a destination registry to obtain geographic coordinates and grounding text |
| **Constraint Analysis** | `constraint_map_svc.build()` — pure Python computation deriving budget level, expected-day mapping, and constraint parameters from the `TripRequest` |
| **Transport Research** | Builds deterministic `TravelLeg` objects between destinations; queries `country_registry.py` for official rail/bus providers; falls back to heuristic leg estimation for unsupported countries |
| **Planner** | Calls any configured online adapters (weather stubs) to collect supplementary context; emits the first SSE stage event |
| **Retriever** | Queries ChromaDB with cosine similarity; falls back to `WikipediaProvider` for destinations with no local KB coverage |
| **Generator** | Builds a RAG-augmented prompt combining retrieved context, transport facts, and constraint map; streams token-by-token via SSE; on repair passes, appends the `ViolationReport` as a correction instruction |
| **Parser** | Runs JSON sanitization and Pydantic validation on raw LLM output; on repair passes, merges regenerated days back into the preserved valid segments |
| **Optimizer** | Applies K-Means clustering and a Traveling Salesperson heuristic to reorder activities within each day geographically |
| **Validator** | Runs `ItineraryValidator.validate()` — deterministic Python, no LLM |
| **Repair** | Reads `ViolationReport.target_days`, calls `to_repair_prompt()`, increments repair counter; the actual regeneration happens in the next Generator pass |
| **Finalize** | Persists the approved `Itinerary` to SQLite; emits the terminal `done` event |

---

## Validation

The `ValidatorNode` runs a deterministic `ItineraryValidator` — a pure Python class with no LLM involvement. Validation is a hard gate: an itinerary either passes all checks or is sent to repair.

**Enforced constraints:**

- **Duration matching** — `len(itinerary.days)` must exactly equal `expected_days` from the constraint map
- **Duplicate venue detection** — a `seen_venues` set is maintained across all days; normalized venue names that appear twice trigger a hard violation
- **Budget adherence** — for configured currency limits, numeric cost estimates are regex-parsed and compared against daily limits; for `BudgetLevel.LOW`, luxury keyword patterns are scanned in activity text
- **Geographic route check** — Haversine formula on any available `lat/lon` coordinates flags days exceeding ~150km of local transit, or morning/evening co-located with a far afternoon (zig-zag)
- **Transport mode check** — for legs flagged `is_international`, the generated text is checked for land transport suggestions without a flight/airport reference
- **Day completeness** — days with all three slots empty fail immediately

*What the validator does not currently enforce:* geographic identity of POIs (guaranteeing a suggested venue is actually in the expected city). Strict string matching on city names produces too many false positives with neighborhood names and sub-districts. This is documented as a known limitation.

---

## Targeted Repair

```mermaid
flowchart TD
    GEN[Generator] --> PAR[Parser]
    PAR --> VAL[Validator]
    VAL -->|All checks pass| FIN([Finalize])
    VAL -->|Hard violation detected| VR[ViolationReport\ntarget_days identified]
    VR --> RP[Repair Node\nto_repair_prompt]
    RP --> ST[state.repair_prompt set\nstate.original_itinerary saved\nrepair_attempts incremented]
    ST -->|if attempts < MAX_REPAIR_ATTEMPTS| GEN
    ST -->|if attempts exhausted| ERR([Error — generation failed])

    GEN -->|repair pass| PAR2[Parser\nmerge regenerated days\ninto valid segments]
    PAR2 --> VAL
```

`MAX_REPAIR_ATTEMPTS = 3` — each city segment gets up to 3 repair passes after the initial generation. If the repaired output still fails after all attempts are exhausted, the workflow terminates with an error for that segment.

The repair is segment-targeted: `ViolationReport.target_days` identifies which days failed. The `Parser` merges only those regenerated days back into the preserved valid portions of the itinerary. Days that passed the initial validation are not discarded.

---

## Multi-City Planning

For requests with multiple destinations, the workflow allocates days per city, builds travel legs, and generates each city segment independently before merging.

**City-by-city generation loop:**

```mermaid
sequenceDiagram
    participant Core
    participant Segment as City Segment Loop
    participant Gen as Generator
    participant Val as Validator
    participant Merge as Merged Itinerary

    Core->>Segment: Istanbul (2 days)
    Segment->>Gen: generate
    Gen->>Val: validate
    Val-->>Merge: append valid days

    Core->>Segment: Kyoto (3 days)
    Segment->>Gen: generate
    Gen->>Val: validate
    Val-->>Merge: append valid days

    Core->>Merge: finalize complete itinerary
```

**Transport registry:** `country_registry.py` maps official rail and bus providers for 22 countries, including Turkey (TCDD), Germany (Deutsche Bahn), France (SNCF), Japan (HyperDia), United Kingdom (Trainline), Italy (Trenitalia), Spain (Renfe), and 15 others. For destinations outside the registry, a heuristic fallback is used — transport estimates are not based on a live routing API and cannot be guaranteed.

---

## Knowledge Retrieval (RAG)

```mermaid
flowchart LR
    DEST([Destination]) --> RET[Retriever]

    RET --> CHR[(ChromaDB\nLocal Vector Store)]
    CHR -->|cosine similarity\ncity_key filter\ntop-K chunks| MRG[Merged\nContext]

    RET --> WKP{ChromaDB\nmiss?}
    WKP -->|yes| WIKI[WikipediaProvider\nFallback]
    WIKI -->|dynamic context| MRG

    MRG --> PB[Prompt Builder]
    PB --> GEN[Generator]
```

Embeddings are produced by `nomic-embed-text` (768-dim) running locally via Ollama. ChromaDB applies a `city_key` metadata filter before the cosine similarity search. Retrieved chunks are truncated to 250 characters and prefixed with their source label before injection into the generation prompt.

*Retrieval provides additional destination-specific context to the generation step. It does not guarantee factual correctness of the generated itinerary.*

---

## Microsoft & Local AI Context

Cartena is developed as a project exploring agentic workflows with Small Language Models in a Microsoft-oriented local AI context.

**Model abstraction:** The `OllamaLLMAdapter` implements an `ILLMClient` port. The application layer interacts only with the port — not with Ollama-specific APIs. This allows different model runtimes to be substituted without changing business logic. The current default model is `phi4-mini:latest`.

**Local-first execution:** Core orchestration, constraint analysis, parsing, validation, optimization, and persistence run without external network dependencies. LLM inference and embeddings run through Ollama locally.

**Optional network dependencies:** `WikipediaProvider` and any configured weather adapters require network access. The system degrades gracefully when these are unavailable — the Wikipedia fallback is only invoked when ChromaDB has no local coverage for a destination.

This architecture reflects a design intent: keep core domain and orchestration logic independent of any specific cloud provider or hosted model service.

---

## Quality Assurance (QA)

Cartena's integrity is protected by a suite of **14 test modules** across the domain, application, and infrastructure layers. 

| Test Type | What it Prevents |
|---|---|
| **Domain Tests** | Ensures rules like `ItineraryValidator` and `ConstraintMap` behave deterministically. E.g., verifying that a 7-day trip strictly outputs 7 days, or that a user prompt asking for luxury dining properly triggers high-budget checks. |
| **Parser Tests** | Defends against LLM formatting hallucinations. Ensures the application extracts a valid `Itinerary` structure even if the model injects markdown wrappers or broken JSON nodes. |
| **State Graph Tests** | Verifies routing logic (e.g., `RepairNode` correctly decrements attempt counts and fails gracefully if `MAX_REPAIR_ATTEMPTS` is exceeded). |

*Tests are executed via `pytest tests/`.*

---

## Engineering Trade-offs

**Deterministic validation vs. latency**
A failed validation cycle incurs the cost of targeted LLM repair passes. With `MAX_REPAIR_ATTEMPTS = 3`, each segment gets up to 3 repair passes to resolve constraints deterministically before graceful exhaustion. This is deliberate: the system prioritizes constraint satisfaction over returning an unverified plan.

**Segment-scoped generation vs. full-trip coherence**
Each city segment is generated, validated, and merged independently. This makes validation tractable and allows targeted repair without regenerating the full itinerary, but narrative continuity across segments depends on shared context injection rather than a single end-to-end generation pass.

**Live OSM/Overpass Discovery vs. Cache**
POI data is discovered live via OpenStreetMap Overpass API with multi-mirror failover and cached locally in SQLite for fast offline access.

**Local inference vs. hosted model quality**
Running inference through Ollama (Phi-4-mini) allows complete offline operation without cloud API dependencies.

---

## Known Capabilities & Design Boundaries

- Live POI and venue discovery is backed by OpenStreetMap Overpass with multi-mirror fallback and local SQLite caching
- Transportation leg estimates are computed using distance geodesics and country transport registries
- Knowledge retrieval leverages local ChromaDB (nomic-embed-text embeddings) with Wikipedia live fallback
- `MAX_REPAIR_ATTEMPTS = 3` — deterministic multi-pass repair resolving city mismatches, duplicates, and impossible schedules
- Built-in HITL (Human-in-the-Loop) resolution cards for budget and itinerary decision checkpoints
- Full Observability telemetry: latencies, token counts, TTFT, validation diagnostics, provider health, and evaluation reports

---

## Evaluation

Cartena's architecture is benchmarked against a zero-shot LLM approach across a dataset of 150 diverse multi-city itineraries. The focus is on constraint adherence, generation latency, and geographic fidelity.

### 1. Validation & Targeted Repair Efficiency

The deterministic validator acts as a hard gate. The chart below illustrates how targeted repair recovers failed generation attempts without full regeneration, categorized by specific constraints.

![Cartena Repair Impact](docs/images/cartena_repair_impact.png)

* **Constraint Complexity:** Localized constraints (like correct duration or duplicate venues) are easily fixed by the targeted repair loop. Complex constraints (like keeping a strict budget across multiple activities) often require more structural changes than a single repair pass allows.
* **Repair Recovery:** The targeted repair loop (`MAX_REPAIR_ATTEMPTS=3`) successfully recovers a significant portion of initially failed segments by feeding explicit `ViolationReports` back into the prompt.

### 2. RAG Pipeline Fidelity

Retrieval-Augmented Generation (RAG) is critical for multi-city suppression of geographic hallucinations.

![Cartena RAG Fidelity](docs/images/cartena_rag_fidelity.png)

* **Factual Grounding:** The hybrid approach (local ChromaDB + Wikipedia fallback) yields a 2.2x improvement in context fidelity over the parametric memory of a base SLM.
* **Multi-City Scaling:** Without RAG and deterministic validation, geographic hallucinations compound geometrically as the number of destinations in an itinerary increases. Cartena keeps these errors strictly bounded.

### 3. Parser Robustness (LLM Formatting Tolerance)

LLMs, especially local SLMs, frequently inject markdown blocks (````json ... ````) or conversational preamble before outputting structured JSON. Cartena's parser is designed to be highly fault-tolerant.

![Cartena Parser Robustness](docs/images/cartena_parser_robustness.png)

* **Regex Fallback Extraction:** Even if the model wraps the output in markdown or conversational text (35% of the time), the Regex fallback successfully extracts the core JSON object.
* **Catastrophic Syntax Failure:** Only ~3% of generations result in a completely malformed JSON structure (e.g., missing brackets) that forces a targeted repair loop specifically for syntax correction. 100% of these are recovered.

---

## Testing

```bash
pytest
```

- `tests/domain/` — validator rules, constraint map, parser
- `tests/application/` — routing logic, repair loop behavior
- `tests/integration/` — API contract, SSE event sequence

---

## Project Structure

```
cartena/
├── backend/
│   ├── api/                        # FastAPI routers, Pydantic request/response schemas
│   ├── application/
│   │   ├── ports/                  # ILLMClient, IVectorStore, IEmbeddingClient, ...
│   │   ├── services/               # TransportResearchService, KnowledgeService
│   │   └── use_cases/
│   │       └── state_graph/        # core.py, nodes.py, router.py, state.py, resolver_node.py
│   ├── domain/
│   │   ├── models/                 # TripRequest, TripContext, Itinerary, Day, TravelLeg
│   │   └── services/               # ItineraryValidator, ConstraintMap, PromptBuilder, Parser
│   ├── infrastructure/
│   │   ├── embeddings/             # OllamaEmbeddingAdapter (nomic-embed-text)
│   │   ├── llm/                    # OllamaLLMAdapter
│   │   ├── transport/              # country_registry.py
│   │   └── vector_store/           # ChromaDB adapter
│   └── core/
│       └── container.py            # Dependency injection wiring
├── frontend/                       # React + TailwindCSS, SSE consumer
├── tests/
├── scripts/
│   └── evaluate_agent.py           # Evaluation harness
└── docs/
    ├── CARTENA_ARCHITECTURE.md
    └── CARTENA_ARCHITECTURE_AUDIT.md
```

---

## Quick Start

### Prerequisites

- Python 3.10+
- Node.js
- [Ollama](https://ollama.com/) running locally

```bash
ollama pull phi4-mini
ollama pull nomic-embed-text
```

### Backend

```bash
git clone https://github.com/SuhedaNur4/Cartena-Agentic-Travel-Engine-Microsoft
cd Cartena-Agentic-Travel-Engine-Microsoft

python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS / Linux

pip install -r requirements.txt
cp .env.example .env
python -m uvicorn backend.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

### Ollama

```bash
# Separate terminal
ollama serve
```

---

## Stack

**Backend:** Python 3.10+, FastAPI, Pydantic, aiosqlite, pytest  
**AI / RAG:** Ollama, ChromaDB, nomic-embed-text  
**Frontend:** React, TailwindCSS (SSE streaming)
