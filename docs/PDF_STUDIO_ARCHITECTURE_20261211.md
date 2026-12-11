# PDF Studio — Full Architecture Plan (2026-12-11)

Goal: grow today's single-document PDF editor tab into a full iLovePDF-equivalent PDF Studio
(six categories, ~40 tools, local-only processing, Chopper AI invocation) without cloud storage
integrations. This document is the "finalize the architecture" deliverable requested before any
new tool implementation begins. All file:line references below were verified against the current
repo (`main`, commit `5fcdfb9a`).

## 1. Current state (what exists today)

PDF Studio today is **one tab** (`assistTab === 'pdf'`) inside the AI Assist workspace
(`src/features/assist/AssistWorkspace.tsx:7,48`, reached via
`src/shared/WorkspaceNavigation.tsx:61`) — not a standalone module and not the category-dashboard
shown in the reference screenshot. It is a single-active-document editor focused on EPLAN terminal
navigation:

- Frontend: `src/features/assist/PdfStudio.tsx` (1060 lines) + `pdf-studio.css`.
- Backend: `backend/core/pdf_studio.py` (721 lines, one flat module) +
  `backend/api/pdf_studio.py` (193 lines, `prefix='/api/assist/pdf-studio'`).
- Storage: `WORK/'pdf_studio'/<uid>/<doc_id>/document.pdf` (working copy, mutated in place per
  action) and `EXPORTS/'pdf_studio'/<uuid>/` (one-off generated downloads) — both from
  `backend/core/runtime.py:69-71`.
- Tests: `tests/test_pdf_studio.py` (one end-to-end workflow test).

Already implemented and working: upload + EPLAN/terminal detection, full-text search, OCR via
Windows `Windows.Media.Ocr` COM automation (`make_searchable_pdf`), PDF→Word (faithful, via
PyMuPDF + pdfplumber tables), single-page extract, add text/image/comment, rotate/delete one page
at a time, watermark-all-pages, single-file merge (append), e-signature (drawn or stamped) with a
SHA-256'd audit trail, AES-256 encrypt/decrypt, AI summarize/ask (via
`workhub_intelligence.local_ai`), AI PDF generation from a prompt (reportlab), and a basic image
background-remover/resizer.

### Critical finding: don't build these from scratch — reuse what's already there

Three fully-built, production-grade subsystems already cover large parts of the requested scope.
The architecture below is built around reusing them instead of duplicating PyMuPDF/pypdf logic a
third time:

1. **`backend/core/document_pdf_comparison.py`** (419 lines) is already a complete, generic
   PDF-vs-PDF comparator — not circuit/PLC-specific. `compare()` (line 138) diffs any two uploaded
   PDFs line/word-level, `align_pages()` (103) pairs pages across insertions/deletions,
   `annotated_pdf()` (254) returns a highlighted PDF per side, `export_pdf()` (310) returns an A3
   change-log + marked-up-original-pages report, `export_html()` (400) returns an HTML report.
   It's wired up today via `backend/api/document_comparison.py:51-77` and surfaced in the UI as the
   **existing "Document Compare" tab** (`src/features/assist/DocumentCompare.tsx`, already lazy
   wired in `AssistWorkspace.tsx:6,45`). **"Compare Two PDF Documents" in the Security category
   should be a deep link into this existing feature (PDF-vs-PDF preselected), not a new engine.**

2. **`backend/core/workhub_intelligence/documents.py`** is a second, cross-platform document
   pipeline used by the separate "Project Intelligence" worker:
   - `pdf_operation()` (164) already implements OCR (via `ocrmypdf`, line 172-181), merge (186),
     split by page ranges like `"1,3-6"` (189-197), rotate (198-204), and text annotation
     (205-216) — generically, on arbitrary uploaded PDFs, with real limits (100 MB/file, 2000
     pages total, 3600s OCR timeout).
   - `office_convert()` (221) shells out to `libreoffice`/`soffice --headless --convert-to` for
     PDF↔DOCX/XLSX/TXT/CSV conversion.
   - `extract()` (86) pulls text out of PDF/DOCX/XLSX/TXT/CSV/images (OCR via `tesseract` for
     images), de-duplicated/cached.
   - **Gotcha (important):** these call `shutil.which('ocrmypdf'|'tesseract'|'libreoffice'|'soffice')`
     and raise a friendly `ServiceUnavailable` if absent. Those binaries are installed only in the
     separate **Intelligence worker** image (`deploy/intelligence/requirements.txt` lists
     `ocrmypdf`; the main `Dockerfile` does not install LibreOffice/Tesseract at all). The existing
     `pdf_studio.py` OCR (`_win_ocr_image`, line 220) shells out to **Windows PowerShell COM**
     instead — it works on a Windows dev machine but **will silently fail in the shipped Linux
     container**, which only runs `backend/app.py` from the root `Dockerfile`, not the Intelligence
     worker. This split must be resolved explicitly (see §9, Decision D1).

3. **The Chopper Command Layer** (`backend/core/chopper_actions/`) is the existing, generic
   natural-language → backend-function router — exactly the mechanism needed for "merge these
   three PDFs" style Chopper AI integration (see §7). PDF Studio does not use it yet.

## 2. Full tool inventory & gap analysis

Status legend: ✅ exists · 🟡 partial · ⬜ missing. "Reuse" column names the engine to build on
instead of writing new PDF-manipulation code.

### A. Organize PDF
| Tool | Status | Notes / reuse |
|---|---|---|
| Merge PDF | 🟡 | `core.merge_pdfs` appends one file at a time; extend to N files in one call, or front `workhub_intelligence.documents.pdf_operation(action='merge')`. |
| Split PDF | ⬜ | Build on `pdf_operation(action='split', pages='1,3-6')` — already handles the exact iLovePDF split UX. |
| Extract Pages | 🟡 | Only single-page (`extract_single_page_pdf`); generalize to a page-range selection using the same `split` building block. |
| Remove Pages | 🟡 | `edit_pdf(op='delete_page')` is one page at a time; add a bulk multi-select variant. |
| Reorder Pages | ⬜ | New: PyMuPDF `doc.select(new_order)` / `move_page`. Needs the thumbnail-grid UI (§5). |
| Rotate Pages | 🟡 | `edit_pdf(op='rotate_page')` is current-page-only; add "rotate selected/all" using `pdf_operation(action='rotate')` as reference. |
| Organize PDF (thumbnail grid: drag reorder + delete + rotate) | ⬜ | New UI surface combining the three ops above; no backend gap once reorder exists. |
| Crop PDF | ⬜ | New: PyMuPDF `page.set_cropbox(rect)`. |
| Add Page Numbers | ⬜ | New: PyMuPDF `insert_text` per page footer; trivial, pattern already shown in `edit_pdf(op='watermark')`. |
| Scan to PDF | ⬜ | New: accept images (camera capture on mobile browsers via `<input capture>`), assemble via `fitz.open()` + `page.insert_image`, reuse `process_image_tool`'s Pillow pipeline for cleanup. |

### B. Optimize PDF
| Tool | Status | Notes / reuse |
|---|---|---|
| Compress PDF | ✅ (Phase 3) | `compress_pdf` — Low/Medium/High via Pillow image downsample+JPEG re-encode through `page.replace_image()`, plus `garbage=4,deflate=True`. Returns before/after size + % saved. Synchronous (fast enough in practice; no job queue needed). |
| Repair PDF | ✅ (Phase 3) | `repair_pdf` — `pikepdf.open(attempt_recovery=True)` + re-save. **New dependency added**: `pikepdf>=9,<10` in `backend_requirements.txt`. |
| OCR PDF | ✅/⚠️ | Exists but Windows-only (see §1 finding). Still unaddressed — tracked for a later phase, not touched by Phase 3/4. |
| Flatten PDF | ✅ (Phase 3) | `flatten_pdf` — pages with annotations/widgets are rasterized (`get_pixmap(annots=True)`) into a fresh same-size page (pixel-identical appearance); untouched pages are copied through at full fidelity; `/AcroForm` is cleared via `xref_set_key`. |
| Convert PDF to PDF/A | ✅ (Phase 3) | `convert_to_pdfa` — shells out to `ocrmypdf --skip-text --output-type pdfa` when available (Decision D1, confirmed: the Intelligence Worker's `app`/`project-document-worker` services run the same image with these binaries installed; see `deploy/intelligence/compose.yaml`). Raises a clear error (not a fake pass) when the optional worker isn't deployed — no silent non-compliant fallback. |
| Remove PDF Metadata | ✅ (Phase 3) | `update_pdf_metadata(remove_all=True)` — `doc.set_metadata({})` + `doc.del_xml_metadata()`. |

### C. Convert PDF
| Tool | Status | Notes / reuse |
|---|---|---|
| Word/Excel/PPT → PDF | ✅ (Phase 4) | `office_file_to_pdf` — calls `workhub_intelligence.documents.office_convert(path, 'pdf')` directly (it's a standalone function, not tied to WorkHub's project/job model — confirmed safe to call from PDF Studio as-is). Friendly error when the optional worker isn't deployed. |
| JPG/PNG → PDF | ⬜ | Trivial: `fitz.open()` + `page.insert_image(rect, filename=...)` per image, one page each. |
| HTML → PDF | ⬜ | Reuse `backend/core/workhub_studio/exporting.py`'s `render_pdf()` (Playwright/Chromium headless print) — it's already a generic paginated-HTML→PDF renderer; feed it raw uploaded HTML instead of the Studio content schema. |
| Text → PDF | ⬜ | Trivial via reportlab, same pattern as `ai_create_pdf`. |
| PDF → Word | ✅ | `convert_pdf_to_word` — keep. |
| PDF → Excel | ✅ (Phase 4) | `pdf_to_excel` — `pdfplumber` tables per page → one sheet per table (falls back to a plain-text sheet per page when no table is detected). Pure Python, no Intelligence Worker needed. |
| PDF → PowerPoint | ✅ (Phase 4) | `pdf_to_pptx` — one full-slide image per page via `python-pptx`, sized from the PDF's own page rect. **Deliberately not routed through `office_convert`**: that function's target-extension whitelist (`{'pdf','docx','xlsx','txt','csv'}`) excludes `pptx`, and this pure-Python path works without the optional worker. |
| PDF → JPG/PNG | ⬜ | `render_page_png` already renders one page; add bulk "export all pages" + zip download. |
| PDF → Text | ⬜ | Trivial: `page.get_text('text')` per page, already used internally in `ai_insights`. |
| PDF → HTML | ⬜ | New: `page.get_text('html')` (PyMuPDF supports this natively) per page, concatenated. |
| PDF → Markdown | ⬜ | New: no existing converter. Use `page.get_text('text')` + pdfplumber table detection and a small heuristic formatter (headings from font-size deltas already computed in `get_text('dict')`), or evaluate `pymupdf4llm` as a new dependency if quality requires it (see §4). |

### D. Edit PDF
| Tool | Status | Notes / reuse |
|---|---|---|
| Edit PDF Text (in place) | ⬜ | Hardest item in this category: true text replacement needs PyMuPDF's redaction trick (`add_redact_annot` over old text + `apply_redactions` + `insert_text` at the same spot) rather than a text-layer edit (PDF has no native "edit text" concept). Scope as a v2 item; document the limitation to the user up front. |
| Add Text | ✅ | `edit_pdf(op='add_text')`. |
| Add Images | ✅ | `edit_pdf(op='insert_image')`. |
| Add Shapes | ⬜ | New: `page.draw_rect/draw_line/draw_circle/draw_line` with arrow heads (PyMuPDF `Shape` API) — small addition next to `add_text`. |
| Highlight Text | ⬜ | New: `page.add_highlight_annot(quad)` over search-hit quads (search infra already exists in `search_pdf`). |
| Add Comments/Annotations | ✅ | `edit_pdf(op='add_comment')`. |
| Draw on PDF (freehand ink) | ⬜ | New: `page.add_ink_annot(list_of_strokes)`, fed from a canvas pointer-capture UI (same canvas pattern already used for the signature pad, `PdfStudio.tsx:980-989`). |
| Add Watermarks | ✅ | `edit_pdf(op='watermark')`. |
| Add Page Numbers | ⬜ | Same item as Organize category — implement once, expose in both. |
| Sign PDF | ✅ | `sign_pdf`. |
| Fill PDF Forms | ⬜ | New: PyMuPDF `page.widgets()` enumerates AcroForm fields; set `.field_value` and `.update()`. |
| Extract Images from PDF | ⬜ | New: `page.get_images(full=True)` + `doc.extract_image(xref)`, zip all extracted images for download. |

### E. PDF Security
| Tool | Status | Notes / reuse |
|---|---|---|
| Protect with Password | ✅ | `encrypt_pdf` (AES-256). |
| Unlock Password-Protected PDF | ✅ | `decrypt_pdf`. |
| Redact Sensitive Information | ⬜ | New, and must use **true** redaction (`page.add_redact_annot(rect)` then `page.apply_redactions()`, which removes the underlying text/image data) — not a visual black box, which would leave the original text extractable. Flag this explicitly in the UI copy since it's a common mistake. |
| Compare Two PDF Documents | ✅ (elsewhere) | Deep-link to the existing Document Compare feature (§1, finding 1) — no new engine. |
| View PDF Metadata | ✅ (Phase 3) | `get_pdf_metadata` — standard fields (title/author/subject/keywords/creator/producer/dates) + whether XMP metadata is present. Shares the same editor panel as Remove Metadata. |
| Manage PDF Permissions | 🟡 | `encrypt_pdf` always sets a fixed `PDF_PERM_ACCESSIBILITY|PDF_PERM_PRINT` mask; expose the individual `fitz.PDF_PERM_*` flags (print/copy/edit/annotate) as checkboxes. |

### F. PDF Intelligence (AI)
| Tool | Status | Notes / reuse |
|---|---|---|
| AI PDF Summarizer | ✅ | `ai_insights` (no question). |
| Chat with PDF | 🟡 | `ai_insights` is one-shot Q&A, not a running conversation with memory; needs a per-doc message history (store alongside `audit.json`) and a loop prompt that includes prior turns. |
| Ask Questions About PDF | ✅ | `ai_insights(question=...)`. |
| Extract Tables from PDF | 🟡 | pdfplumber table extraction is already used internally by `convert_pdf_to_word`; expose standalone with CSV/XLSX export (reuses the PDF→Excel work in Convert). |
| Extract Key Information | ⬜ | New prompt variant of `local_ai.generate_json` requesting structured key-value pairs instead of free-text insights. |
| Translate PDF | ⬜ | New: needs a translation-capable local model prompt via `local_ai`; if the configured local model can't translate reliably, document as a known limitation (no new external translation dependency per the "no cloud" requirement). |
| Convert PDF into Structured Data | ⬜ | New prompt variant of `local_ai.generate_json` targeting a user-supplied JSON schema. |
| Generate Reports from PDF | ⬜ | New: combine `ai_insights` + `ai_create_pdf`'s reportlab pipeline into one "summarize then re-publish as a formatted report PDF" tool. |
| Explain Technical Documents | 🟡 | Specialized prompt variant of `ai_insights` (engineering-document system prompt). |
| Compare Technical Specifications | ⬜ | New: combine `document_pdf_comparison.compare()` (textual diff) with an `local_ai` pass that explains the *engineering significance* of the diffed rows, rather than a second diff engine. |

### Editor experience (spec §2)
Thumbnail nav, zoom controls, drag-drop page reorder, and undo/redo are **all missing** from the
current `PdfStudio.tsx` viewer (it has single/scroll-all view and fixed server-side render zoom
only). Single/multi-page view toggle (`scrollAll`) already exists. Undo/redo is the biggest gap:
today every edit mutates the on-disk working PDF directly with no history — needs either (a) a
simple linear undo stack of whole-file snapshots in `WORK/pdf_studio/<uid>/<doc_id>/history/`
(cheap, given PDFs here are small engineering documents) or (b) deferring writes until "Save"
(bigger change). Recommend (a) for phase 1.

## 3. Backend architecture

### 3.1 Package layout
Convert `backend/core/pdf_studio.py` into a **sub-package**, matching the repo's dominant
convention (`workhub_intelligence/`, `workhub_studio/`, `chopper_actions/` — confirmed verbatim
empty-docstring `__init__.py`, no re-exports, consumers import submodules directly, e.g.
`backend/api/workhub_studio.py:7`):

```
backend/core/pdf_studio/
  __init__.py          # docstring only, no re-exports
  runtime.py           # _doc_dir/_pdf_path/_meta_path/_audit_path/_append_audit (moved as-is)
  organize.py          # merge, split, extract, remove, reorder, rotate, crop, page numbers, scan-to-pdf
  optimize.py          # compress, repair, ocr (cross-platform + Windows fallback), flatten, pdf/a, metadata strip
  convert.py           # to-PDF and from-PDF conversions (delegates to workhub_intelligence.documents.office_convert
                        # and workhub_studio.exporting.render_pdf for the office/html paths)
  editing.py           # today's edit_pdf ops + shapes/highlight/ink/forms/image-extract additions
  esignature.py        # sign_pdf (moved as-is)
  security.py          # encrypt/decrypt/redact/metadata/permissions
  ai_tools.py           # ai_insights/ai_create_pdf + new chat/translate/structured-data/report tools
  search.py            # search_pdf, render_page_png, _extract_index (moved as-is)
  jobs.py              # the async job wrapper described in §3.2, specific to pdf_studio's slow ops
```
Each submodule imports `WORK, EXPORTS` from `backend.core.runtime` directly and keeps the existing
`PDF_STUDIO_ROOT = WORK / 'pdf_studio'` and `EXPORTS / 'pdf_studio' / uuid4().hex` conventions —
exactly as `backend/core/pdf_studio.py:17-19` does today; nothing about the storage layout changes.
`backend/api/pdf_studio.py` currently never imports `WORK`/`EXPORTS` directly (confirmed by grep)
— keep it that way; all path logic stays in `core/`.

For the ~15 genuinely new, independent one-shot tools (compress, repair, crop, add-page-numbers,
scan-to-pdf, flatten, pdf/a, strip-metadata, redact, extract-images, fill-forms, draw/shapes/
highlight, pdf↔markdown, structured-data/report AI tools), prefer the **self-registering plugin
pattern** already used by `chopper_actions/actions/*.py` (each file registers itself on import,
`registry.py:89-94` imports each for its side effect) over a 40-branch `if/elif` dispatcher. This
keeps `backend/api/pdf_studio.py` from becoming an unmaintainable single file as tools are added
incrementally across phases.

### 3.2 Async jobs for slow operations
Copy `backend/api/compare_export_jobs.py`'s pattern verbatim for OCR, compression, and any
multi-file/multi-page batch operation — this **is** the repo's established background-job
convention (there is no websocket infrastructure anywhere in the codebase; the frontend always
polls):
- Module-level `ThreadPoolExecutor(max_workers=2)` + in-memory `ACTIVE` dict guarded by a
  `threading.RLock()`.
- Job state persisted to `EXPORTS/'pdf_studio'/<job_id>/manifest.json` so status survives a
  process restart.
- `POST .../jobs` submits and returns immediately with the queued state; `GET
  .../jobs/{job_id}` is polled by the frontend via the same recursive-`setTimeout` pattern as
  `src/features/compare/CompareReports.tsx:45,63-65`.
- Cap concurrent jobs per user (2, matching the existing precedent) and dedupe identical in-flight
  requests by a sha256 fingerprint of the request payload.

Fast, synchronous ops (add text, rotate one page, watermark, encrypt, etc.) keep today's direct
request/response style — don't over-engineer trivial operations into jobs.

### 3.3 Temp files & cleanup
No change needed to the conventions, just continuity: `WORK/pdf_studio/<uid>/<doc_id>/` for the
live working document (already swept by `clear_temporary_workspaces()` /
`backend/core/runtime.py:168-202`, which skips any directory a running job holds via
`backend/core/jobs.py`'s `ACTIVE` lock), `EXPORTS/pdf_studio/<uuid>/` for one-off downloads
(**never auto-purged anywhere in this codebase today** — `CACHE_TTL_SECONDS` is defined in
`runtime.py` but unread by any cleanup routine; this is accepted existing behavior, not a bug to
fix as part of this feature).

## 4. Python dependencies

Already available and sufficient for most of the Organize/Edit/Security categories:
`PyMuPDF` (fitz), `pypdf`, `pypdfium2`, `pdfplumber`, `python-docx`, `python-pptx`, `openpyxl`,
`reportlab`, `Pillow`, `playwright`, `svglib`, `cryptography`.

New dependencies to add to `backend_requirements.txt`, scoped tightly to what's actually missing:

| Package | For | Notes |
|---|---|---|
| `pikepdf` | Repair PDF, stronger PDF/A assistance, more robust compression than a plain PyMuPDF re-save | Pure-Python-friendly (wraps qpdf); no COM/LibreOffice dependency. |
| *(none — reuse)* | OCR PDF, Office↔PDF conversion | Already available via the Intelligence worker's `ocrmypdf`/`tesseract`/`libreoffice` binaries (`deploy/intelligence/requirements.txt`) — **do not** add a second OCR/conversion stack to the main backend; see Decision D1 in §9 for how the main container reaches them. |
| `pymupdf4llm` (optional, evaluate first) | PDF → Markdown quality | Only add if the hand-rolled heuristic formatter (font-size-delta headings + pdfplumber tables) proves insufficient in testing; keep the dependency list minimal otherwise. |

No new OS-level packages for the *main* `Dockerfile` runtime are required if Decision D1 (below)
routes OCR/office-conversion calls to the existing Intelligence worker rather than installing
LibreOffice/Tesseract a second time in the primary container.

## 5. Frontend architecture

### 5.1 New dashboard, existing editor kept as-is
Per the reference screenshot (category cards + drag-drop + search + recent tools/history), add a
**new root component** rather than retrofitting the current single-document editor:

- `src/features/assist/PdfStudioDashboard.tsx` + `pdf-studio-dashboard.css` (new).
- `src/features/assist/PdfStudio.tsx` stays exactly as-is and becomes the "editor" view opened
  once a document is loaded from Organize/Edit-category tools that need the interactive page
  viewer (search, place-text/image, sign, EPLAN terminal nav). One-shot batch tools (merge, split,
  compress, convert, encrypt, etc.) get lightweight modal/panel flows that don't need the full
  page-by-page viewer.
- Wiring mirrors the existing lazy-load pattern exactly
  (`AssistWorkspace.tsx:7` `const PdfStudio=lazy(...)`, line 48 `{pdfOpened && <Suspense>...}`):
  add `const PdfStudioDashboard=lazy(...)` as a sibling, render it by default for the `'pdf'` tab,
  and have a category-card/tool click push into the existing `PdfStudio` editor view (same
  technique as `PresentationStudio.tsx`'s `routeParams()`-driven view switch).

### 5.2 Component conventions to follow (no component library exists)
Confirmed: `src/shared/ui.tsx` only exports `Badge` and `Detail` — **there is no shared
Button/Card/Icon component library**. "Reusing conventions" here means reusing plain CSS classes
already defined in `src/styles.css` (`.btn`/`.btn.primary`/`.card`/`.uploadCard`/`.search`/
`.chip`/`.table`/`.badge`/`.dashboardGrid`) applied to native elements, plus per-file direct
`lucide-react` icon imports — not importing JSX components.

Recommended breakdown for `PdfStudioDashboard.tsx`:
- Header: icon + title/subtitle left (same layout as `PresentationStudio.tsx:38`), `.search` input
  right for tool search.
- Category grid: six `.pdfCategoryCard` buttons, same CSS-grid shape as
  `EngineeringTools.tsx:9-27`'s `.engineeringToolCard`/`.engineeringToolsGrid` (`auto-fit,
  minmax(260px,1fr)`), reusing the icons already imported in `PdfStudio.tsx` (Layers, Wand2,
  FileText, PenTool, Lock, Sparkles) for visual continuity.
- Upload area: the drag-and-drop block pattern from `PresentationStudio.tsx:39`
  (`onDragOver`/`onDrop` + hidden `<input type=file>` + `.btn` trigger), or the simpler
  `.uploadCard`/`.uploadIcon`/`.fileName` classes already in `styles.css` for single-file tools.
- Recent tools / processing history: `.table` rows or stacked `.card` blocks, status shown via
  the existing `Badge` component (`src/shared/ui.tsx`) rather than a new status-pill style.
- CSS var style: use `pdf-studio.css`'s fallback convention (`var(--panel,#ffffff)`), since the
  dashboard lives directly alongside that file, even though `presentation-studio.css` uses the
  no-fallback style elsewhere — pick one per file, not globally.

**Do not touch** `src/features/compare/PLCPDFCompare.tsx` — it has unrelated uncommitted local
changes right now.

### 5.3 Editor experience additions (spec §2 gaps)
Add to `PdfStudio.tsx` incrementally, not as a rewrite: thumbnail strip (new left rail, `fitz`
already renders page PNGs via the existing `/page/{n}.png` endpoint at low zoom for thumbnails),
zoom in/out (client-side CSS transform on top of the existing rendered PNG, or a `zoom` query
param already supported server-side at `GET .../page/{n}.png?zoom=`), drag-and-drop thumbnail
reorder (calls the new `reorder` backend op), and a linear undo/redo stack backed by the
`history/` snapshot directory described in §2's Editor Experience gap note.

## 6. Chopper AI integration (natural-language tool invocation)

**Reuse the existing Chopper Command Layer** (`backend/core/chopper_actions/`) — it is the exact
mechanism the spec's examples ("Merge these three PDF files", "Compress this project report")
need, and PDF Studio is not wired into it today (verified: no reference to `chopper_actions` in
either `pdf_studio.py` file). This is the only generic NL→function router in the codebase;
`chopper_tasks.py` and `chopper_guided_task.py` are unrelated, narrower mechanisms and should not
be modeled on.

For each PDF Studio action to expose conversationally:
1. Add `backend/core/chopper_actions/actions/pdf_studio_<tool>.py`, modeled on
   `actions/bytecheck.py`: regex `patterns` requiring a verb + PDF-noun phrase (to avoid colliding
   with the question-prefix guard in `router.py:77-91`), ordered `SlotDef`s for required inputs,
   a `_run(slots, user)` that calls the **existing** `backend/core/pdf_studio/*` functions (never
   re-implement), and a deterministic `_summarize(result)`.
2. Register it: `register(ActionEntry(id='pdf_studio_merge', ...))`, then add the one import line
   to `_register_builtin_actions()` in `registry.py` (same pattern as the six existing builtins).
3. This automatically inherits, with zero new wiring into `assist.py`: HMAC-signed single-use plan
   confirmation (`plan_security.py`) — the user sees and explicitly confirms "Merge A.pdf + B.pdf
   → merged.pdf" before it runs — permission checks (`permissions.py`), and JSON-line audit
   logging (`audit.py`).

**New gap to close first:** `SlotKind` (`registry.py:17-22`) only has `PROJECT`/`METADATA`/
`CHOICE`/`TEXT` — none represent "a set of already-uploaded PDF files" or "an attachment". Add a
new `SlotKind.FILES` (or reuse the chat's existing attachment-upload mechanism, if
`assist_attachments.py` exposes file references by id) before any multi-file action (merge,
compare) can be built; single-file actions (compress, OCR, split a specific open document) don't
need this and can ship first.

**Known gotcha to carry forward, not silently fix:** `permissions.py`'s `user_has_permission()`
and `module_permitted()` are **permissive by default** (no `pilot_users`/`pilot_roles` configured
⇒ every user passes; `workspaceModules is None` ⇒ no gate). A new PDF Studio action is reachable by
any user unless an admin explicitly configures restrictions — this matches the current behavior of
every other registered action, so it's a pre-existing posture to be aware of, not something this
feature should silently change.

## 7. Implementation phases & testing strategy

Each phase ships independently reviewable/working code, per repo convention of one dated
`docs/*.md` note per shipped increment; **no phase touches
`src/features/compare/PLCPDFCompare.tsx`**.

1. **Dashboard shell.** `PdfStudioDashboard.tsx` + CSS, six category cards, search, wiring into
   `AssistWorkspace.tsx`, recent-tools/history backed by the existing `audit.json` per doc plus a
   new lightweight cross-document "recent tools used" list in `WORK/pdf_studio/<uid>/recent.json`.
   No new backend tool logic — this phase only re-surfaces existing tools (merge, PDF→Word, OCR,
   sign, encrypt, AI) through the new entry point, proving the navigation model end-to-end.
   *Test:* component test / manual click-through of all six category cards reaching a working tool.
2. **Organize PDF.** Split, bulk extract/remove pages, reorder (+thumbnail grid UI), crop, add
   page numbers, scan-to-pdf. *Test:* extend `tests/test_pdf_studio.py` with one assertion per new
   `core.organize.*` function, mirroring the existing style (build a tiny reportlab PDF fixture,
   call the function, assert on page count/content).
3. **Optimize PDF.** Compress, repair, flatten, PDF/A, strip metadata, plus resolving the
   OCR platform split (Decision D1). *Test:* same pattern; additionally a platform-conditional test
   (skip OCR-via-`ocrmypdf` assertions when the binary isn't on PATH, matching how
   `workhub_intelligence` already treats worker-binary absence as `ServiceUnavailable`, not a hard
   failure).
4. **Convert PDF.** Both directions; office conversions call `workhub_intelligence.documents.
   office_convert`, HTML conversions call `workhub_studio.exporting.render_pdf`. *Test:* round-trip
   assertions (e.g. PDF→Excel→reopen with openpyxl and check cell content) per tool.
5. **Edit PDF additions.** Shapes, highlight, ink drawing, form fill, image extraction; editor UX
   additions (thumbnails, zoom, undo/redo). Text-replace-in-place scoped as a clearly-labeled v2
   item (§2 rationale). *Test:* one test per new `edit_pdf`-style op, plus a manual editor
   walkthrough (per this repo's UI-testing norm — no frontend test runner was found for this
   feature area).
6. **PDF Security additions.** Real redaction, metadata view, granular permissions, and the
   Compare-Two-PDFs deep link into the existing Document Compare feature. *Test:* a redaction test
   that asserts the redacted text is actually unextractable afterward (`page.get_text()` no longer
   contains it) — not just visually covered.
7. **PDF Intelligence additions.** Chat-with-PDF history, key-info extraction, translate,
   structured-data extraction, report generation, spec comparison (built on
   `document_pdf_comparison.compare()` + a `local_ai` explanation pass). *Test:* assert on the
   deterministic non-AI parts (history persistence, schema validation) and treat AI-text-quality
   assertions as smoke tests only, consistent with how `ai_insights` is tested today (shape, not
   wording).
8. **Chopper AI wiring.** One `chopper_actions/actions/pdf_studio_<tool>.py` per tool prioritized
   by how naturally it maps to a short voice/chat command (merge, compress, OCR, summarize,
   convert-to-word first; multi-file actions blocked on the new `SlotKind.FILES` work). *Test:*
   one router-level test per action asserting pattern match → plan card → confirmed execution →
   audit log entry, mirroring however `bytecheck`'s action is tested today (if a test exists;
   otherwise this introduces the first one for this layer).

## 8. Risks / open decisions requiring a choice before implementation

- **D1 — OCR & office-conversion platform split. DECIDED and IMPLEMENTED (Phase 3/4), simpler than
  originally planned.** Reading `deploy/intelligence/compose.yaml` (the piece explicitly deferred
  here before) showed the "Intelligence worker" is **not** a separate code path reached via a job
  queue for these two tools — its `app`/`project-document-worker` services run the *same*
  application image, just built from `deploy/intelligence/Dockerfile` with OCRmyPDF/Tesseract/
  LibreOffice additionally installed. The job-queue system in `workhub_intelligence/job_runner.py`
  + `jobs.py` exists for WorkHub's own project/file-scoped features and is irrelevant here. The
  actual, simpler integration implemented:
  - **PDF/A** (`convert_to_pdfa`): detects `shutil.which('ocrmypdf')` at call time and shells out
    directly (`ocrmypdf --skip-text --output-type pdfa`) — no job queue, no WorkHub project
    coupling. Raises a clear, honest error (not a fake/partial PDF/A) when the binary isn't present
    because this deployment doesn't include the optional overlay.
  - **Word/Excel/PowerPoint → PDF** (`office_file_to_pdf`): `workhub_intelligence.documents
    .office_convert(path, 'pdf')` turned out to be a **standalone function with no project/job
    coupling at all** — it was directly importable and callable from `pdf_studio.py` with zero
    adapter code.
  - **PDF → PowerPoint** deliberately does **not** use `office_convert` (its target-extension
    whitelist excludes `pptx`) and instead renders pages as images via pure PyMuPDF + `python-pptx`
    — this has the added benefit of working in *every* deployment, not just ones with the optional
    worker.
  - OCR PDF (Optimize category) remains the pre-existing Windows-COM implementation from before
    Phase 3 — **not touched in Phase 3/4**, still tracked as a known gap for a later phase.
- **Compress/Repair library choice — DECIDED (Phase 3).** `pikepdf` for Repair (added to
  `backend_requirements.txt`, no system binary dependency); Compress uses PyMuPDF's own
  `page.replace_image()` + Pillow JPEG re-encode (opaque images only) rather than a second
  dependency — no Ghostscript involved for either.
- **Redact must be true redaction**, not a visual overlay — called out explicitly in §2 and §7
  because it's a security-sensitive tool and the easy-to-write version (drawing a black box) is
  wrong.
- **EXPORTS is never purged** anywhere in this codebase (confirmed, not assumed) — PDF Studio's
  one-off export directories will accumulate indefinitely under today's accepted behavior; flag
  to the user as a pre-existing platform characteristic, not something this feature should
  special-case.
