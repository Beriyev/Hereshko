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
3. Wait for indexing, then ask a question in **L1**. Open a numbered citation to inspect the supporting passage and its available source location. Select an inline figure to zoom in and read its description when available.
4. Use **Studio** to study a single source, or refresh the notebook overview for a short introduction based on the first 2,000 characters of each source.

| Source | What Hereshko extracts |
| --- | --- |
| PDF | Docling extracts text, headings, tables, figures, and detected formulas, with page references when available. Detected formula text is kept in the normalized source. |
| PowerPoint (`.pptx`) | Docling extracts slide content and embedded images, with slide references when available. LibreOffice can render native charts. |
| Word (`.docx`) | Text from paragraphs and table cells. |
| Plain text (`.txt`) | UTF-8 text. |
| Web page | Main text from a single URL. Playwright Chromium can retry pages that return no visible text. |

The current app supports L1 chat and single-page scraping. Deep research (L2), site crawling, and YouTube ingestion are unavailable.

### Study tools

- **Source summaries** generates a study guide from the selected source's saved extraction. Choose a source and click **Generate summaries**, then select a section in the tree to read its summary. Each section shows its token range within the source.
- **Formulae sheet** uses the same saved study guide. It displays the formulas and inequalities identified by the study model, with names, section or chapter labels, and descriptions of when to use them. The browser renders supported LaTeX with KaTeX. Generating or regenerating from either view updates both.
- **GraphWeaver** generates an interactive mind map from the selected source. Expand branches, read concept summaries, and send a question about a concept to notebook chat.
- **TestWeaver** generates multiple-choice or written questions from a selected source. Check your answers to see scores and feedback. Written questions include an expandable expected answer.

Source summaries and the formula sheet are saved and reopen after a reload. Mind maps and practice tests are kept in the open page. If an older source has no saved extraction, add it again before generating a study guide or mind map.

## How retrieval works

Hereshko preserves extracted blocks and their source locations, then groups them into parent passages of about 1,500 tokens. Searchable child passages target 256 tokens and include the source title and available heading path. Tables are indexed as individual children.

L1 embeds the question through OpenRouter and runs notebook-scoped hybrid search in Weaviate. It retrieves up to 30 children, keeps up to three per parent for reranking, and loads up to three distinct parent passages for a cited answer that can use recent conversation context. PDF and PowerPoint figure crops are stored locally, and available model-generated descriptions make them searchable.

The API, notebook data, and vector index run locally. OpenRouter receives source text for embeddings and study tools, retrieved passages for reranking and answers, and available figure crops for descriptions.

### Model settings

Override these defaults in `.env` and restart the backend. The reranker is set in code.

| Purpose | Setting | Default |
| --- | --- | --- |
| L1 answers | `OPENROUTER_CHAT_MODEL` | `deepseek/deepseek-v4.1-flash-1017:nitro` |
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
