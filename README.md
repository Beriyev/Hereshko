# Hereshko

Hereshko is a local study workspace. Collect files and web pages in a notebook, ask questions with citations, and turn individual sources into section summaries, formula sheets, mind maps, and practice tests.

## Quick start

Use Python 3.11, [uv](https://docs.astral.sh/uv/), and an [OpenRouter API key](https://openrouter.ai/keys). The bundled Windows launcher uses Docker Desktop to start Weaviate if a local instance is unavailable.

Create a `.env` file in the repository root:

```dotenv
OPENROUTER_API_KEY=your_openrouter_api_key
```

From PowerShell in the repository root, run:

```powershell
.\start.ps1
```

The launcher installs dependencies, starts the API and frontend, and opens [Hereshko](http://localhost:4173). The API makes an embedding request during startup, so the key must have access to the configured embedding model. The first run may also download the tokenizer and extraction models.

<details>
<summary>Manual startup</summary>

Run these commands from the repository root. Keep the API and frontend running in separate terminals.

```powershell
uv sync --locked
docker compose up -d
uv run uvicorn app.main:app --reload --reload-dir app --port 8000
uv run python -m http.server 4173 --directory frontend
```

</details>

For browser-assisted web extraction, install Chromium with `uv run playwright install chromium`. Install LibreOffice if you need native PowerPoint charts rendered as images.

## Use a notebook

1. Create or open a notebook at [localhost:4173](http://localhost:4173).
2. Upload a file or paste a web page URL and choose **Scrape site**. For scanned PDFs, enable **OCR for PDFs** before uploading. OCR is off by default.
3. Wait for indexing, then ask a question in **L1**. Click **L1** beside the chat input to switch to **L2** for questions that need several searches. Open a numbered citation to inspect the supporting passage and its available source location. Select an inline figure to zoom in and read its description when available.
4. Use **Studio** to study a single source, or refresh the notebook overview for a short introduction based on the first 2,000 characters of each source.

| Source | What Hereshko extracts |
| --- | --- |
| PDF | Docling extracts text, headings, tables, figures, and detected formulas, with page references when available. Detected formula text is kept in the normalized source. |
| PowerPoint (`.pptx`) | Docling extracts slide content and embedded images, with slide references when available. LibreOffice can render native charts. |
| Word (`.docx`) | Text from paragraphs and table cells. |
| Plain text (`.txt`) | UTF-8 text. |
| Web page | Main text from a single URL. Playwright Chromium can retry pages that return no visible text. |

Web scraping supports individual pages. Site crawling and YouTube ingestion are unavailable.

### Study tools

- **Source summaries** opens the selected source's saved study guide. If the source has no guide yet, click **Generate summaries** to build one from its saved extraction. Select a section in the tree to read its summary and see its character range. Older guides may show token ranges.
- **Formulae sheet** uses the same saved study guide. It displays the formulas and inequalities identified by the study model, with names, section or chapter labels, and descriptions of when to use them. The browser renders supported LaTeX with KaTeX. Generating or regenerating from either view updates both.
- **GraphWeaver** generates an interactive mind map from the selected source. Expand branches, read concept summaries, and send a question about a concept to notebook chat.
- **TestWeaver** generates multiple-choice practice from a selected source. Check your answers to see scores and explanations. The written-question mode is currently blocked during expected-answer generation.

Source summaries and the formula sheet are saved and reopen after a reload. Mind maps and practice tests are kept in the open page. If an older source has no saved extraction, add it again before generating a study guide or mind map.

## Architecture

```mermaid
flowchart TB
    browser["Notebook workspace"] --> api["FastAPI"]

    subgraph ingestion["Source ingestion"]
        prepare["Store upload or fetch web page"] --> extract["Extract and normalize blocks"]
        extract --> chunk["Build parent and child passages"]
        chunk --> embed["OpenRouter embeddings"]
        embed --> index["Index parents and children"]
    end

    subgraph storage["Local storage"]
        documents[("Extracted documents and figures")]
        vectors[("Weaviate passages and vectors")]
        metadata[("SQLite notebooks and chat context")]
    end

    subgraph chat["L1 chat"]
        query["OpenRouter query embedding"] --> search["Notebook-scoped hybrid search"]
        search --> rerank["Cohere reranking through OpenRouter"]
        rerank --> children["Load ordered child groups"]
        children --> answer["OpenRouter cited answer"]
    end

    api --> prepare
    api --> query
    api <--> metadata
    index --> vectors
    vectors --> search
    vectors --> parents
    index -->|After indexing| documents
    index -->|Register source| metadata
    documents --> studio["Studio study tools"]
    api --> studio
    studio --> browser
    answer --> browser
```

The API, notebook data, and vector index run locally. OpenRouter receives source text for embeddings and study tools, retrieved passages for reranking and answers, and available figure crops for descriptions.

### Source ingestion and L1 retrieval

1. The API prepares the file or web page, then normalizes it into blocks. PDF and PowerPoint blocks retain available headings and page or slide locations. For detected figures, ingestion saves the crop and asks the vision model for a searchable description. The normalized block falls back to a caption or generic label when a description is unavailable.
2. The chunker groups whole blocks into parent passages targeting 1,500 tokens, then groups whole blocks into child passages targeting 256 tokens. Blocks are never split, so a passage can exceed its target. Each child carries the locations of its blocks, its order within the parent, the source title, and the starting heading path. The indexer embeds the children in batches and stores them with their parent passages in Weaviate. The API saves the normalized document and registers the notebook source after indexing succeeds.
3. L1 embeds the question, then combines keyword and vector search in Weaviate using `alpha=0.6` and a notebook ID filter. It retrieves up to 30 children, sends at most three children per parent to the reranker, and selects up to three distinct parent groups in reranked order. It fetches each group's children in their original order.
4. The chat model uses those children and available conversation context to generate an answer. Citations point to individual supporting children with their available source locations. When the answer includes an inline figure, the browser uses the response's image mapping to load the original crop.

Reindex sources created before child ordering and location metadata were added to use the current L1 retrieval and citations.

### L2 retrieval

L2 resolves follow-up questions against session history when a session is available. The decomposer uses the resolved question and any saved source summaries in the notebook to identify up to six information needs. Sources without a saved guide can still contribute indexed passages to the answer.

L2 embeds the information needs in a batch and retrieves up to 25 child chunks per need within the notebook. It deduplicates the results by chunk ID and generates one cited answer. The progress panel shows what L2 is searching for and whether each search found matches. `POST /chat/l2` streams these events and the final answer as newline-delimited JSON. When a session is present, the resolved question and its information needs are saved together with the final answer as one exchange.

### Source summaries and formulae

```mermaid
flowchart LR
    source["Saved document"] --> sections["Split into sections"]
    sections --> study["OpenRouter study model"]
    study --> guide[("Saved sections and formulae")]
    guide --> tree["Source summaries tree"]
    guide --> sheet["Formulae sheet"]
    source --> map["GraphWeaver mind map"]
```

The study guide runs on demand. The study model identifies chapter or topic boundaries at extracted block starts and returns structured summaries, formulas, and procedures for the resulting sections. Successful sections are saved in `summaries.json`, which the Studio views and L2 read on later requests. GraphWeaver uses the full saved extraction in a single study-model request and returns a concept hierarchy.

### TestWeaver generation and grading

```mermaid
flowchart TD
    source["Saved source"] --> cache{"Topics cached for source and model?"}
    cache -->|Yes| topics["Ordered topics"]
    cache -->|No| extract["Extract topics through OpenRouter"]
    extract --> topics
    topics --> choose{"Select topics for each question"}
    choose -->|70%| single["One random topic"]
    choose -->|30%| multiple["Starting topic and nearby topics"]
    single --> prompt["Question prompt"]
    multiple --> prompt
    recent["Last 10 generated questions"] --> prompt
    prompt --> mcq["Multiple choice with answer and explanation"]
    prompt --> written["Written question"]
    mcq --> check["Compare submitted option with saved answer"]
    check --> feedback["Score and explanation"]
    written -.-> expected["Expected answer from L1"]
    expected -.-> grade["Model compares learner and expected answers"]
```

For multi-topic questions, TestWeaver chooses two topics 60% of the time and three 40% of the time, capped by the available topics. Questions combining topics are marked hard. The shared recent-question list helps reduce repetition. The dotted path shows how written grading is designed to work. In the current code, the expected-answer step passes outdated arguments to the L1 answer function, which prevents written tests from being generated.

### Model settings

Override these defaults in `.env` and restart the backend. The reranker is set in code.

| Purpose | Setting | Default |
| --- | --- | --- |
| Chat answers, query resolution, and L2 decomposition | `OPENROUTER_CHAT_MODEL` | `deepseek/deepseek-v4.1-flash-1017:nitro` |
| Source summaries, formulae, maps, and tests | `OPENROUTER_STUDY_MODEL` | `deepseek/deepseek-v4.1-flash-1017` |
| Notebook overviews and chat memory | `OPENROUTER_SUMMARIZER_MODEL` | `deepseek/deepseek-v4.1-flash-1017` |
| Figure descriptions | `OPENROUTER_VLM_MODEL` | `minimax/minimax-m3.1-flash` |
| Embeddings | `EMBED_MODEL`, `EMBED_DIMENSIONS` | `qwen/qwen3-embedding-8b`, 1,024 dimensions |
| Reranking | Set in code | `cohere/rerank-5-fast` |

If you are upgrading from the previous local embedding model, remove and re-add previously indexed sources to rebuild their vectors with the current model. Reindex sources when changing the embedding model or vector dimensions.

## Local data

| Location | Contents |
| --- | --- |
| `data/hereshko.db` | Notebooks, source metadata, previews, overviews, and chat context |
| `data/prepared_sources/<source_id>/` | Prepared uploads and extracted web pages |
| `data/persist/<source_id>/` | Normalized `document.json`, figure crops and available descriptions, plus `summaries.json` and `formulae.txt` after study-guide generation |
| Docker volume `weaviate_data` | Indexed passages, vectors, and source metadata |

Removing a source from a notebook removes its source record and indexed passages. Prepared files and persisted extractions remain on disk. The bundled Weaviate configuration enables anonymous access for local development.

## Development

The frontend is static HTML, CSS, and JavaScript in `frontend/`. FastAPI starts from `app.main:app`. Ingestion and retrieval live in `app/services/`, persistence in `app/storage/`, and regressions in `tests/`.

See [interactive API docs](http://localhost:8000/docs) for the full endpoint list. `GET /sources/{source_id}/summaries` reads a saved study guide. `POST /sources/{source_id}/summaries` generates and saves its sections and formulae from the persisted extraction.

```powershell
uv run python -m unittest tests.test_async_indexing tests.test_extraction_persistence tests.test_model_warmup
node --test tests/test_notebook_frontend.cjs tests/test_notebook_streaming.cjs
```

For browser checks covering citations, figures, study guides, and mind maps, install Playwright Chromium and run:

```powershell
uv run python -m tests.test_citation_frontend
uv run python -m tests.test_graphweaver_frontend
```
