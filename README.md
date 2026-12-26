# Hereshko

Hereshko is a local study workspace. Collect files, web pages, and YouTube videos in a notebook, ask questions with citations, and use your sources to build section summaries, formula sheets, procedure lists, mind maps, and practice tests. Deep Summary also describes indexed figures using the surrounding section and makes those descriptions searchable.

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
2. Upload a file, paste a web page URL and choose **Scrape site**, or paste a video URL under **YouTube source** and choose **Add YouTube source**. Set **OCR** to **Yes** before uploading a scanned PDF. The default is **No**.
3. Wait for indexing, then use **Deep Summary** beside the upload area. Choose a source and click **Generate summaries** to build its study guide and describe eligible figures. Generation runs on demand after ingestion.
4. Ask a question in **L1**, the default mode for notebook retrieval. Use the mode button beside the chat input to switch to **L0** for a direct answer, **L2** for multiple searches, or **L3** for iterative research. L2 has a **Max queries** setting, and L3 has a **Max hops** setting. Open a numbered citation to inspect the supporting passage and its available source location. Select an inline figure to zoom in and read its saved description.
5. Use **Studio** to study a single source, or refresh the notebook overview for an introduction based on saved source previews.

| Source | What Hereshko extracts |
| --- | --- |
| PDF | Docling extracts text, headings, tables, figures, and detected formulas, with page references when available. Detected formula text is kept in the normalized source. |
| PowerPoint (`.pptx`) | Docling extracts slide content and embedded images, with slide references when available. LibreOffice can render native charts. |
| Word (`.docx`) | Text from paragraphs and table cells. |
| Plain text (`.txt`) | UTF-8 text. |
| Web page | **Scrape site** extracts the main text from one URL at a time. Playwright Chromium can retry pages that return no visible text. |
| YouTube video | The configured video model extracts chronological study segments from the spoken and on-screen content. Citations can include segment timestamps. |

### Study tools

- **Source summaries** opens the same guide as **Deep Summary**. Select a section to read its summary and see the corresponding character range in the original extraction. Older guides may show token ranges.
- **Formulae sheet** displays formulas and inequalities from the saved guide, with names, section or chapter labels, and descriptions of when to use them. The browser renders supported LaTeX with KaTeX.
- **Procedures** displays the ordered steps extracted from the same guide. Generating or regenerating the guide updates all three views.
- **Mapweaver** generates an interactive mind map from the selected source's saved section summaries. Leave **Query** blank for an overview or enter a question to give the relevant branches more detail. Expand branches, read concept summaries, and send a question about a concept to notebook chat.
- **Testweaver** uses the selected source's saved summaries to plan a test and searches the notebook for supporting passages. Choose **Objective** for 1–10 multiple-choice questions or **Subjective** for 1–3 written questions. After checking your answers, review the correct choices or compare your written responses with the expected answers and improvement feedback.

Source summaries and the formula sheet are saved and reopen after a reload. Mind maps and practice tests are kept in the open page. Generate a study guide before using Mapweaver or Testweaver. If an older source has no saved extraction, add it again before generating the guide.

## Architecture

```mermaid
flowchart TB
    browser["Notebook workspace"] --> api["FastAPI"]

    subgraph ingestion["Source ingestion"]
        prepare["Prepare file, web page, or YouTube URL"] --> extract["Extract and normalize blocks"]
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
    vectors --> children
    index -->|After indexing| documents
    index -->|Register source| metadata
    documents --> studio["Studio study tools"]
    api --> studio
    studio --> browser
    answer --> browser
```

The API, notebook data, and vector index run locally. OpenRouter receives source text for embeddings and study tools, retrieved passages for reranking and answers, and eligible figure crops with section summaries when you run Deep Summary. For YouTube ingestion, Hereshko sends the video URL to the configured model through OpenRouter and stores the resulting study segments locally. Testweaver sends written responses and their expected answers to OpenRouter for grading.

### Source ingestion and L1 retrieval

1. The API prepares the file, web page, or YouTube URL, then normalizes the extracted material into blocks. PDF and PowerPoint blocks retain available heading paths and page or slide locations. YouTube blocks retain the start and end times of their segments. For each retained figure, ingestion saves a PNG and creates an image block with a marker and its caption or a generic label.
2. The chunker groups whole blocks into parent passages targeting 1,500 tokens and child passages targeting 256 tokens. A passage can exceed its target when blocks are large. Each text block uses its own heading path as a breadcrumb when available. Every figure gets a standalone child linked to the parent of the surrounding text. The child's ID is the image block ID, and its initial text contains the image marker.
3. The indexer embeds the children and stores them with their parent passages, source metadata, locations, and order in Weaviate. After indexing, the API saves the normalized document and registers the source in SQLite.
4. L1 combines keyword and vector search in Weaviate using `alpha=0.6` and a notebook ID filter. It retrieves up to 30 children, sends at most three children per parent to the reranker, and loads children from up to three selected parents in source order.
5. The answer model receives the selected chunks, their source types and available locations, and the conversation context. Citations point to individual supporting children. For inline figures, the browser uses the image marker to load the saved PNG.

Re-add older sources to rebuild breadcrumbs and create standalone image children. Sources indexed before child order and location metadata were available also need reindexing to use the current retrieval and citation behavior.

### L0 direct chat

L0 resolves follow-up questions against the conversation when a chat session is available. For requests to rewrite or retell an earlier answer, the resolver can include its main points or carry over the full text when the wording or structure matters. The answer model receives the resolved request directly and skips notebook retrieval. Set **Web Search** to **Yes** to include Parallel Turbo results through OpenRouter.

### L2 retrieval

L2 resolves follow-up questions against session history when available. The decomposer uses the resolved question and saved source summaries to identify distinct information needs. **Max queries** accepts 1–10 and defaults to 6. The planner can use fewer searches, and the backend applies the cap to its output. Sources without a study guide can still contribute indexed passages.

Each query uses the shared hybrid retrieval and reranking path, with up to 30 child candidates and three expanded parent groups per query. L2 runs up to six searches concurrently, deduplicates the retrieved children by ID, and generates one cited answer. The progress panel shows each query and whether it found matches.

### L3 retrieval

L3 uses a LangGraph loop to plan searches and assess whether the retrieved evidence covers the question. Each hop runs up to three searches and expands up to two parent groups per search. The planner receives source and location metadata, tracks findings and open requirements, and searches for new parent groups on later hops. The loop stops when it has enough evidence, has no new searches to run, or reaches **Max hops**, which accepts 1–10 and defaults to 5.

The final answer uses children from the parents that support the planner's findings and receives any unresolved requirements. The progress panel shows the searches, findings, and remaining evidence needs. The chat endpoints `/chat/l0`, `/chat/l1`, `/chat/l2`, and `/chat/l3` stream newline-delimited JSON. The request fields `max_queries` and `max_hops` control L2 and L3 respectively.

### Deep Summary and figure descriptions

```mermaid
flowchart LR
    source["Saved document"] --> sections["Split into sections"]
    sections --> study["OpenRouter study model"]
    study --> guide[("Saved sections and formulae")]
    guide --> tree["Source summaries tree"]
    guide --> sheet["Formulae sheet"]
    guide --> vision["Describe indexed figures using section summaries"]
    source -->|"Saved PNGs and image markers"| vision
    vision --> descriptions[("Saved figure descriptions")]
    vision --> vectors[("Updated image children and embeddings")]
    guide --> map["Mapweaver mind map"]
```

1. Deep Summary reads the saved extraction and skips blocks shorter than 100 characters for chapter detection and section summaries. The study model finds chapter or topic boundaries and extracts summaries, formulas, and procedures. The stored character ranges refer to the original extraction, including the skipped blocks.
2. After the section summaries finish, Deep Summary finds image markers within their original character ranges. It sends the corresponding PNGs and generated section summary to the vision model in batches of up to four images, with up to six vision calls running concurrently. Images without a standalone indexed child are skipped.
3. The vision model returns technical explanations keyed by image block ID. The application saves each description beside its PNG as `<block_id>_description.txt`, then embeds the image marker and description together and updates the existing Weaviate child. The image can then match searches on the content of its description.

The study guide is saved to `summaries.json` and read by the Studio views and the L2 and L3 planners. Mapweaver sends the selected source's section headings and descriptions in one study-model request, along with an optional query, and returns a concept hierarchy. `POST /notebooks/{notebook_id}/mindmap` accepts `document_id` and optional `query`.

### Testweaver generation and grading

```mermaid
flowchart TD
    source["Saved section summaries"] --> topics["Plan topics through OpenRouter"]
    topics --> retrieve["Search the notebook for each topic"]
    retrieve --> passages["Deduplicate retrieved passages"]
    passages --> questions["Generate questions from the passages"]
    questions --> mcq["Multiple choice with four options"]
    questions --> written["Written question with expected answer"]
    mcq --> check["Check the selected option"]
    written --> grade["Grade against the expected answer"]
```

Testweaver uses L1 retrieval for up to six topic searches at a time. The selected source guides topic planning, while evidence can come from any indexed source in the notebook. The study model generates the requested number of distinct questions with difficulty labels. If there is too little evidence, try fewer questions or a different source. Objective grading awards 0 or 10 points per question. Subjective grading can award partial credit and identify missing or incorrect points. The test score is the average out of 10.

### Model settings

Override these defaults in `.env` and restart the backend. The reranker is set in code.

| Purpose | Setting | Default |
| --- | --- | --- |
| Chat answers, query resolution, and L2/L3 planning | `OPENROUTER_CHAT_MODEL` | `deepseek/deepseek-v4.1-flash-1214:nitro` |
| Source summaries, formulae, maps, and tests | `OPENROUTER_STUDY_MODEL` | `deepseek/deepseek-v4.1-flash-1214` |
| Notebook overviews and chat memory | `OPENROUTER_SUMMARIZER_MODEL` | `deepseek/deepseek-v4.1-flash-1214` |
| Figure descriptions | `OPENROUTER_VLM_MODEL` | `deepseek/deepseek-v4.1-flash-1214` |
| Reasoning for notebook overviews and chat memory | `OPENROUTER_SUMMARIZER_THINKING` | `false` |
| YouTube video extraction | `GEMINI_VIDEO_MODEL`, `GEMINI_VIDEO_SERVICE_TIER` | `google/gemini-helium`, `flex` |
| Embeddings | `EMBED_MODEL`, `EMBED_DIMENSIONS` | `qwen/qwen3-embedding-8b`, 1,024 dimensions |
| Reranking | Set in code | `cohere/rerank-5-fast` |

If you are upgrading from the previous local embedding model, remove and re-add previously indexed sources to rebuild their vectors with the current model. Reindex sources when changing the embedding model or vector dimensions.

## Benchmark results

The replacement benchmark covers **70 cases** on the indexed copy of Aurélien Géron’s *Hands-On Machine Learning*, second edition, through Chapter 14 (PDF page 510). It retains 50 earlier L1/L2 cases and uses 20 new held-out, single-topic L3 deep dives. Runs used DeepSeek 1214 for chat and planning, with web search and chat history disabled. L3 allowed up to five hops, three searches per hop, and two expanded parent groups per search.

### Retrieval

| Cohort | Cases | All required parents in final context | Latency p50 | Latency p95 |
| --- | ---: | ---: | ---: | ---: |
| Baseline L1 / L2 | 30 | 9/10 multi-step cases | 1.81 s | 7.77 s |
| Narrow-topic L3 | 10 | 5/10 multi-step cases | 44.51 s | 62.90 s |
| Combined | 40 | 14/20 multi-step cases | 3.79 s | 60.63 s |

The baseline recorded **100% Hit@5** and **0.944 MRR**. In the narrow-topic L3 suite, every required parent reached the search loop in **6/10** cases and appeared in final context in **5/10**. L3 reached five hops in **6/10** cases, averaged **3.5 waves** and **8.8 searches**, and recorded **0 cross-wave refetches across 128 later-wave parent returns**.

### Final answers

| Mode | Answers saved | Answers graded | Ragas faithfulness | Key-point coverage | Unsupported claims per answer | Mean end-to-end latency |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| L1 | 10 | 10 | 96.6% | 100% | 1.50 | 7.64 s |
| L2 | 10 | 10 | 99.2% | 100% | 0.70 | 14.20 s |
| Narrow-topic L3 | 10 | 10 | 99.7% | 100% | 0.30 | 43.49 s |
| Combined | 30 | 30 | 98.5% | 100% | 0.83 | 21.78 s |

GPT-4.1 Mini graded all ten narrow-topic L3 answers blind with Ragas and identified **3 unsupported claims**. L3 stopped at five hops on **6/10** answers. The other four satisfied the planner in one or two waves. The per-question export includes unsupported claims and unresolved requirements for every answer. The combined row pools different question sets and judge assignments across modes.

Recorded spend for the new L3 suite was **$0.3786**, with **$0.1702** for application calls and **$0.2084** for grading, including completed judge calls from earlier attempts. Every recorded provider call includes a cost field. The replacement report and per-question exports are stored locally under `benchmarks/runs/l3_deep_20/`. The earlier broad-synthesis benchmark is archived under `benchmarks/runs/geron-2e-extension/`.

## Local data

| Location | Contents |
| --- | --- |
| `data/hereshko.db` | Notebooks, source metadata, previews, overviews, and chat context |
| `data/prepared_sources/<source_id>/` | Prepared uploads, extracted web pages, and YouTube URL records |
| `data/persist/<source_id>/` | Normalized `document.json`, figure crops and available descriptions, plus `summaries.json` and `formulae.txt` after study-guide generation |
| Docker volume `weaviate_data` | Indexed passages, vectors, and source metadata |

Removing an individual source removes its source record and indexed passages. The prepared and extracted files stay on disk until notebook deletion. Use the trash button on a notebook card to permanently delete that notebook's source records, chat history, search index entries, prepared uploads, and generated source files, including images and summaries. The bundled Weaviate configuration enables anonymous access for local development.

## Development

The frontend is static HTML, CSS, and JavaScript in `frontend/`. FastAPI starts from `app.main:app`. Ingestion and retrieval live in `app/services/`, persistence in `app/storage/`, and regressions in `tests/`.

See [interactive API docs](http://localhost:8000/docs) for the full endpoint list. `GET /sources/{source_id}/summaries` reads a saved study guide. `POST /sources/{source_id}/summaries` generates the guide and updates eligible figures. `GET /chat/images/{document_id}/{block_id}` reads a saved figure description. `DELETE /notebooks/{notebook_id}` permanently deletes a notebook and its associated data.

```powershell
uv run python -m unittest tests.test_async_indexing tests.test_extraction_persistence tests.test_model_warmup
uv run python -m unittest tests.test_child_locations tests.test_l3_assess_plan tests.test_notebook_routes
uv run python -m unittest tests.test_source_upload tests.test_testweaver
node --test tests/test_ingestion_loading.cjs tests/test_l2_frontend.cjs tests/test_notebook_frontend.cjs tests/test_notebook_streaming.cjs
```

For browser checks covering citations, figures, study guides, mind maps, and practice tests, install Playwright Chromium and run:

```powershell
uv run python -m tests.test_citation_frontend
uv run python -m tests.test_graphweaver_frontend
uv run python -m tests.test_testweaver_frontend
```
