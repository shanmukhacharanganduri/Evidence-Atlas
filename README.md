# Evidence Atlas

Accreditation evidence workspace: ask a question over the PDFs in `docs/` and get an extracted statement with a
citation to the exact page, or an explicit "unable to verify" when the records do not answer it.

## Setup

Python 3.12 or newer. `requirements.lock` lists the exact versions last verified (on Python 3.14, Windows).

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt        # runtime
pip install -r requirements-dev.txt    # adds pytest, Playwright, ruff and pyright
python server.py                       # then open http://127.0.0.1:8000
```

The web UI is plain HTML/CSS/JS modules in `static/` (no build step), served by a small FastAPI layer in `server.py`. The
interactive API reference is at `/api/docs`. The visual design is specified in `design/DESIGN.md`.

On first run the app downloads two small Hugging Face models (`all-MiniLM-L6-v2` embeddings and the
`ms-marco-MiniLM-L-2-v2` reranker) and builds the index in `index_cache/`: extracted text keyed by file content, and
embeddings keyed by passage text. Later starts, rescans and uploads only process what is new. The folder is git-ignored and
safe to delete. If a model cannot be downloaded the app says so and falls back to lexical search. Earlier versions also kept a
`chroma_db/` folder; it is no longer used and can be deleted.

Human review decisions are stored in `data/reviews.sqlite3`. They cannot be rebuilt from `docs/`, so back that file up.

## Using it

- **Ask**: every answer has its own address (`#ask?q=...&scope=...`), so it can be bookmarked or sent to a colleague using the
  same server. "Open cited page" marks the exact statement on the page. Press `/` to jump to the question box.
- **Coverage**: run the review for a scope, then record a decision per criterion (Verified, Needs follow-up, Rejected) with an
  optional note and reviewer name. If a later run locates different evidence, the decision is flagged "Evidence changed".
  Export the pack as DOCX, PDF or CSV; exports include the decisions.
- **Corpus**: "Add PDFs" stores files in `docs/` under the chosen institution and indexes them. Existing files are never
  overwritten. Files copied into `docs/` by hand are picked up on the next request, or with "Rescan folder".

## How it works

- **Registry** (`corpus.py`, optional `document_registry.json`): every PDF is registered with institution, a synthetic
  flag, page counts, and extraction status (searchable / partly / no text / unreadable). Institution defaults to the
  `docs/kmec_archive/<institution>/` folder; edit the registry to set institution, `synthetic`, `effective_date`,
  `authority` and `origin`. The three PDFs made by `generate_sample_docs.py` are marked synthetic and say so in their footer.
- **Retrieval** (`rag_pipeline.py`, `dense_index.py`): dense (exact cosine search), BM25 (pure lexical), BM25 + reranker, and the default
  Hybrid + reranker. Searches can be scoped to one institution from the UI.
- **Answers** (`answering.py`): a statement is returned only if it carries the value the question asks for (a percentage, a
  ratio, a phone number, ...), the question's named entities appear in the evidence, and a cross-encoder rates it
  relevant. Otherwise the app abstains. The result records which retrieved passage supports the answer, and the UI links it
  directly.
- **Coverage**: a criterion is "Located" only when one statement matches both its topic and its value pattern. Locating a
  passage is not a compliance finding. Decisions live in `reviews.py` and are tied to the exact evidence that was reviewed.
- **Serving** (`backend.py`, `server.py`): the index is rebuilt beside the running one, which stays in place if a rebuild
  fails. Coverage, answers and page images are cached per index version.
- **Evaluation** (`evaluate.py`): 40 evidence questions with labelled expected facts plus 10 no-evidence controls (5
  realistic near-misses). Retrieval recall, answer correctness, citation validity and abstention are scored separately and each
  run is saved immutably under `eval_runs/` with corpus and model fingerprints. Run it with `python evaluate.py` or from the
  Evaluation page. The benchmark is scoped to the synthetic KMEC documents its labels refer to.

## Tests

```powershell
python -m pytest                 # unit, API and static UI checks: fake models, generated PDFs, no downloads
python -m pytest -m e2e          # browser flows on a temporary corpus (first: python -m playwright install chromium)
python -m pytest -m integration  # real models on the bundled corpus, including the benchmark quality gate
ruff check . ; pyright           # lint and types
```

CI runs everything except the integration tests. To use an installed browser instead of downloading Chromium, add
`--browser-channel msedge` (or `chrome`) to the browser tests.

## Known limitations

- Scanned PDFs have no OCR: they are listed on the Corpus page as "No searchable text", and Coverage warns when a scope
  contains such files. 11 of the 49 bundled PDFs are in this state.
- Tables are kept as text rows, not structured cells. The small reranker is weak on paraphrased "who/what proof" questions
  and can abstain or choose a neighbouring sentence; scoped benchmark answer accuracy is about 87.5%, not 100%.
- Reviewer names are typed in, not authenticated: treat the review log as working notes, not a signed audit trail.
- There is no login. The server listens on this computer only and refuses unknown host names and cross-site requests. Before
  exposing it (`--host 0.0.0.0 --allow-host NAME`), put access control in front: anyone who can open it can add PDFs.
