# Hereshko

Hereshko is a source-grounded research notebook with inline citations that link answers to supporting passages. Add files, web pages, or YouTube videos to a local notebook, then ask questions across your sources and open a citation to inspect the evidence.

Hereshko uses a multimodal retrieval-augmented generation (RAG) system with structure-aware parent–child chunking. It searches focused child passages and expands the strongest matches to their broader parent context. The index retains source headings and locations where available, and Deep Summary makes indexed figures searchable through their descriptions.

You can also turn your sources into section summaries, formula sheets, procedure lists, interactive mind maps, and practice tests.

## Chat and research modes

| Mode | Use it for | How it works |
| --- | --- | --- |
| **L0 · Direct chat** | General questions and follow-ups about the conversation | Uses chat memory when available and answers directly, without searching notebook sources. |
| **L1 · Single-shot retrieval** | Simple, focused questions about your sources | The default mode runs one retrieval pass and answers with inline citations. |
| **L2 · Fan-out retrieval** | Broad questions, comparisons, and synthesis across the corpus | Breaks the question into subqueries, searches them in parallel, and combines the evidence into one cited answer. |
| **L3 · Agentic research** | Deep dives and multi-step questions where earlier findings guide the next search | Uses a LangGraph workflow to plan searches, assess evidence, and run additional retrieval hops to fill gaps before writing a cited answer. |

## Benchmark results

### 70-case internal benchmark

The benchmark tested retrieval and final answers on the second edition of Aurélien Géron’s *Hands-On Machine Learning with Scikit-Learn, Keras, and TensorFlow* through Chapter 14. It combined 50 earlier L1/L2 cases with 20 held-out L3 deep dives. Hereshko ran with web search and chat history disabled. The suite checked which passages made it into the final context for 40 cases and used Ragas to grade 30 final answers.

**Results.** Retrieval retained all required parent groups in **14 of 20 multi-step cases**. The 30 graded answers averaged **98.5% faithfulness** and **100% key-point coverage**. The L3 answers averaged **99.7% faithfulness** and took **43.5 seconds** end to end on average. The modes used different question sets.

[Benchmark report and per-question results](benchmarks/runs/l3_deep_20/report.md)

<details>
<summary>Retrieval and answer results by mode</summary>

#### Retrieval

| Cohort | Cases | All required parents in final context | Latency p50 | Latency p95 |
| --- | ---: | ---: | ---: | ---: |
| Baseline L1 / L2 | 30 | 9/10 multi-step cases | 1.81 s | 7.77 s |
| Narrow-topic L3 | 10 | 5/10 multi-step cases | 44.51 s | 62.90 s |
| Combined | 40 | 14/20 multi-step cases | 3.79 s | 60.63 s |

The baseline recorded **100% Hit@5** and **0.944 MRR**. In the narrow-topic L3 suite, every required parent reached the search loop in **6/10** cases and appeared in final context in **5/10**. L3 reached five hops in **6/10** cases, averaged **3.5 waves** and **8.8 searches**, and recorded **0 cross-wave refetches across 128 later-wave parent returns**.

#### Final answers

| Mode | Answers saved | Answers graded | Ragas faithfulness | Key-point coverage | Unsupported claims per answer | Mean end-to-end latency |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| L1 | 10 | 10 | 96.6% | 100% | 1.50 | 7.64 s |
| L2 | 10 | 10 | 99.2% | 100% | 0.70 | 14.20 s |
| Narrow-topic L3 | 10 | 10 | 99.7% | 100% | 0.30 | 43.49 s |
| Combined | 30 | 30 | 98.5% | 100% | 0.83 | 21.78 s |

GPT-4.1 Mini graded all ten narrow-topic L3 answers blind with Ragas and identified **3 unsupported claims**. L3 stopped at five hops on **6/10** answers. The other four satisfied the planner in one or two waves. The per-question export includes unsupported claims and unresolved requirements for every answer. The combined row pools different question sets and judge assignments across modes.

Recorded spend for the new L3 suite was **$0.3786**, with **$0.1702** for application calls and **$0.2084** for grading, including completed judge calls from earlier attempts. Every recorded provider call includes a cost field. The replacement report and per-question exports are stored locally under `benchmarks/runs/l3_deep_20/`. The earlier broad-synthesis benchmark is archived under `benchmarks/runs/geron-2e-extension/`.

</details>

### 15-question comparison with NotebookLM

The comparison used Chapters 1–13 of the same book, with five questions each for single-shot lookup (L1), broad synthesis (L2), and deep dives (L3). Claude graded both systems out of 10 on correctness (4), completeness (3), relevance (2), and clarity (1). A lead of 1 point or more counted as a clear win, a 0.5-point lead as a narrow win, and equal scores as a tie.

**Results.** Hereshko scored **144.5/150** against NotebookLM’s **137.0/150**, with **10 wins and 5 ties**. Completeness accounted for **5.5 of the 7.5 points** separating the systems. L2 fan-out produced the largest gap and all three clear wins.

<details>
<summary>Rubric scores by mode</summary>

| Hereshko mode | Cases | Hereshko | NotebookLM | Clear Hereshko wins | Narrow Hereshko wins | Ties | NotebookLM wins |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| L1 · Single-shot | 5 | 49.0 / 50 | 48.5 / 50 | 0 | 1 | 4 | 0 |
| L2 · Fan-out | 5 | 48.0 / 50 | 43.0 / 50 | 3 | 2 | 0 | 0 |
| L3 · Deep dive | 5 | 47.5 / 50 | 45.5 / 50 | 0 | 4 | 1 | 0 |
| **Total** | **15** | **144.5 / 150** | **137.0 / 150** | **3** | **7** | **5** | **0** |

</details>

### 8-question stress test with NotebookLM

The paired cases tested cross-chapter synthesis, mathematical derivations, and reasoning chains where later steps depended on earlier results. Hereshko took **7 wins and 1 split decision**. Its clearest advantage was completing derivations from textbook evidence. The split came on a case that mostly asked for details stated directly in the book.

Across the two NotebookLM suites, Hereshko recorded **17 wins, 6 ties or splits, and 0 losses** in 23 comparisons.

<details>
<summary>Stress-test results by case</summary>

The eight paired cases exclude 1a (the first run before fan-out), 2, and 9. Cases 2 and 9 were only run on Hereshko.

| # | Benchmark | Mode / Type | Hereshko | NotebookLM | Winner | Key Differentiator |
|---|---|---|---|---|---|---|
| **1b** | 5-Chapter Pipeline *(L2 fan-out redo)* | Multi-hop (L2 fan-out) | Pulled all 4 core chapters; derived $K \to I$, BN gauge symmetry $(W,\gamma) \mapsto (cW,\gamma/c)$, & CART depth limits. | Listed high-level summaries; marked derivations as "missing." | **Hereshko** | L2 fan-out fixed retrieval starvation while preserving full math depth. |
| **3** | Softmax & Cross-Entropy *(Ch. 4)* | Single-hop deep dive | 10/10 — full gradient derivation, $K=2$ sigmoid reduction, $(1,0)$ vs. $(10,0)$ numeric proof. | ~7.5/10 — skipped gradient proof & sigmoid collapse; punted to web search. | **Hereshko** | Executes calculus from textbook anchors rather than stopping at printed formulas. |
| **4** | Fraud-Detection Pipeline *(Ch. 2, 3, 4, 7)* | 4-chapter parallel fan-out | Full `Pipeline` + `ColumnTransformer` code, 5k/495k arithmetic, PR-vs-ROC tension, gradient + $\tau \leftrightarrow \text{logit}(\tau)$, RF verdict. | Accurate prose definitions; skipped code, gradient, convexity, & noisy-label comparison. | **Hereshko** | End-to-end engineering synthesis + concrete threshold/latency math. |
| **5** | 20-Layer Gradient Trace *(Ch. 10 & 11)* | Dependent 5-hop (run twice) | 5/5 hops — $\sigma'_{\max} = \frac{1}{4}$, $(1/4)^{20}$, $(1/2)^{20}$, He factor of 2, Leaky/ELU derivatives, `b` cancellation, `clipnorm` scalar. | Accurate prose on Hops 3–5; punted Hops 1–2 derivations to web search. | **Hereshko** | Kept one continuous mathematical chain across all 5 dependent hops. |
| **6** | Sensor Telemetry System *(Ch. 4, 8, 9, 10, 11)* | 5-chapter fan-out *(verbatim-heavy)* | Exact inertia obj., both LLE eqs. $(\hat{W},\hat{Z})$, $O(dm^2)$ warning, `23,426`, MC Dropout $99\% \to 62\%$. | Caught "closest 20%" label-prop rule, GMM EM/$\Sigma^{(k)}$, `23,426`, & large-initial-gradient reason. | **Split / Photo-finish** | When answers are printed verbatim, NotebookLM matches Hereshko closely. |
| **7** | Lasso, Margin, RF Variance & Adam *(Ch. 4, 5, 7, 11)* | Non-verbatim 4-part | 4/4 — soft-thresholding $\lVert c\rVert \le \alpha$, $M = 2/\lVert w\rVert_2$ & $C \to 0^+$, $\rho\sigma^2 + \frac{1-\rho}{B}\sigma^2$, $(1-1/m)^m \to e^{-1}$, Adam $k$-cancellation. | 0/4 on derivations — quoted textbook formulas, marked all proofs "missing in source." | **Hereshko** | Pure derivation gap: Hereshko computes from anchors; NotebookLM punts. |
| **8** | L1: Normal Eq. vs. GD *(Ch. 4)* | Single-hop deep dive | Full matrix calculus derivation, caught $m < n + 1$ rank condition, null-space proof, $O(mn/\epsilon)$ per-iter cost. | Listed Eq. 4-3/4-4/4-6 & SVD pseudoinverse; cited Footnote 2 and refused proof. | **Hereshko** | Checked design-matrix dimensions ($X_b$) instead of repeating shorthand. |
| **10** | L3: Feature Scaling $\to$ Adam *(Ch. 4, 8, 10, 11)* | Dependent 5-hop wave | 5/5 hops — Hessian $\mathbf{H}$ & $\kappa$, $\mathbf{X}^T\mathbf{X} = \mathbf{V}\Sigma^2\mathbf{V}^T$, $\sigma' \le 0.25$ & linearization, finite-$\epsilon$ BN factor, diagonal preconditioner $\mathbf{D}$. | Accurate prose summaries; marked all 5 proofs "missing in source." | **Hereshko** | Graduate-level synthesis linking Hop 1's Hessian straight to Hop 5's Adam. |

</details>

## Install and run

You’ll need Git, Python 3.11, [uv](https://docs.astral.sh/uv/), and an [OpenRouter API key](https://openrouter.ai/keys). For the bundled Weaviate instance, use Docker with Compose. On Windows, start Docker Desktop before running the launcher. You can also use an existing local Weaviate instance with HTTP on port 8080 and gRPC on port 50051.

Clone the repository and open it in a terminal.

```sh
git clone https://github.com/Beriyev/Hereshko.git
cd Hereshko
```

Create a `.env` file in the repository root with your OpenRouter key.

```dotenv
OPENROUTER_API_KEY=your_openrouter_api_key
```

### Start on Windows

From PowerShell in the repository root, run the launcher.

```powershell
.\start.ps1
```

The launcher installs dependencies, starts Weaviate if needed, and opens [Hereshko](http://localhost:4173) after launching the API and frontend. The API is ready when its terminal shows `Application startup complete`. Startup makes an OpenRouter embedding request, so your key must have access to the [configured embedding model](#configuration). The first run may also download the tokenizer and extraction models.

<details>
<summary>Manual startup</summary>

From the repository root, install dependencies and start the bundled Weaviate instance.

```sh
uv sync --locked
docker compose up -d
```

Run the API in one terminal.

```sh
uv run uvicorn app.main:app --reload --reload-dir app --port 8000
```

Run the frontend in a second terminal, then open [Hereshko](http://localhost:4173).

```sh
uv run python -m http.server 4173 --directory frontend
```

</details>

For browser-assisted web extraction, install Chromium with `uv run playwright install chromium`. Install LibreOffice if you need native PowerPoint charts rendered as images.

### Startup checks

| What you see | What to check |
| --- | --- |
| The workspace opens before the API is ready | Wait for `Application startup complete` in the backend terminal, then reload the workspace. The [API docs](http://localhost:8000/docs) should open once the backend is ready. |
| The launcher cannot start Weaviate | Start Docker Desktop and check the container with `docker compose ps`. For an existing local instance, check [Weaviate readiness](http://localhost:8080/v1/.well-known/ready). |
| API startup fails during the embedding warm-up | Check the OpenRouter key in `.env` and verify that the account can call the configured embedding model. |

## Use a notebook

1. Create or open a notebook at [localhost:4173](http://localhost:4173).
2. Upload a file, paste a web page URL and choose **Scrape site**, or paste a video URL under **YouTube source** and choose **Add YouTube source**. Set **OCR** to **Yes** before uploading a scanned PDF. The default is **No**.
3. Wait for indexing, then open **New session**, name the session, and select the sources you want to use. Each session keeps its own conversation and source selection. In the session, use the source checkboxes to narrow which passages L1–L3 can search.
4. Ask your first question in **L1** or use the mode button to switch [modes](#chat-and-research-modes). Use **Max queries** to set the L2 search cap and **Max hops** to set the L3 hop cap. The composer also has controls for **Web Search** and the answer model’s thinking level. Open a numbered citation to inspect the supporting passage and its available source location.
5. To build a study guide and make eligible figures searchable, open **Deep Summary**, choose a source, and click **Generate summaries**. Select an inline figure to zoom in and read its saved description when available.
6. Open **Studio** to study a single source, or refresh the notebook overview for a short introduction to the indexed sources.

| Source | What Hereshko extracts |
| --- | --- |
| PDF | Docling extracts text, headings, tables, figures, and detected formulas, with page references when available. Detected formula text is kept in the normalized source. |
| PowerPoint (`.pptx`) | Docling extracts slide content and embedded images, with slide references when available. LibreOffice can render native charts. |
| Word (`.docx`) | Text from paragraphs and table cells. |
| Plain text (`.txt`) | UTF-8 text. |
| Web page | **Scrape site** extracts the main text from one URL at a time. Playwright Chromium can retry pages that return no visible text. |
| YouTube video | **Transcript** uses the available captions by default. Switch it off to use the configured video model for spoken and on-screen content. Both methods preserve segment timestamps for citations. |

### Study tools

- **Source summaries** opens the same guide as **Deep Summary**. Select a section to read its summary and see the corresponding character range in the original extraction. Older guides may show token ranges.
- **Formulae sheet** displays formulas and inequalities from the saved guide, with names, section or chapter labels, and descriptions of when to use them. The browser renders supported LaTeX with KaTeX.
- **Procedures** displays the ordered steps extracted from the same guide. Generating or regenerating the guide updates all three views.
- **Mapweaver** generates an interactive mind map from the selected source's saved section summaries. Leave **Focus** blank for an overview or enter a topic to expand its branches. Select a concept to read its summary or ask about it in chat. Give the map a title and choose **Save** to reopen it later under **Saved maps**.
- **Testweaver** uses the selected source's saved summaries to plan a test and searches the notebook for supporting passages. Choose **Objective** for 1–10 multiple-choice questions or **Subjective** for 1–3 written questions. After checking your answers, review the correct choices or compare your written responses with the expected answers and improvement feedback.

Source summaries, formulas, procedures, and named mind maps reopen after a reload. The open page holds unsaved maps and practice tests. Generate a study guide before using Mapweaver or Testweaver. If an older source has no saved extraction, add it again before generating the guide.

## Architecture

Hereshko’s browser workspace talks to a local FastAPI backend. Ingestion prepares and indexes sources. The chat pipeline uses conversation memory to resolve follow-ups, then runs the selected research mode. Studio uses the saved extraction and study guides to build study material.

```mermaid
flowchart TB
    browser["Notebook workspace"] --> api["FastAPI"]
    api -->|Add a source| prepare["Prepare upload, web page, or YouTube URL"]
    prepare --> extract["Extract text, structure, and available media"]
    extract --> index["Build parent and child chunks, embed children, and index"]
    index --> vectors[("Weaviate<br/>Passages, vectors, and source locations")]
    index -->|Save after indexing| files[("Local files<br/>Extracted documents and figures")]
    index -->|Register source| db[("SQLite<br/>Notebooks, sources, transcript, and memory")]
    api -->|Ask a question| resolve["Resolve the request with session memory"]
    db --> resolve
    resolve --> modes["L0 direct chat or L1–L3 notebook retrieval"]
    vectors -->|Evidence for L1–L3| modes
    modes --> answer["Stream answer and citation metadata"]
    answer -->|Save completed exchange| db
    answer --> browser
    api -->|Generate a study guide| deep["Deep Summary"]
    files --> deep
    deep --> guides[("Saved summaries, formulas, procedures, and figure descriptions")]
    deep -->|Update figure search entries| vectors
    guides -->|Planning context for L2 and L3| modes
    guides --> studio["Studio, Mapweaver, and Testweaver"]
    vectors -->|Passages for Testweaver| studio
    studio --> browser
```

The API, notebook database, files, and vector index run locally. Hereshko calls OpenRouter for embeddings, reranking, chat, memory compression, and study generation. Depending on the operation, those calls can include source text, retrieved passages, conversation context, figure crops with section summaries, YouTube URLs in video analysis mode, or written responses and expected answers for grading.

### Source ingestion and indexing

1. The browser prepares a source and asks FastAPI to extract it. PDF and PowerPoint extraction keeps available heading paths, page or slide locations, and figure markers. Each retained figure is saved as a PNG. YouTube extraction saves timestamped segments from video analysis or a transcript. Web pages, Word documents, and plain text are normalized for text chunking.
2. The chunker builds parent passages of roughly 1,500 tokens and child passages of roughly 256 tokens. Structured sources group whole blocks, so large blocks can exceed the target. A block can carry its heading path as a breadcrumb. Each retained figure gets its own child linked to the parent of the surrounding text, with the image marker as its initial indexed text.
3. The indexer embeds the children through OpenRouter and writes the parents, children, and child vectors to Weaviate. Each child carries its parent link, source order, and available locations. After indexing, FastAPI saves the normalized document and registers the source in SQLite.

Re-add older sources to rebuild breadcrumbs and create standalone image children. Sources indexed before child order and location metadata were available also need reindexing to use the current retrieval and citation behavior.

### Conversation memory

SQLite keeps two records for each chat session. The transcript stores the user’s original message and the completed reply with its citation and figure metadata so the UI can reopen the conversation. Working memory stores the request sent to the answer model and the completed answer as a pair. When the window reaches five pairs, the summarizer replaces those pairs with a summary. When there are ten summary blocks, it merges them into one. The summaries preserve facts, decisions, preferences, and open questions for future turns.

```mermaid
flowchart LR
    turn["Original message"] --> transcript[("Session transcript")]
    reply["Completed answer"] --> transcript
    request["Request used for the answer"] --> pair["Save question and answer pair"]
    reply --> pair
    pair --> window[("Recent exchange window")]
    window -->|At least 5 pairs| compress["Summarize recent exchanges"]
    compress --> summaries[("Conversation summaries")]
    summaries -->|At least 10 summary blocks| merge["Merge into one summary"]
    merge --> summaries
    window --> context["Context for the next turn"]
    summaries --> context
```

### Query resolver

All four modes can resolve a follow-up against the current session. The resolver reads recent question-and-answer pairs and earlier summaries. It turns references such as “that method” into specific subjects when the conversation supports them, carries forward relevant constraints, and keeps ambiguous references open. For a rewrite or translation, it can carry over the gist or the full text of an earlier answer when the wording matters. The resolver outputs a standalone request for the selected mode. With no session history, the original request passes through.

```mermaid
flowchart LR
    message["User's current request"] --> history{"Session history available?"}
    history -->|Yes| resolver["Resolve references and carry forward needed context"]
    memory[("Recent exchanges and earlier summaries")] --> resolver
    resolver --> request["Standalone request"]
    history -->|No| request
    request --> mode["Selected chat mode"]
```

### L0 · Direct chat

L0 is for general questions and requests about the conversation, such as simplifying an earlier explanation. The answer model receives the resolved request directly, with any memory it needs already carried forward by the resolver. Notebook retrieval is bypassed. When **Web Search** is enabled, the answer call can use Parallel Turbo results through OpenRouter.

```mermaid
flowchart LR
    request["Resolved request"] --> model["Direct answer model"]
    web["Optional web search"] --> model
    model --> reply["Stream the reply"]
```

### L1 · Single-shot retrieval

L1 runs one retrieval pass for a focused question. It embeds the resolved query and runs Weaviate hybrid search using keywords and the query vector with `alpha=0.6`. Search is scoped to the notebook and enabled sources. It collects up to 30 child matches and sends at most three per parent to Cohere reranking through OpenRouter. It then loads the ordered children from up to three selected parent groups, giving the answer model the surrounding context.

```mermaid
flowchart TB
    request["Resolved query"] --> embed["Embed the query"]
    embed --> search["Hybrid search in enabled notebook sources"]
    search --> rerank["Rerank child matches"]
    rerank --> expand["Load ordered children from the selected parents"]
    expand --> model["Generate one cited answer"]
    memory[("Session memory")] --> model
    model --> reply["Stream answer, citations, and figure references"]
```

L1, L2, and L3 share the same answer step. It numbers the retrieved children and includes their available source locations. The API maps cited numbers back to their passages so the browser can open the supporting text and show available page, slide, or timestamp information. Inline figure references point to the saved PNGs. These modes also pass session memory to the answer model when available.

### L2 · Fan-out retrieval

L2 breaks broad questions into independent searches in a single planning step. Its decomposer uses the resolved request and any saved section summaries from enabled sources to identify distinct information needs. Sources without summaries can still contribute evidence. **Max queries** defaults to 6 and accepts 1–10. Up to six searches run concurrently, each using the L1 retrieval path. Hereshko deduplicates the children by ID and writes one answer from the merged evidence. The UI shows the planned queries and which ones found matches.

```mermaid
flowchart TB
    request["Resolved request"] --> plan["Decompose into distinct searches"]
    guides[("Available source summaries")] --> plan
    plan --> searchA["L1 retrieval for query 1"]
    plan --> searchB["L1 retrieval for query 2"]
    plan --> searchN["L1 retrieval for remaining queries"]
    searchA --> merge["Merge and deduplicate child passages"]
    searchB --> merge
    searchN --> merge
    merge --> reply["Generate one cited answer"]
```

### L3 · Agentic research

L3 uses a LangGraph loop for questions where the next search depends on what the system learns. The planner starts with the resolved question and available source summaries. Each hop can run up to three parallel searches and expand up to two parent groups per search. Later hops exclude previously seen parents. After each hop, the planner reviews the retrieved passages and their locations, records findings linked to parent groups, and identifies requirements that still need evidence.

```mermaid
flowchart TB
    request["Resolved request and available source summaries"] --> plan["LangGraph planner<br/>Assess evidence and plan the next hop"]
    plan --> decision{"Evidence sufficient, no new query, or hop limit reached?"}
    decision -->|Keep searching| retrieve["Retrieve up to 3 queries in parallel"]
    retrieve --> update["Record passages, parent IDs, and completed searches"]
    update --> plan
    decision -->|Stop| collect["Reload ordered children for supported findings"]
    collect --> reply["Generate one cited answer with any remaining evidence gaps"]
```

**Max hops** defaults to 5 and accepts 1–10. The progress panel shows the searches, findings, and remaining evidence needs. At the end, Hereshko reloads the ordered children from the parents that support the recorded findings and passes any unresolved requirements to the answer model.

All four chat endpoints (`/chat/l0` through `/chat/l3`) stream newline-delimited JSON. The request fields `max_queries` and `max_hops` control L2 and L3 respectively. **Web Search** can supplement the final answer in any mode.

### Deep Summary and figure descriptions

```mermaid
flowchart LR
    source["Saved document"] --> sections["Split into sections"]
    sections --> study["OpenRouter study model"]
    study --> guide[("Saved summaries, formulas, and procedures")]
    guide --> tree["Source summaries tree"]
    guide --> sheet["Formulae sheet"]
    guide --> procedures["Procedures"]
    guide --> vision["Describe indexed figures using section summaries"]
    source -->|"Saved PNGs and image markers"| vision
    vision --> descriptions[("Saved figure descriptions")]
    vision --> vectors[("Updated image children and embeddings")]
    guide --> map["Mapweaver concept mapping"]
    guide --> test["Testweaver topic planning"]
```

1. Deep Summary reads the saved extraction and skips blocks shorter than 100 characters for chapter detection and section summaries. The study model finds chapter or topic boundaries and extracts summaries, formulas, and procedures. The stored character ranges refer to the original extraction, including the skipped blocks.
2. After the section summaries finish, Deep Summary finds image markers within their original character ranges. It sends the corresponding PNGs and generated section summary to the vision model in batches of up to four images, with up to six vision calls running concurrently. Images without a standalone indexed child are skipped.
3. The vision model returns technical explanations keyed by image block ID. The application saves each description beside its PNG as `<block_id>_description.txt`, then embeds the image marker and description together and updates the existing Weaviate child. The image can then match searches on the content of its description.

The study guide is saved per source. The three Studio views read the section summaries, formulas, and procedures from that guide, and the L2 and L3 planners use its section descriptions to help plan searches. Generating or regenerating the guide updates all three views together.

### Mapweaver · Concept maps

Mapweaver turns the selected source’s saved section titles and descriptions into a concept tree. The study model receives those summaries and the optional **Focus** text in one request. It is asked to produce a single root, branches for the main themes, and child nodes for more specific ideas. The browser renders that hierarchy and displays a short explanation for each selected node.

```mermaid
flowchart TB
    summaries[("Saved summaries for the selected source")] --> model["Study model builds a concept tree"]
    focus["Optional focus"] --> model
    model --> map["Interactive map"]
    map --> node["Select a concept and read its summary"]
    node --> chat["Edit the prompt and submit it with Ask Hereshko"]
    map -->|Save with a title| saved[("Named maps for the source")]
    saved -->|Choose from Saved maps| map
```

The map uses the selected source’s summaries. Choosing **Ask Hereshko** sends the concept prompt into the notebook’s normal chat pipeline, where the selected mode controls how it is answered. Saved maps store the concept tree and its focus as JSON under the source’s `maps/` directory.

### Testweaver generation and grading

```mermaid
flowchart TD
    source[("Saved summaries for the selected source")] --> topics["Plan up to 5 test topics"]
    topics --> retrieve["Search and rerank child chunks across the notebook"]
    retrieve --> parents["Select up to 3 parents per topic and deduplicate by parent ID"]
    parents --> questions["Generate questions from the full parent passages"]
    questions --> mcq["Objective<br/>1–10 multiple-choice questions"]
    questions --> written["Subjective<br/>1–3 written questions"]
    mcq --> check["Compare the selected option with the answer key"]
    written --> grade["Check each essential point for accuracy and depth"]
    check --> results["Per-question feedback and average score"]
    grade --> results
```

Testweaver plans up to five topics from the selected source’s study guide. For each topic, it searches and reranks child chunks across the notebook and selects up to three parent passages. It deduplicates by parent ID across topics, so the study model receives up to 15 unique full parent passages. The generation prompt asks the model to include any values, tables, or assumptions needed to answer each question. If the evidence cannot support the requested number of questions, the interface asks you to try fewer questions or a different source.

All three difficulty levels require reasoning.

| Difficulty | What the question asks you to do |
| --- | --- |
| **Easy** | Apply one concept to a concrete scenario, make an inference, or predict a result in one step. |
| **Medium** | Connect multiple reasoning steps, compare approaches, diagnose an error, or account for a constraint that changes the result. |
| **Hard** | Chain dependent inferences across concepts, derive a result, or justify a decision under interacting constraints. |

- **Objective** questions have four choices and one correct answer. The API compares the selection with the answer key and awards 10 or 0 points. Review shows the correct option and can explain missed questions.
- **Subjective** questions specify what the answer needs to explain. The grader checks each essential point for accuracy and depth. A correct term or conclusion without the requested reasoning can earn partial credit. Full credit requires explaining the essential points. Equivalent wording and valid alternative reasoning are accepted, and optional reference details stay optional. Review shows the expected answer and specific points to add, explain, or correct.

The final score is the mean of the per-question scores out of 10. The current test and its results stay in the open page.

### Notebook overview

The overview introduces the notebook as a whole. On generation, FastAPI reads each indexed source’s saved extraction, or its stored preview when the extraction is unavailable. The summarizer receives up to 2,000 tokens per source and returns a title and overview. Hereshko saves both in SQLite and reuses them when you reopen the notebook. Use the refresh control to generate an overview from the current sources.

## Configuration

Set the required `OPENROUTER_API_KEY` in the repository’s `.env` file. The other model settings below are optional overrides. Restart the backend after changing `.env`.

| Purpose | Setting | Default |
| --- | --- | --- |
| Chat answers, query resolution, and L2/L3 planning | `OPENROUTER_CHAT_MODEL` | `deepseek/deepseek-v4.1-flash-1214:nitro` |
| Source summaries, formulae, maps, and tests | `OPENROUTER_STUDY_MODEL` | `deepseek/deepseek-v4.1-flash-1214` |
| Notebook overviews and chat memory | `OPENROUTER_SUMMARIZER_MODEL` | `deepseek/deepseek-v4.1-flash-1214` |
| Figure descriptions | `OPENROUTER_VLM_MODEL` | `deepseek/deepseek-v4.1-flash-1214` |
| Reasoning for notebook overviews and chat memory | `OPENROUTER_SUMMARIZER_THINKING` | `false` |
| YouTube video extraction | `GEMINI_VIDEO_MODEL`, `GEMINI_VIDEO_SERVICE_TIER` | `google/gemini-helium`, `flex` |
| Embeddings | `EMBED_MODEL`, `EMBED_DIMENSIONS` | `qwen/qwen3-embedding-8b`, 1,024 dimensions |
| Reranking | Defined in `app/services/rag/reranker.py` | `cohere/rerank-5-fast` |

If you are upgrading from the previous local embedding model, remove and re-add previously indexed sources to rebuild their vectors with the current model. Reindex sources when changing the embedding model or vector dimensions.

## Local data

| Location | Contents |
| --- | --- |
| `data/hereshko.db` | Notebooks, source metadata, previews, overviews, and chat context |
| `data/prepared_sources/<source_id>/` | Prepared uploads, extracted web pages, and YouTube URL records |
| `data/persist/<source_id>/` | Normalized `document.json`, figure crops and descriptions, study guides in `summaries.json` and `formulae.txt`, and named mind maps in `maps/` |
| Docker volume `weaviate_data` | Indexed passages, vectors, and source metadata |

Removing a source deletes its notebook record and indexed passages. Its prepared and extracted files stay on disk until notebook deletion. Deleting a chat session removes its transcript and conversation memory. Deleting a notebook from the notebook list removes its sessions, source records, index entries, and prepared and generated files, including saved maps. The bundled Weaviate configuration enables anonymous access for local development.

## Development

| Path | What it contains |
| --- | --- |
| `frontend/` | Static HTML, CSS, and JavaScript for the notebook workspace |
| `app/main.py` and `app/api/` | FastAPI entry point and route handlers |
| `app/services/ingestion/` and `app/services/rag/` | Extraction, indexing, memory, retrieval, and answer generation |
| `app/services/graphweaver/` and `app/services/testweaver/` | Mapweaver and Testweaver generation and grading |
| `app/storage/` | SQLite operations and on-disk source artifacts |
| `tests/` and `benchmarks/` | Regression checks, benchmark runners, and recorded results |

The [interactive API docs](http://localhost:8000/docs) list request and response schemas while the backend is running. Chat endpoints stream newline-delimited JSON. The source summaries endpoints under `/sources/{source_id}/summaries` read or generate a study guide, and `GET /chat/images/{document_id}/{block_id}` reads a saved figure description.

### Regression checks

Run the Python checks from the repository root.

```sh
uv run python -m unittest tests.test_async_indexing tests.test_extraction_persistence tests.test_model_warmup
uv run python -m unittest tests.test_child_locations tests.test_l3_assess_plan tests.test_notebook_routes
uv run python -m unittest tests.test_source_upload tests.test_testweaver
```

With Node.js installed, run the frontend checks.

```sh
node --test tests/test_ingestion_loading.cjs tests/test_l2_frontend.cjs tests/test_notebook_frontend.cjs tests/test_notebook_streaming.cjs
```

The browser checks cover citations, figures, study guides, mind maps, and practice tests.

```sh
uv run playwright install chromium
uv run python -m tests.test_citation_frontend
uv run python -m tests.test_graphweaver_frontend
uv run python -m tests.test_testweaver_frontend
```
