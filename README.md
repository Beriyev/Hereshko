# Hereshko

Hereshko is a local study and research workspace. Organize documents and web pages into notebooks, then ask questions and inspect the source passages and figures behind each answer.

**Current scope: V1.** The application uses RAG with hybrid retrieval.

## What V1 includes

### Notebook workspace

- Create, browse, search, sort, and rename notebooks from the notebook library.
- Open a notebook with its own indexed sources and chat workspace.
- Upload files through the picker or drag and drop.
- Add a single web page by URL.
- Inspect source previews and the retrieved text behind citation buttons.
- Remove one source or all sources from a notebook; removal deletes its indexed chunks and stored source records.
- Generate and refresh an introductory notebook overview from stored source previews.
- Use a monochrome interface with animated notebook navigation, loading indicators, answer reveals, and layouts for different screen sizes.

### Notebook chat

L1 retrieves and reranks passages from the open notebook, then generates a cited answer with recent conversation context. The frontend still contains an L2 research panel. The current FastAPI app exposes L1, and L2 research, website crawling, and YouTube ingestion are unavailable through the current app.

### Citations and formatted answers

- Answers use numbered citation markers such as `||[1]||`, which the frontend renders as buttons.
- Citation records include the retrieved text, source name and type, and available page, paragraph, slide, timestamp, or URL information.
- Citation buttons open a preview of the supporting chunk.
- Markdown is rendered through Marked and sanitized through DOMPurify; KaTeX renders supported math expressions.
- Markdown tables and sanitized HTML tables display with clear headers, row shading, borders, and horizontal scrolling. Table scroll regions are keyboard focusable.
- Formatted answers, including tables, render during the reveal animation. Answer prompts request Markdown tables rather than ASCII grids or tables inside code fences.

Relevant PDF and PPTX figures can appear inline in live L1 answers. The model receives a searchable description and an image marker, and the browser loads the original crop when its IDs match the answer’s image mapping.

### GraphWeaver mind maps

GraphWeaver uses the configured OpenRouter study model to turn a selected notebook source into a mind map of its central topic, main themes, and subtopics. It reads the complete persisted extraction and requests structured output matching the Pydantic `MindMap` schema.

- Open **Graphweaver** in the notebook workspace, choose a source, and click **Generate map**.
- Explore a top-down map with main themes in a row and subtopics stacked in compact columns below them.
- Expand or collapse branches using the buttons at the outgoing connectors. White connector lines stop at the final note in each branch.
- Select a node to read its summary and create a question for **Ask Hereshko**.
- Scroll or click and drag the background or a node to pan. Use **Ctrl/Command + scrollwheel** or the zoom buttons to zoom; **Fit** restores an overview.
- The map follows the monochrome theme, with progressively lighter node backgrounds at deeper levels, centered labels, and boxes that grow to fit longer text.
- Generation shows three animated dots; node reveals, branch movement, and zoom animate while respecting reduced-motion preferences.
- **Regenerate** requests a fresh map. Maps are cached by source in the open page and cleared when the page reloads.

Map generation currently uses one source at a time. Sources added before extraction persistence was introduced must be uploaded or added again before generating a map.

## TestWeaver practice

TestWeaver supports objective MCQ tests and subjective written tests. The OpenRouter study model extracts detailed topics from the selected source, including summaries and key points, and is prompted to place related topics next to one another. Topic JSON is cached in backend memory by source and model and reused across tests. Expected subjective answers use the notebook's existing L1 retrieval pipeline, with numbered citation markers removed before returning them.

Each question uses the following selection process:

- A roll from 1 to 10 selects multiple topics on 1–3; otherwise it selects one random topic.
- For multiple-topic selection, another roll chooses two topics 60% of the time and three topics 40% of the time, limited by the number available.
- Selection starts at a random topic. Forward and backward pointers choose neighboring topics with a 50/50 direction roll. Pointers stay within the array, and selection switches direction when one side is exhausted, without repeating a topic.
- Both question generators receive a JSON array of the selected topics. Questions using multiple topics are prompted and classified as hard. Single-topic questions are classified by reasoning: easy for basic recall or explanation, medium for relationships or comparisons, and hard for synthesis or multiple reasoning steps.
- Question scope and answer or explanation depth are prompted to match the supplied content and cover each selected topic meaningfully.

A shared `spent_questions` list holds the 10 most recent successfully generated question texts across both modes and all sources. Each question prompt includes this list and asks the model to avoid identical or similar questions. This reduces repetition but does not guarantee uniqueness. Topic ordering by similarity is also a prompt instruction, rather than a validated grouping.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `POST` | `/testweaver/objective/generate` | Generate MCQs from a source |
| `POST` | `/testweaver/subjective/generate` | Generate written questions and expected answers |
| `POST` | `/testweaver/objective/submit` | Check selected option strings |
| `POST` | `/testweaver/subjective/submit` | Evaluate written answers |

Open **Testweaver** in Studio, select a source, choose objective or subjective questions, and generate a test. Difficulty badges use green for easy, yellow for medium, and red for hard. Answer every question, then click **Check answers** to see scores out of 10, explanations, and improvement points. Expected subjective answers can be expanded after checking.

Generation uses query parameters `document_id`, `notebook_id`, and `number_of_questions`. Objective tests accept 1–10 MCQs; subjective tests accept 1–3 questions. Objective questions include four options, the exact `correct_option` string, and an explanation. Subjective generation returns `[question, expected_answer]` pairs. All answers are available to the frontend, which controls when feedback is displayed.

Objective submission sends JSON `question_list` and `provided_answers_list`; subjective submission sends `pairs_list` and `answer_list`. Both return result lists containing correctness, a score out of 10, and optional improvement points or an MCQ explanation. The UI shows the mean question score. Failed checks preserve answers for retrying.

Tests stay in the open page's memory and survive closing and reopening the panel. Reloading the page clears them. Testweaver does not persist tests. Backend topic caches and the spent-question list reset when the backend restarts. The interface matches the site's serif headings and monochrome styling, with difficulty colors, subtle button press animations, three loading dots, staggered question slides, and animated feedback while respecting reduced-motion preferences. Generation displays “Generating your test. This may take a while.” Results requiring improvement display “Needs improvement.”

## Supported sources

| Source | Current extraction path | Position metadata |
| --- | --- | --- |
| `.txt` | UTF-8 text | No page or paragraph positions |
| `.pdf` | Docling extracts text, headings, tables, and figures with OCR available | Page number when available |
| `.docx` | python-docx extracts paragraphs and flattens table cells into text | No page or paragraph positions |
| `.pptx` | Docling reads slide content and embedded pictures. LibreOffice renders native charts when available. | Slide number when available |
| Website: scrape | Fetch one page and extract its main text with Trafilatura | Source URL |

Website fetching starts with HTTP requests. A Playwright Chromium fallback is used when the returned page has no visible text after removing non-content tags; it is not a universal fallback for every JavaScript-heavy site or failed request.

Uploads are stored first, then extracted and indexed. For PDF and PPTX, Hereshko sends available figure crops to OpenRouter for descriptions and saves the crops as PNGs. A figure that receives an OpenRouter 402 keeps its original caption or a generic label. PDF formula enrichment is enabled in Docling. The application still needs to preserve the generated LaTeX during normalization.

## Architecture

```mermaid
flowchart TB
    frontend["Frontend · HTML / CSS / JavaScript"] --> api["FastAPI"]

    subgraph ingestion["Source ingestion"]
        extract["Extract and normalize"] --> chunk["Chunk text"]
        chunk --> embed["Embed child chunks · Qwen3"]
    end

    subgraph storage["Storage"]
        documents[("Persisted document JSON and figures")]
        vectors[("Weaviate · chunks and embeddings")]
        metadata[("SQLite · notebooks and source metadata")]
    end

    subgraph chat["L1 chat"]
        query["Embed query"] --> retrieve["Hybrid retrieval"]
        retrieve --> rerank["Rerank children and load parents"]
        rerank --> answer["OpenRouter · cited answers"]
    end

    subgraph studio["Studio"]
        graphweaver["GraphWeaver · OpenRouter mind maps"]
        tests["TestWeaver · OpenRouter topics and questions"]
    end

    api --> extract
    api --> query
    api --> graphweaver
    api --> tests
    api <--> metadata
    extract --> documents
    embed --> vectors
    embed --> metadata
    vectors --> retrieve
    documents --> graphweaver
    documents --> tests
    tests -. "Subjective expected answers use L1" .-> query
    answer --> frontend
    graphweaver --> frontend
    tests --> frontend
```

### TestWeaver generation and checking

```mermaid
flowchart TD
    source["Selected source"] --> cache{"Topics cached?"}
    cache -- "No" --> extract["OpenRouter · detailed ordered topics"]
    extract --> topics["Topic JSON · backend memory"]
    cache -- "Yes" --> topics
    topics --> roll{"Roll 1–10"}
    roll -- "4–10" --> single["One random topic"]
    roll -- "1–3" --> multiple["Two topics: 60% · three topics: 40%\nForward / backward neighbor selection"]
    single --> prompt["Question prompt · topics array"]
    multiple --> prompt
    history["Last 10 spent questions"] --> prompt
    prompt --> question["OpenRouter · objective or subjective question\nMultiple topics classified as hard"]
    question -- "Append question; keep last 10" --> history
    question --> objective["MCQ options, correct option, explanation"]
    question --> subjective["L1 · expected written answer"]
    objective --> choices["Compare submitted option text"]
    subjective --> grading["OpenRouter · compare written answer"]
    choices --> results["Results · correctness and score out of 10\nExplanation or improvement points"]
    grading --> results
```

### Current retrieval defaults

| Component | Configuration in the code |
| --- | --- |
| Chunking | Parent passages target 1,500 tokens and preserve whole blocks. Text children target 256 tokens with zero overlap. Tables are indexed as individual children. |
| Token counting | `Qwen/Qwen3-Embedding-4B` tokenizer |
| Embeddings | `Qwen/Qwen3-Embedding-4B` in 4-bit precision, with normalized vectors truncated to 1,024 dimensions |
| Query embeddings | The embedding model’s `query` prompt |
| Vector store | Local Weaviate `ParentChunks` and `ChildChunks` collections |
| Hybrid search | Keyword and vector search with `alpha=0.6`, filtered by notebook ID |
| L1 context | Retrieve up to 30 children, keep at most three per parent before reranking with `jinaai/jina-reranker-v3.5`, then load up to three distinct parents |
| Answer model | `OPENROUTER_CHAT_MODEL` defaults to `deepseek/deepseek-v4.1-flash-1017` |

Embedding inputs include the source title and child text. Parent passages carry the original blocks and source locations. After indexing, the application persists the extracted document and saves its source record.

### Storage and session lifetime

- **SQLite:** `data/hereshko.db` stores notebook records, source metadata, and the first 2,000 characters of each source as a preview.
- **Weaviate:** the Docker volume `weaviate_data` stores chunk text, embeddings, and citation position metadata.
- **Conversation context:** SQLite stores a recent exchange window and summaries. The frontend keeps its session ID in browser session storage. Image mappings are returned with live answers.
- **Notebook overviews:** saved in SQLite and invalidated when sources change.
- **Persisted extractions:** `data/persist/<document_id>/document.json` stores normalized text and metadata after indexing succeeds. Figure crops live beside it in `images/<block_id>.png`. Source deletion currently leaves these files on disk.
- **Mind maps:** cached in frontend memory for the open page; generated maps are not saved to the backend.
- **TestWeaver:** tests and answers are held in frontend memory. Topic JSON is cached in backend memory by source and model; a shared list keeps the last 10 generated questions for repetition avoidance. Neither is persisted.
- **Prepared sources:** uploads and extracted website text stay in `data/prepared_sources/<source_id>/` alongside `source.json`.

## Local setup

The bundled launcher targets Windows and PowerShell. Python dependencies are defined in `pyproject.toml` and locked in `uv.lock`; `requirements.txt` is currently empty.

### Prerequisites

- Python 3.11 for the project environment and `uv` for dependency management.
- Docker Desktop with Docker Compose.
- An OpenRouter API key for chat, figure descriptions, notebook overviews, GraphWeaver, and TestWeaver.
- LibreOffice for rendering native PowerPoint charts as images.
- Playwright Chromium for the website rendering fallback.
- Internet access for initial model downloads, remote model calls, website research, and YouTube processing. The frontend also loads formatting libraries from a CDN.

The PDF converter and reranker select CUDA when available. The embedding model uses automatic device placement.

### Configure the environment

Create or edit `.env` in the repository root. A minimal configuration is:

```dotenv
OPENROUTER_API_KEY=your_openrouter_api_key
```

Useful optional settings and their current defaults:

```dotenv
OPENROUTER_CHAT_MODEL=deepseek/deepseek-v4.1-flash-1017
OPENROUTER_STUDY_MODEL=google/gemini-3.5-flash-lite
```

Restart the backend after changing settings. The current Weaviate client uses `connect_to_local()`; changing `WEAVIATE_URL` alone does not redirect that connection.

### Install dependencies

From the repository root:

```powershell
uv sync --locked
uv run playwright install chromium
```

The Windows dependency configuration includes CUDA builds of PyTorch. The first startup and first ingestion can take longer while models download and initialize.

### Start the application

Open Docker Desktop and wait until it is running, then execute:

```powershell
.\start.ps1
```

The launcher syncs dependencies, adds installed CUDA runtime directories to the process environment, starts the Compose services, launches the API and frontend in separate PowerShell windows, and opens the app. Its frontend command uses the Windows `py` launcher.

| Service | Address |
| --- | --- |
| Frontend / notebook library | http://localhost:4173 |
| FastAPI | http://localhost:8000 |
| Interactive API documentation | http://localhost:8000/docs |
| Weaviate HTTP | http://localhost:8080 |
| Weaviate gRPC | localhost:50051 |

For manual startup, run Compose from the root and keep each long-running command in a separate terminal:

```powershell
docker compose up -d
uv run uvicorn app.main:app --reload --port 8000
uv run python -m http.server 4173 --directory frontend
```

On Windows, `start.ps1` starts the local stack. The API entry point is `app.main:app`.

To stop manually launched servers, press Ctrl+C in their terminals. To stop the launcher processes, close their server windows. Stop the containers with `docker compose down`, which retains the named data volume.

## Using Hereshko

1. Open the frontend and create or select a notebook.
2. Upload files or add a web page with the scrape control.
3. Wait for indexing to complete and check the source cards for errors.
4. Read or refresh the introductory overview.
5. Ask a question in L1 and open the numbered citations to inspect supporting text. Relevant figures may appear in the answer.
6. Open **GraphWeaver**, select a source, and generate a mind map. Expand its branches, inspect concept summaries, or send a concept’s prompt to chat.

The notebook library supports search, sorting, creation, and renaming. The workspace title is also editable. Source deletion updates both the notebook metadata and the vector index.

## YouTube downloader development reference

The repository contains a downloader and transcription implementation for development. The current app exposes file and web-page ingestion routes.

Public videos are attempted without browser cookies. Keep `YT_PLAYER_CLIENT` empty to use yt-dlp defaults. The dependency includes the JavaScript solver through `yt-dlp[default]`, and the runtime defaults to Deno. Set `YT_DENO_PATH` if the executable is not found automatically.

Configured cookies are tried only after a download error indicates authentication is required. For a signed-in Opera GX session on Windows:

```dotenv
YT_COOKIES_BROWSER=opera-gx
```

The project maps Opera GX to its standard Windows profile location. Other supported browser sources include Chrome, Edge, Firefox, Brave, Chromium, Opera, Vivaldi, Whale, and Safari on macOS, subject to yt-dlp and platform support.

| Setting | Purpose |
| --- | --- |
| `YT_COOKIES_BROWSER` | Browser used for the authentication retry |
| `YT_COOKIES_PROFILE` | Specific profile name or path |
| `YT_COOKIES_FILE` | Exported Netscape-format cookie file; takes precedence over browser extraction |
| `YT_COOKIES_KEYRING` | Optional Linux Chromium keyring |
| `YT_COOKIES_CONTAINER` | Optional Firefox container |
| `YT_PLAYER_CLIENT` | Optional comma-separated client override for unauthenticated attempts |
| `YT_JS_RUNTIME` / `YT_DENO_PATH` | JavaScript runtime and optional Deno executable path |

Cookies must be available on the machine running the backend. A locked browser database or OS encryption can prevent extraction; closing the browser or using an exported cookie file may help. Keep API keys and cookie files outside version control. Empty cookie settings leave ingestion unauthenticated.

## API reference

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/notebooks` | List notebooks |
| `POST` | `/notebooks` | Create a notebook with a JSON `title` |
| `GET` | `/notebooks/{notebook_id}` | Read notebook details |
| `PATCH` | `/notebooks/{notebook_id}` | Rename a notebook with a JSON `title` |
| `GET` | `/notebooks/{notebook_id}/sources` | List indexed source records and metadata |
| `DELETE` | `/notebooks/{notebook_id}/sources/{document_id}` | Remove one source |
| `DELETE` | `/notebooks/{notebook_id}/sources` | Remove all sources in a notebook |
| `POST` | `/notebooks/{notebook_id}/summary` | Generate an introductory overview |
| `POST` | `/notebooks/{notebook_id}/mindmap` | Generate a map from a notebook source using a JSON `document_id` |
| `POST` | `/sources/prepared/upload` | Store a file with multipart `file` and `notebook_id` |
| `POST` | `/sources/prepared/website` | Fetch and store one page with form `url` and `notebook_id` |
| `POST` | `/sources/prepared/{source_id}/extract` | Extract and index a prepared source |
| `GET` | `/sources/prepared/{source_id}/images/{block_id}` | Return the saved figure as PNG |
| `POST` | `/chat/l1` | Return an answer, citations in `sources`, and an `images` mapping |

Example mind-map request body:

```json
{
  "document_id": "your-document-id"
}
```

The document must belong to the notebook in the URL. The response is `{"nodes": [...]}`, with each node containing `id`, `parent_id`, `title`, and `summary`. Missing persisted content returns HTTP 409; OpenRouter quota limits return 429, temporary unavailability returns 503, and timeouts return 504. Other generation errors include a readable `detail` message for the frontend.

Example L1 request:

```json
{
  "notebook_id": "your-notebook-id",
  "query": "Compare the approaches described in my sources.",
  "session_id": "optional-session-id",
  "mode": "l1"
}
```

Figure references use `|image|<source_id>:<block_id>|/image|`. The `images` dictionary maps block IDs to source IDs. The browser uses that mapping to resolve a marker to the PNG endpoint.


## Project layout

```text
app/
  api/                 Chat, ingestion, notebook, and GraphWeaver routes
  clients/             External service connections
  core/                Documents, chunks, notebooks, conversations, errors
  schemas/             API request and response models
  services/
    ingestion/         Source extractors and indexing
    rag/               Chunking, embeddings, retrieval, reranking, and citations
    scraper/           HTTP/browser fetching, extraction, crawling
    video/             YouTube audio download and transcription
    graphweaver/       OpenRouter mind-map generation from persisted sources
  storage/             SQLite metadata, extracted document JSON, overview cache
  main.py              FastAPI entry point
frontend/              Static notebook library and workspace
data/                  Local SQLite database and persisted extractions
tests/                 Regression tests, smoke scripts, retrieval benchmarks
docker-compose.yml     Weaviate service
pyproject.toml         Python dependencies and uv index configuration
uv.lock                Dependency lockfile
start.ps1              Windows development launcher
```

## Development and checks

Run commands from the repository root. Targeted Python regression checks include:

```powershell
uv run python -m unittest tests.test_citations tests.test_l1
uv run python -m unittest tests.test_notebook_routes tests.test_notebook_summary tests.test_summary_generation
uv run python -m unittest tests.test_chunker
```

These tests use mocks and temporary databases where implemented, but imports still require the project dependencies and model configuration. The chunker test sets Hugging Face offline mode and requires the Qwen tokenizer to be cached already.

Frontend regression checks use Node.js and its built-in test utilities, with no frontend package installation:

```powershell
node tests/test_notebook_frontend.cjs
node tests/test_notebook_streaming.cjs
```

Browser checks use Playwright Chromium and fixture API responses to verify citation previews, inline figures, and GraphWeaver:

```powershell
uv run python -m tests.test_citation_frontend
uv run python -m tests.test_graphweaver_frontend
```

They cover generation requests, loading-dot visibility, compact layout, nested connectors, label sizing and centering, depth shading, branch controls, scrolling, zoom, dragging, retries, cached maps, mobile layout, and reduced motion. The check also writes preview screenshots to a temporary directory.

The repository also contains scraper checks, live ingestion smoke scripts, and read-only retrieval benchmarks. Live smoke scripts can create indexed sample data and require running services. The benchmark modules use existing indexed sources and local models; they measure dense retrieval rather than the full hybrid retrieval and answer pipeline.

```powershell
uv run python -m tests.benchmark_chunking
uv run python -m tests.benchmark_retrieval_counts
```


## Current limits

- PDF and PPTX figure coverage depends on the items Docling detects and the crops it can produce. Formula blocks are currently skipped during normalization.
- DOCX and web-page ingestion produce text blocks and do not extract figures.
- Notebook overviews use only the first 2,000 characters of each source. They are introductory context, not exhaustive summaries.
- Live L1 responses contain the image mapping. Saved conversation context keeps the answer text and omits the mapping.
- Citation instructions guide model output; they are not an independent factual verification system.
- GraphWeaver generates a single-source hierarchy. Node summaries do not include individual evidence citations, and sending a prompt to chat uses the existing notebook chat retrieval.
- GraphWeaver sends the complete extracted source in one OpenRouter request; very large documents must fit the configured model's input limit. Maps are not persisted across page reloads.
- Noteweaver and authentication scaffolding do not currently expose implemented application features. The app is a local development workspace without account access controls.
- The provided Compose deployment enables anonymous Weaviate access and is intended for local development.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Launcher stops at the Docker check | Start Docker Desktop and wait for `docker info` to succeed. |
| Retrieval or indexing cannot connect | Check `docker compose ps` and the Weaviate logs; confirm HTTP port 8080 and gRPC port 50051 are available. |
| Chat or overview generation fails | Check `OPENROUTER_API_KEY`, configured model access, and the backend error output. |
| GraphWeaver reports no saved extracted content | Upload the file or add the web page again, then select the new source. |
| GraphWeaver generation fails | Check `OPENROUTER_API_KEY` and `OPENROUTER_STUDY_MODEL`. For 429, check quota; for 503 or 504, retry later. Restart the backend after configuration changes. |
| GraphWeaver still shows an older layout | Hard-refresh the frontend with Ctrl + Shift + R, then reopen the map. |
| Native PPTX charts are missing from figure results | Check that LibreOffice is installed and that Docling can locate it. |
| Upload stays on “Extracting and indexing” | Check the backend logs. That request waits for conversion, OpenRouter figure descriptions, and Weaviate indexing. |
| Figures have only their original captions or generic labels | Check for OpenRouter 402 warnings and review the account’s available credits and in-flight requests. |
| Website rendering fallback fails | Install Playwright Chromium and check whether the page can be fetched without authentication. |
| First ingestion is slow or offline imports fail | Allow the embedding model and tokenizer to download once before using offline mode. |
| Tables or math appear unformatted | Check that the CDN formatting scripts loaded, then reload the page. |

The frontend defaults to `http://localhost:8000`. To override it, set `window.HERESHKO_API_URL` before loading `app.js` or `notebooks.js` on the relevant page. The backend currently allows frontend origins on localhost/127.0.0.1 ports 4173 and 5173; other origins require a CORS configuration change.

## Roadmap

**V1 — current baseline:** notebook management, document and web-page ingestion, parent–child retrieval, L1 chat with citations and source figures, introductory overviews, GraphWeaver mind maps, and TestWeaver practice.

### Formula book

1. Preserve extracted LaTeX as formula blocks with block IDs, section headings, and available page or slide locations.
2. Index formulas as intact equations so chat can retrieve them with their surrounding explanation.
3. Expose a notebook endpoint that reads formula blocks from persisted sources. Show each equation with KaTeX and link it to its source location.
4. Verify PDF and native PowerPoint equations against the originals, including fractions and multiline equations.

The formula book is planned. It can use the saved blocks directly once normalization preserves them.

### M2 — planned full-context mode

M2 is a planned alternative to the existing RAG-based chat modes. It will send the complete extracted text of the selected sources to DeepSeek V4.1 Flash 1017 through OpenRouter, so the model can answer questions across those sources without document retrieval for each question.

- Support a small selection of approximately 3–4 sources; the exact maximum remains to be settled. Check the combined token budget against the selected provider's context limit, reserving room for instructions, conversation context, the question, and output. If the sources do not fit, ask the user to select fewer sources or use a RAG mode.
- Preserve source IDs, titles, and available location metadata, including PDF page mappings, in the supplied text. Prompt the model to cite supporting source locations, and make citations inspectable in the interface. Evaluate citation correctness; model-generated citations are not independently verified by default. Investigate supporting quotations and verification as follow-up improvements.
- Keep instructions and source text in a stable, consistently ordered prompt prefix, followed by changing conversation context and the question. Use provider-supported prompt/KV caching and a stable OpenRouter session ID to improve reuse. A cache miss or provider switch may require the sources to be processed again; caching is not guaranteed.
- Record provider, cached-token usage, cost, time to first token, and end-to-end response time. Compare M2 with L1 on the same source-grounded questions, measuring answer quality and citation support as well as warm- and cold-cache latency and cost.

M2 is future work, not a currently implemented feature. Its performance and accuracy relative to RAG remain to be measured.


### Tree guide — planned presentation navigation

Build a cached navigation map at ingestion to direct agentic hybrid retrieval across a presentation. This is a standalone retrieval guide and future work, not part of the current PPTX ingestion pipeline.

1. Parse the PPTX with Docling, preserving slide IDs, slide numbers, titles, extracted content, and source provenance. Docling supplies structural elements; it does not reliably infer semantic topics. Inspect extraction quality, especially for visual diagrams and slide layout.
2. Send slide titles and compact content excerpts to a small LLM to propose topic groups with slide IDs and descriptions. A slide may be linked to multiple topics without duplicating its underlying content. Validate the response schema and slide references in code, and ensure all slides are accounted for.
3. Send each topic slice's slide content to a small LLM using an async client, with bounded concurrency, timeouts, rate-limit handling, and retries for failed slices. Batch very small topics when useful. Generate a concept hierarchy with short descriptions and references to supporting slide IDs.
4. Validate each tree and assemble the topic trees under a single presentation root. Reconcile or cross-reference overlapping concepts across branches when useful; preserve unresolved ambiguity. Persist a versioned navigation map, with links to the original extracted slides and retrieval chunks.
5. Index searchable child chunks with slide and topic metadata. For a question, provide the relevant cached map to the agent so it can identify useful topics and formulate queries for the normal hybrid search. Retrieve evidence chunks and their slide parents for context and citations. Retain an unfiltered search fallback when map-based selection misses relevant material.

Keep source content separate from LLM-generated descriptions: map nodes guide search, while retrieved source passages ground answers. If grouping or tree generation fails validation, preserve slide-level indexing and retry the failed work rather than blocking search. Application-side map caching is distinct from provider-side prompt/KV caching, which depends on provider support and is not guaranteed.

Evaluate topic and concept coverage, source-link accuracy, retrieval recall, citation support, ingestion cost and latency, and end-to-end answer quality against the existing retrieval baseline. Compare focused filtering or boosting with unfiltered search, especially for broad, cross-topic, and poorly structured slides.

### Agentic CAG — planned chapter-based approach

Explore an agentic CAG approach alongside M2 and L1. At ingestion, split sources into stable chapters or bounded sections, preserving source IDs, page markers, content versions, and a hierarchical outline. For a question, an agent selects relevant sections and assigns reading tasks. Parallel readers return evidence and citations. The agent checks whether the evidence is sufficient, can select additional sections within a bounded expansion round, and synthesizes a cited answer or identifies remaining gaps.

- Send each section as a stable prompt prefix followed by the changing question and reading task. Use section-specific OpenRouter session IDs to encourage sticky routing and provider-supported prefix caching; neither cache hits nor retention are guaranteed.
- Warm sections on demand initially, and evaluate proactive priming separately. Log the provider, cached-token coverage, cost, and latency for cold and warm requests.
- Benchmark section selection, answer quality, citation support, end-to-end latency, and total cost against existing RAG and M2 using the same questions. Keep RAG available while evaluating the approach.

This is proposed future work; cache behavior and performance depend on the selected model and provider and require measurement.





### Triad — planned shared evidence and coordinated research

Triad is a separate research system intended to produce source-grounded material for Hereshko; it is not part of Hereshko's L3 pipeline. Retain the parallel teams and their researcher, critic, and orator roles, with a final critic to reconcile their work.

- Maintain a persistent, structured evidence store, initially potentially SQLite: versioned sources and extracted text, passages with stable IDs and locations, claims with evidence links, review verdicts, and versioned research packages. Keep original evidence separate from agent summaries and conclusions. Track source URL, retrieval time, content hash, and freshness.
- Plan distinct team scopes and search queries, then deterministically check stored material, search for gaps, fetch and extract sources concurrently, and deduplicate URLs and duplicate content. Share in-flight fetches so teams do not download the same source repeatedly.
- Assemble focused, consistently ordered evidence packages for each team. Small tasks may use a shared package; larger tasks should avoid sending the entire store to every agent. Allow one bounded round of additional retrieval for missing, conflicting, or contrary evidence.
- Have researchers produce compact claims linked to passage IDs. Critics assess support, qualifications, contradictions, and gaps against the underlying source passages. Validate IDs and exact quotations in code; those checks do not establish that the evidence entails a claim.
- Merge reviewed claims and send them to the final critic for cross-team consistency and coverage. Return a specific conflict only to the responsible teams for a bounded repair round; preserve unresolved uncertainty. Orators render the reconciled findings for ingestion into Hereshko.
- Serialize each frozen research package as a stable prompt prefix, with role-specific instructions and changing claims afterward. Investigate provider-supported KV/prompt caching and OpenRouter session-based sticky routing. The database is persistent application storage; the KV cache is a temporary provider-side optimization and is not a queryable database. Cache hits, retention, and sharing across requests are not guaranteed. Log provider, cached tokens, cost, and latency, and measure cold and warm runs before adding deliberate cache warming.
- Evaluate the existing Triad, shared evidence and compact claims, and the addition of prompt caching against a single-agent baseline with a comparable budget. Measure citation support, coverage, unresolved errors, repeated fetches, token usage, billed cost, and end-to-end latency on fresh, repeated, conflicting, and insufficient-evidence tasks. Independently inspect a sample of outputs.

This architecture is planned, not implemented; improvements in cost, speed, and quality require benchmarking.


### Sturgeon — planned web retrieval for Hereshko and Triad

Sturgeon is a planned shared search and extraction service with two output modes:

- **Sturgeon-A:** For Hereshko web research, query SearXNG, take approximately the top 20 results, and rerank each title and description against the query with a cross-encoder. Fetch the top 7 pages concurrently, extract and chunk their text, then rerank the complete set of collected chunks and return the top-k with source URLs, titles, and available section metadata.
- **Sturgeon-B:** For Triad's agent wiki, use the same search and initial reranking stages, fetch the top 10 pages concurrently, and return their full usable extracted text and source metadata. Store full pages in the shared evidence store, with stable IDs, headings, retrieval timestamps, and content hashes. Flag failed or incomplete extractions.

These counts are configurable starting points, not measured optima. The initial snippet ranking can miss relevant pages whose descriptions are uninformative. Keep remaining results as backups for failed fetches, subject to a request-wide deadline and page budget.

#### Cost and latency design

- Batch Triad research questions, deduplicate identical queries and selected URLs, and share in-flight page fetches. Retain query-specific relevance information. Apply a global unique-page budget across questions.
- Cache search results by query and search configuration, extracted pages by conservatively normalized URL and freshness, processed sections by content hash and extraction version, and reranker scores by query, content, and model configuration. Use shorter freshness periods for time-sensitive sources.
- Use a persistent async HTTP client, bounded global and per-host concurrency, per-request timeouts, and a whole-request deadline. Extract and section each page as it arrives; A runs its final rerank after the selected fetches complete or the deadline expires. Use browser rendering only as a bounded fallback.
- Load a compact reranker once, batch inputs, and benchmark model, backend, token limits, and CPU worker settings. Offload blocking extraction and inference from the event loop with bounded workers.
- Preserve full source text separately from a deterministic wiki index of source IDs, titles, headings, and section locations. Supply shared or team-specific evidence packages to agents based on the task; avoid mandatory LLM rewriting of every page. Freeze evidence snapshots per round.
- Keep stable, consistently serialized evidence prefixes ahead of changing role tasks. Test OpenRouter session-based sticky routing and provider-supported prompt caching; record cached tokens, provider, write charges, cost, and latency. A structured store is not itself a provider KV cache, and cache hits are not guaranteed.
- Have agents exchange compact findings with source and passage IDs, uncertainty, and unresolved questions. Critics inspect underlying passages; the final critic reconciles team outputs and sends specific conflicts back to responsible teams.

#### Evaluation

Benchmark search-order selection against snippet reranking and a mixed strategy; compare candidate and page budgets. Measure relevant-source coverage, extraction success, grounded answer quality, citation support, repeated fetches, total token and monetary cost, and p50/p95 end-to-end latency. Compare cold and warm runs, and full-wiki versus team-specific evidence packages. These are planned features; performance improvements must be established by measurement.
