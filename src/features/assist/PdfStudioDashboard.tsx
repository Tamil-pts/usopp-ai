import {useEffect, useRef, useState} from 'react';
import {
  ChevronRight,
  Clock,
  Gauge,
  History,
  Layers,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Upload,
  Wand2,
} from 'lucide-react';
import PdfStudio, {type ToolTab} from './PdfStudio';
import {userStorage} from '../../shared/userStorage';
import './pdf-studio-dashboard.css';

type ToolStatus = 'ready' | 'partial' | 'soon';

interface ToolDef {
  id: string;
  label: string;
  description: string;
  status: ToolStatus;
  tab: ToolTab;
  /** Routes to the existing Document Compare feature instead of the PDF Studio editor. */
  compare?: boolean;
  /** Opens a multi-file picker and merges the selection via /merge-many instead of opening the editor directly. */
  merge?: boolean;
  /** Opens a single-office-file picker and converts it via /office-to-pdf instead of opening the editor directly. */
  officeToPdf?: boolean;
  /** Opens a multi-file picker, uploads each, then OCRs them all via /batch-ocr instead of opening the editor directly. */
  batchOcr?: boolean;
}

interface CategoryDef {
  id: string;
  label: string;
  description: string;
  Icon: typeof Layers;
  tools: ToolDef[];
}

interface RecentTool {
  toolId: string;
  label: string;
  categoryLabel: string;
  tab: ToolTab;
  timestamp: number;
}

interface RecentDoc {
  docId: string;
  filename: string;
  pageCount: number;
  lastAction: string;
  lastDetail: string;
  lastTimestamp: string;
}

const CATEGORIES: CategoryDef[] = [
  {
    id: 'organize', label: 'Organize PDF', Icon: Layers,
    description: 'Merge, split, extract, rotate and reorder pages.',
    tools: [
      {id: 'merge', label: 'Merge PDF', description: 'Combine two or more PDF files into one document.', status: 'ready', tab: 'organize', merge: true},
      {id: 'split', label: 'Split PDF', description: 'Split a PDF into separate files by page range.', status: 'ready', tab: 'organize'},
      {id: 'extract-pages', label: 'Extract PDF Pages', description: 'Pull selected pages into a new standalone PDF.', status: 'ready', tab: 'organize'},
      {id: 'remove-pages', label: 'Remove PDF Pages', description: 'Delete selected pages from a PDF.', status: 'ready', tab: 'organize'},
      {id: 'reorder-pages', label: 'Reorder PDF Pages', description: 'Drag pages into a new order.', status: 'ready', tab: 'organize'},
      {id: 'rotate-pages', label: 'Rotate PDF Pages', description: 'Rotate one or all pages.', status: 'ready', tab: 'organize'},
      {id: 'organize-grid', label: 'Organize PDF', description: 'Thumbnail view to reorder, delete and rotate at once.', status: 'ready', tab: 'organize'},
      {id: 'crop', label: 'Crop PDF', description: 'Trim page margins.', status: 'ready', tab: 'organize'},
      {id: 'page-numbers', label: 'Add Page Numbers', description: 'Stamp page numbers on every page.', status: 'ready', tab: 'organize'},
      {id: 'scan-to-pdf', label: 'Scan to PDF', description: 'Assemble photos or scans into a PDF.', status: 'soon', tab: 'edit'},
    ],
  },
  {
    id: 'optimize', label: 'Optimize PDF', Icon: Gauge,
    description: 'Compress, repair, OCR and clean up PDFs.',
    tools: [
      {id: 'compress', label: 'Compress PDF', description: 'Reduce file size with low, medium or high compression.', status: 'ready', tab: 'optimize'},
      {id: 'repair', label: 'Repair PDF', description: 'Detect and recover a damaged or malformed PDF.', status: 'ready', tab: 'optimize'},
      {id: 'ocr', label: 'OCR PDF', description: 'Make a scanned PDF searchable (OCRmyPDF/Tesseract, with a Windows fallback).', status: 'ready', tab: 'search'},
      {id: 'batch-ocr', label: 'Batch OCR', description: 'Run OCR across several scanned PDFs at once.', status: 'ready', tab: 'search', batchOcr: true},
      {id: 'flatten', label: 'Flatten PDF', description: 'Burn annotations and form fields into the page.', status: 'ready', tab: 'optimize'},
      {id: 'pdfa', label: 'Convert PDF to PDF/A', description: 'Convert and validate an archival PDF/A document.', status: 'ready', tab: 'optimize'},
      {id: 'strip-metadata', label: 'Remove PDF Metadata', description: 'View, edit or clear author, title and other document properties.', status: 'ready', tab: 'optimize'},
    ],
  },
  {
    id: 'convert', label: 'Convert PDF', Icon: RefreshCw,
    description: 'Convert to and from Word, Excel, PowerPoint, images, HTML and more.',
    tools: [
      {id: 'word-to-pdf', label: 'Word to PDF', description: 'Convert a .docx file to PDF.', status: 'ready', tab: 'search', officeToPdf: true},
      {id: 'excel-to-pdf', label: 'Excel to PDF', description: 'Convert a spreadsheet to PDF.', status: 'ready', tab: 'search', officeToPdf: true},
      {id: 'ppt-to-pdf', label: 'PowerPoint to PDF', description: 'Convert a presentation to PDF.', status: 'ready', tab: 'search', officeToPdf: true},
      {id: 'jpg-to-pdf', label: 'JPG to PDF', description: 'Combine images into a PDF.', status: 'soon', tab: 'edit'},
      {id: 'png-to-pdf', label: 'PNG to PDF', description: 'Combine images into a PDF.', status: 'soon', tab: 'edit'},
      {id: 'html-to-pdf', label: 'HTML to PDF', description: 'Render a web page or HTML file to PDF.', status: 'soon', tab: 'edit'},
      {id: 'text-to-pdf', label: 'Text to PDF', description: 'Convert plain text to a formatted PDF.', status: 'soon', tab: 'edit'},
      {id: 'pdf-to-word', label: 'PDF to Word', description: 'Convert a PDF into an editable .docx.', status: 'ready', tab: 'edit'},
      {id: 'pdf-to-excel', label: 'PDF to Excel', description: 'Extract tables into a spreadsheet.', status: 'ready', tab: 'search'},
      {id: 'pdf-to-ppt', label: 'PDF to PowerPoint', description: 'Turn each page into a slide.', status: 'ready', tab: 'search'},
      {id: 'pdf-to-jpg', label: 'PDF to JPG', description: 'Export pages as JPG images.', status: 'soon', tab: 'search'},
      {id: 'pdf-to-png', label: 'PDF to PNG', description: 'Export pages as PNG images.', status: 'soon', tab: 'search'},
      {id: 'pdf-to-text', label: 'PDF to Text', description: 'Extract plain text.', status: 'soon', tab: 'ai'},
      {id: 'pdf-to-html', label: 'PDF to HTML', description: 'Convert pages to HTML.', status: 'soon', tab: 'ai'},
      {id: 'pdf-to-markdown', label: 'PDF to Markdown', description: 'Convert pages to Markdown.', status: 'soon', tab: 'ai'},
    ],
  },
  {
    id: 'edit', label: 'Edit PDF', Icon: Wand2,
    description: 'Add text, images, shapes, annotations and signatures.',
    tools: [
      {id: 'edit-text', label: 'Edit PDF Text', description: 'Change existing text in place.', status: 'soon', tab: 'edit'},
      {id: 'add-text', label: 'Add Text', description: 'Place new text anywhere on a page.', status: 'ready', tab: 'edit'},
      {id: 'add-images', label: 'Add Images', description: 'Place an image anywhere on a page.', status: 'ready', tab: 'edit'},
      {id: 'add-shapes', label: 'Add Shapes', description: 'Draw rectangles, lines and circles.', status: 'soon', tab: 'edit'},
      {id: 'highlight', label: 'Highlight Text', description: 'Highlight found text.', status: 'soon', tab: 'search'},
      {id: 'comments', label: 'Add Comments and Annotations', description: 'Leave sticky-note style review comments.', status: 'ready', tab: 'edit'},
      {id: 'draw', label: 'Draw on PDF', description: 'Freehand ink annotation.', status: 'soon', tab: 'edit'},
      {id: 'watermark', label: 'Add Watermarks', description: 'Stamp a watermark across every page.', status: 'ready', tab: 'edit'},
      {id: 'page-numbers-edit', label: 'Add Page Numbers', description: 'Stamp page numbers on every page.', status: 'ready', tab: 'organize'},
      {id: 'sign', label: 'Sign PDF', description: 'Draw or stamp a signature with an audit trail.', status: 'ready', tab: 'sign'},
      {id: 'fill-forms', label: 'Fill PDF Forms', description: 'Fill in AcroForm fields.', status: 'ready', tab: 'security'},
      {id: 'extract-images', label: 'Extract Images from PDF', description: 'Save every embedded image.', status: 'soon', tab: 'edit'},
    ],
  },
  {
    id: 'security', label: 'PDF Security', Icon: ShieldCheck,
    description: 'Protect, unlock, redact and compare documents.',
    tools: [
      {id: 'protect', label: 'Protect PDF with Password', description: 'Encrypt a PDF with AES-256.', status: 'ready', tab: 'security'},
      {id: 'unlock', label: 'Unlock Password-Protected PDF', description: 'Remove password protection (authorized files only).', status: 'ready', tab: 'security'},
      {id: 'redact', label: 'Redact Sensitive Information', description: 'Permanently remove sensitive text — true redaction, not a visual overlay.', status: 'ready', tab: 'security'},
      {id: 'compare', label: 'Compare Two PDF Documents', description: 'Side-by-side review, numbered change list, comments and reviewed/pending status.', status: 'ready', tab: 'security', compare: true},
      {id: 'view-metadata', label: 'View PDF Metadata', description: 'See title, author and document properties.', status: 'ready', tab: 'optimize'},
      {id: 'permissions', label: 'Manage PDF Permissions', description: "Choose exactly what's allowed: print, copy, edit.", status: 'ready', tab: 'security'},
    ],
  },
  {
    id: 'intelligence', label: 'PDF Intelligence', Icon: Sparkles,
    description: 'Summarize, chat, extract and translate with local Chopper AI.',
    tools: [
      {id: 'summarize', label: 'AI PDF Summarizer', description: 'Get an executive summary and key points.', status: 'ready', tab: 'ai'},
      {id: 'chat', label: 'Chat with PDF', description: 'Ask follow-up questions, with source-page references in every answer.', status: 'ready', tab: 'ai'},
      {id: 'ask', label: 'Ask Questions About PDF', description: 'Ask a specific question and get a grounded answer.', status: 'ready', tab: 'ai'},
      {id: 'extract-tables', label: 'Extract Tables from PDF', description: 'Pull tables out as structured data.', status: 'ready', tab: 'ai'},
      {id: 'extract-key-info', label: 'Extract Key Information', description: 'Pull structured key facts from the document.', status: 'ready', tab: 'ai'},
      {id: 'translate', label: 'Translate PDF', description: 'Translate document content (requires a configured local AI model).', status: 'ready', tab: 'ai'},
      {id: 'structured-data', label: 'Convert PDF into Structured Data', description: 'Extract content into JSON.', status: 'ready', tab: 'ai'},
      {id: 'generate-report', label: 'Generate Reports from PDF', description: 'Turn a summary into a formatted report PDF.', status: 'ready', tab: 'ai'},
      {id: 'explain', label: 'Explain Technical Documents', description: 'Get a plain-language explanation.', status: 'ready', tab: 'ai'},
      {id: 'compare-specs', label: 'Compare Technical Specifications', description: 'Diff two spec documents and explain the engineering impact.', status: 'soon', tab: 'ai'},
    ],
  },
];

const RECENT_TOOLS_KEY = 'usopp_pdf_studio_recent_tools';

function readRecentTools(): RecentTool[] {
  try {
    const raw = userStorage.getItem(RECENT_TOOLS_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed.slice(0, 6) : [];
  } catch {
    return [];
  }
}

export default function PdfStudioDashboard({onCompareTwoPdfs}: {onCompareTwoPdfs?: () => void}) {
  const [view, setView] = useState<'dashboard' | 'editor'>('dashboard');
  const [activeCategory, setActiveCategory] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [editorProps, setEditorProps] = useState<{tab: ToolTab; file?: File | null; docId?: string}>({tab: 'search'});
  const [recent, setRecent] = useState<RecentDoc[]>([]);
  const [recentTools, setRecentTools] = useState<RecentTool[]>(() => readRecentTools());
  const [uploadError, setUploadError] = useState('');
  const [mergeBusy, setMergeBusy] = useState(false);
  const [mergeError, setMergeError] = useState('');
  const [officeBusy, setOfficeBusy] = useState(false);
  const [officeError, setOfficeError] = useState('');
  const [batchOcrBusy, setBatchOcrBusy] = useState(false);
  const [batchOcrError, setBatchOcrError] = useState('');
  const [batchOcrResults, setBatchOcrResults] = useState<Array<{docId: string; filename: string; status: string; recognizedWords?: number; error?: string}>>([]);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const mergeInputRef = useRef<HTMLInputElement>(null);
  const officeInputRef = useRef<HTMLInputElement>(null);
  const batchOcrInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (view !== 'dashboard') return;
    let active = true;
    fetch('/api/assist/pdf-studio/recent', {credentials: 'same-origin'})
      .then(res => res.json())
      .then(data => { if (active) setRecent(data.items || []); })
      .catch(() => {/* history is a convenience; ignore transient failures */});
    return () => { active = false; };
  }, [view]);

  const rememberTool = (category: CategoryDef, tool: ToolDef) => {
    const next = [
      {toolId: tool.id, label: tool.label, categoryLabel: category.label, tab: tool.tab, timestamp: Date.now()},
      ...recentTools.filter(r => r.toolId !== tool.id),
    ].slice(0, 6);
    setRecentTools(next);
    try { userStorage.setItem(RECENT_TOOLS_KEY, JSON.stringify(next)); } catch {/* best effort only */}
  };

  const openTool = (category: CategoryDef, tool: ToolDef) => {
    if (tool.status === 'soon') return;
    if (tool.compare) { onCompareTwoPdfs?.(); return; }
    if (tool.merge) { rememberTool(category, tool); mergeInputRef.current?.click(); return; }
    if (tool.officeToPdf) { rememberTool(category, tool); officeInputRef.current?.click(); return; }
    if (tool.batchOcr) { rememberTool(category, tool); batchOcrInputRef.current?.click(); return; }
    rememberTool(category, tool);
    setEditorProps({tab: tool.tab});
    setView('editor');
  };

  const runBatchOcr = async (files: FileList | null) => {
    const list = Array.from(files || []);
    if (!list.length) return;
    setBatchOcrBusy(true);
    setBatchOcrError('');
    setBatchOcrResults([]);
    try {
      const uploads = await Promise.all(list.map(async file => {
        const fd = new FormData();
        fd.append('file', file);
        const res = await fetch('/api/assist/pdf-studio/upload', {method: 'POST', credentials: 'same-origin', body: fd});
        const data = await res.json();
        if (!res.ok) throw new Error(`${file.name}: ${data.detail || 'upload failed'}`);
        return {docId: data.docId as string, filename: file.name};
      }));
      const res = await fetch('/api/assist/pdf-studio/batch-ocr', {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({docIds: uploads.map(u => u.docId)}),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Batch OCR failed.');
      const byId = new Map(uploads.map(u => [u.docId, u.filename]));
      setBatchOcrResults(data.items.map((item: {docId: string; status: string; recognizedWords?: number; error?: string}) => ({...item, filename: byId.get(item.docId) || item.docId})));
    } catch (e) {
      setBatchOcrError((e as Error).message);
    } finally {
      setBatchOcrBusy(false);
    }
  };

  const runOfficeToPdf = async (files: FileList | null) => {
    const file = files?.[0];
    if (!file) return;
    setOfficeBusy(true);
    setOfficeError('');
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await fetch('/api/assist/pdf-studio/office-to-pdf', {method: 'POST', credentials: 'same-origin', body: fd});
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Conversion failed.');
      setEditorProps({tab: 'search', docId: data.docId});
      setView('editor');
    } catch (e) {
      setOfficeError((e as Error).message);
    } finally {
      setOfficeBusy(false);
    }
  };

  const runMerge = async (files: FileList | null) => {
    const list = Array.from(files || []);
    if (list.length < 2) {
      setMergeError('Select at least two PDF files to merge.');
      return;
    }
    setMergeBusy(true);
    setMergeError('');
    try {
      const fd = new FormData();
      list.forEach(file => fd.append('files', file));
      const res = await fetch('/api/assist/pdf-studio/merge-many', {method: 'POST', credentials: 'same-origin', body: fd});
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Merge failed.');
      setEditorProps({tab: 'organize', docId: data.docId});
      setView('editor');
    } catch (e) {
      setMergeError((e as Error).message);
    } finally {
      setMergeBusy(false);
    }
  };

  const openRecentTool = (item: RecentTool) => {
    setEditorProps({tab: item.tab});
    setView('editor');
  };

  const openRecentDoc = (docId: string) => {
    setEditorProps({tab: 'search', docId});
    setView('editor');
  };

  const handleDroppedFiles = (files: FileList | null) => {
    const file = files?.[0];
    if (!file) return;
    if (!/\.pdf$/i.test(file.name) && file.type !== 'application/pdf') {
      setUploadError('Choose a PDF file.');
      return;
    }
    setUploadError('');
    setEditorProps({tab: 'search', file});
    setView('editor');
  };

  if (view === 'editor') {
    return (
      <PdfStudio
        initialTab={editorProps.tab}
        initialFile={editorProps.file}
        initialDocId={editorProps.docId}
        onBack={() => setView('dashboard')}
      />
    );
  }

  const query = searchQuery.trim().toLowerCase();
  const searching = query.length > 0;
  const matches = (tool: ToolDef) => !query || tool.label.toLowerCase().includes(query) || tool.description.toLowerCase().includes(query);

  return (
    <div className="pdfDashboardRoot">
      <input
        ref={mergeInputRef}
        type="file"
        accept=".pdf,application/pdf"
        multiple
        hidden
        onChange={e => { void runMerge(e.target.files); e.target.value = ''; }}
      />
      <input
        ref={officeInputRef}
        type="file"
        accept=".docx,.xlsx,.pptx"
        hidden
        onChange={e => { void runOfficeToPdf(e.target.files); e.target.value = ''; }}
      />
      <input
        ref={batchOcrInputRef}
        type="file"
        accept=".pdf,application/pdf"
        multiple
        hidden
        onChange={e => { void runBatchOcr(e.target.files); e.target.value = ''; }}
      />

      <header className="pdfDashboardHeader">
        <div>
          <h1>PDF Studio</h1>
          <p>Document management and intelligence</p>
        </div>
        <span className="badge pass">Local processing</span>
      </header>

      {mergeBusy && <div className="pdfStudioStatus" role="status">Merging PDF files…</div>}
      {mergeError && <div className="pdfStudioError" role="alert">{mergeError}</div>}
      {officeBusy && <div className="pdfStudioStatus" role="status">Converting to PDF…</div>}
      {officeError && <div className="pdfStudioError" role="alert">{officeError}</div>}
      {batchOcrBusy && <div className="pdfStudioStatus" role="status">Running OCR on {batchOcrResults.length || '…'} file(s)…</div>}
      {batchOcrError && <div className="pdfStudioError" role="alert">{batchOcrError}</div>}
      {!batchOcrBusy && batchOcrResults.length > 0 && (
        <section className="pdfDashboardRow">
          <strong>Batch OCR results</strong>
          <div className="pdfListScroll">
            {batchOcrResults.map(item => (
              <button
                type="button"
                key={item.docId}
                className="pdfJumpItem"
                disabled={item.status !== 'completed'}
                onClick={() => { setEditorProps({tab: 'search', docId: item.docId}); setView('editor'); }}
              >
                <span>{item.filename}</span>
                <span>{item.status === 'completed' ? `${item.recognizedWords ?? 0} words recognized` : (item.error || 'failed')}</span>
              </button>
            ))}
          </div>
        </section>
      )}

      <div className="pdfDashboardSearch">
        <Search size={14}/>
        <input
          aria-label="Search PDF tools"
          value={searchQuery}
          onChange={e => setSearchQuery(e.target.value)}
          placeholder="Search all PDF tools…"
        />
      </div>

      <div
        className="pdfDashboardDrop"
        onDragOver={e => e.preventDefault()}
        onDrop={e => { e.preventDefault(); handleDroppedFiles(e.dataTransfer.files); }}
      >
        <input
          ref={fileInputRef}
          type="file"
          accept=".pdf,application/pdf"
          hidden
          onChange={e => { handleDroppedFiles(e.target.files); e.target.value = ''; }}
        />
        <Upload size={26}/>
        <strong>Drop your documents here</strong>
        <span>PDF, Word, Excel, PowerPoint and images</span>
        <button type="button" className="btn primary" onClick={() => fileInputRef.current?.click()}>Choose a file</button>
        {uploadError && <p className="pdfStudioError" role="alert">{uploadError}</p>}
      </div>

      {recentTools.length > 0 && !searching && (
        <section className="pdfDashboardRow">
          <strong><Clock size={14}/> Recently used tools</strong>
          <div className="pdfDashboardChipRow">
            {recentTools.map(item => (
              <button type="button" key={item.toolId} className="chip" onClick={() => openRecentTool(item)}>
                {item.label}
              </button>
            ))}
          </div>
        </section>
      )}

      <section className="pdfDashboardCategories">
        {CATEGORIES.map(category => {
          const visibleTools = category.tools.filter(matches);
          if (searching && visibleTools.length === 0) return null;
          const isOpen = searching || activeCategory === category.id;
          return (
            <div className="pdfCategoryBlock" key={category.id}>
              <button
                type="button"
                className="pdfCategoryCard"
                aria-expanded={isOpen}
                title={category.description}
                onClick={() => setActiveCategory(current => current === category.id ? null : category.id)}
              >
                <category.Icon size={22}/>
                <div>
                  <h3>{category.label}</h3>
                  <p>{category.tools.map(t => t.label).slice(0, 5).join(' · ')}</p>
                </div>
                <ChevronRight className={'pdfCategoryChevron' + (isOpen ? ' open' : '')} size={16}/>
              </button>
              {isOpen && (
                <div className="pdfToolGrid">
                  {visibleTools.map(tool => (
                    <button
                      type="button"
                      key={tool.id}
                      className="pdfToolTile"
                      disabled={tool.status === 'soon'}
                      title={tool.status === 'soon' ? 'Planned for a later phase' : tool.description}
                      onClick={() => openTool(category, tool)}
                    >
                      <span className="pdfToolTileHead">
                        <strong>{tool.label}</strong>
                        <span className={'badge' + (tool.status === 'ready' ? ' pass' : tool.status === 'partial' ? ' warn' : '')}>
                          {tool.status === 'ready' ? 'Ready' : tool.status === 'partial' ? 'Partial' : 'Coming soon'}
                        </span>
                      </span>
                      <p>{tool.description}</p>
                    </button>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </section>

      {recent.length > 0 && (
        <section className="pdfDashboardRow">
          <strong><History size={14}/> Recent processing history</strong>
          <div className="pdfListScroll">
            {recent.map(item => (
              <button type="button" key={item.docId} className="pdfJumpItem" onClick={() => openRecentDoc(item.docId)}>
                <span>{item.filename} <small>({item.pageCount} page{item.pageCount === 1 ? '' : 's'})</small></span>
                <span>{item.lastDetail || item.lastAction}{item.lastTimestamp ? ` · ${new Date(item.lastTimestamp).toLocaleString()}` : ''}</span>
              </button>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
