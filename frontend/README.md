# Hereshko frontend

A frontend client for the Hereshko study and research workspace.

## Run locally

From this directory, start any static file server:

```bash
python3 -m http.server 4173
```

Then open `http://localhost:4173`.

## Included interactions

- File uploads and drag-and-drop source cards backed by `/ingest/upload`
- YouTube source ingestion backed by `/ingest/youtube`
- Notebook selection with search, sorting, animated cards, create, and rename
- Auto-resizing chat composer
- L0 direct chat from the resolved question, L1 notebook chat, and L2 and L3 research modes
- Citation cards returned by the chat API
- Animated summary refresh
- Mapweaver mind maps generated from saved section summaries, with an optional query, top-down branches, expand/collapse controls, zoom, and drag-to-pan
- Mind-map prompts that can be sent back into the chat
- Animated map reveals and branch movement; scrollwheel navigation, Ctrl/Command + wheel zoom, and dragging from the canvas or a node
- Testweaver source selection, 1–10 objective MCQs, and 1–3 subjective questions
- Answer progress, scores out of 10, MCQ explanations, and subjective improvement points with expected answers
- Testweaver styling aligned with Mapweaver, with serif headings, compact text, monochrome controls, and colored difficulty badges
- Animated Testweaver modal, button presses, three loading dots, staggered question slides, selection states, and feedback; reduced-motion support
- Responsive desktop, tablet, and mobile layouts

## Backend connection

The client expects the API at `http://localhost:8000`. Opening the root redirects
to `notebooks.html`, which lists notebooks from `GET /notebooks`. Creating uses
`POST /notebooks`; renaming uses `PATCH /notebooks/{notebook_id}`. Selecting a card
opens `index.html?notebook_id=...` with that notebook's sources and chat.

The composer streams answers from `/chat/l0`, `/chat/l1`, `/chat/l2`, or `/chat/l3`
according to the selected mode. L0 sends the resolved question to the answer model
without notebook retrieval.

Mapweaver sends `POST /notebooks/{notebook_id}/mindmap` with `document_id` and an
optional `query`. Generate section summaries for the source first. A blank query
produces an overview, and a query focuses the resulting map. The page caches maps
by source and query until reload. **Regenerate** requests a fresh map.

The workspace's top-left Hereshko link returns to the selection page.

Testweaver calls `POST /testweaver/objective/generate` or
`POST /testweaver/subjective/generate` with query parameters `document_id`,
`notebook_id`, and `number_of_questions`. Objective responses are question lists;
subjective responses are `[question, expected_answer]` pairs. The frontend keeps
them in memory until the page reloads and displays feedback after submission.

The backend reuses cached source topics. Each question has a 30% chance of
selecting multiple neighboring topics; within that selection, two topics have
a 60% chance and three have a 40% chance. Both generators receive topic arrays,
and questions using multiple topics are classified as hard. Prompts include
the last 10 generated questions to discourage repeats; this history is shared
across sources and modes and resets with the backend, along with the topic cache.

Objective checking uses `POST /testweaver/objective/submit` with JSON
`question_list` and `provided_answers_list` (exact option text). Subjective
checking uses `POST /testweaver/subjective/submit` with JSON `pairs_list` and
`answer_list`. Both return a result list. Failed checks preserve written answers
and selected choices for retrying. Reopening Testweaver preserves the current test.
Generation displays three animated dots and “Generating your test. This may take
a while.” The result heading is “Nicely understood.” when every answer is correct
and “Needs improvement.” otherwise.

Browser checks use fixture responses without calling OpenRouter:

```powershell
.venv/Scripts/python.exe -m tests.test_testweaver_frontend
```

Override the API URL before loading `app.js` or `notebooks.js` on each page if needed:

```html
<script>window.HERESHKO_API_URL = "http://localhost:8000";</script>
```

Run the frontend with a static server from this directory:

```bash
python3 -m http.server 4173
```
