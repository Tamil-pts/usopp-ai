import {useEffect, useRef, useState} from 'react';
import {
  Archive,
  BookOpen,
  Braces,
  ChevronLeft,
  ChevronRight,
  Crop,
  Download,
  EyeOff,
  FileOutput,
  FilePlus2,
  FileText,
  GripVertical,
  Hash,
  Image as ImageIcon,
  KeyRound,
  Languages,
  Layers,
  Layers2,
  ListChecks,
  Lock,
  MessageCircle,
  MessageSquarePlus,
  Minimize2,
  Move,
  PenTool,
  RotateCw,
  ScanSearch,
  Scissors,
  Search,
  ShieldCheck,
  Sparkles,
  Table,
  Tag,
  Trash2,
  Unlock,
  Upload,
  Wand2,
  Wrench,
} from 'lucide-react';
import './pdf-studio.css';

interface TerminalHit {
  terminal: string;
  page: number;
  x: number;
  y: number;
  w: number;
  h: number;
  pageWidth: number;
  pageHeight: number;
}

interface SearchHit {
  page: number;
  text: string;
  x: number;
  y: number;
  w: number;
  h: number;
  pageWidth: number;
  pageHeight: number;
}

interface PdfLink {
  fromPage: number;
  toPage: number;
  x: number;
  y: number;
  w: number;
  h: number;
}

interface PdfComment {
  page: number;
  x: number;
  y: number;
  text: string;
  author: string;
}

interface AuditEntry {
  id: number;
  action: string;
  detail: string;
  user: string;
  timestamp: string;
  sha256: string;
}

interface PdfDocInfo {
  docId: string;
  filename: string;
  pageCount: number;
  encrypted: boolean;
  isScanned: boolean;
  terminals: TerminalHit[];
  links: PdfLink[];
  comments?: PdfComment[];
  pages: Array<{page: number; width: number; height: number; wordCount: number}>;
  audit: AuditEntry[];
}

export type ToolTab = 'search' | 'edit' | 'organize' | 'optimize' | 'sign' | 'security' | 'ai';

interface PdfStudioProps {
  initialTab?: ToolTab;
  initialFile?: File | null;
  initialDocId?: string;
  onBack?: () => void;
}

/** A collapsible tool card — keeps dense tabs (Optimize/Security/AI Tools) scannable instead of
 * one long scrolling column of stacked sections. */
function ToolSection({icon, title, subtitle, defaultOpen, children}: {icon: React.ReactNode; title: string; subtitle?: string; defaultOpen?: boolean; children: React.ReactNode}) {
  return (
    <details className="pdfAccordion" open={defaultOpen}>
      <summary>{icon}{title}{subtitle && <span className="pdfAccordionSubtitle">{subtitle}</span>}</summary>
      <div className="pdfAccordionBody">{children}</div>
    </details>
  );
}

export default function PdfStudio({initialTab, initialFile, initialDocId, onBack}: PdfStudioProps = {}) {
  const [doc, setDoc] = useState<PdfDocInfo | null>(null);
  const [page, setPage] = useState(1);
  const [scrollAll, setScrollAll] = useState(false);
  const [renderTick, setRenderTick] = useState(0);
  const [toolTab, setToolTab] = useState<ToolTab>(initialTab || 'search');
  const [busy, setBusy] = useState('');
  const [status, setStatus] = useState('');
  const [error, setError] = useState('');

  // Search & Terminal highlight
  const [query, setQuery] = useState('');
  const [termFilter, setTermFilter] = useState('');
  const [searchHits, setSearchHits] = useState<SearchHit[]>([]);
  const [activeHighlight, setActiveHighlight] = useState<{page: number; x: number; y: number; w: number; h: number; pageWidth: number; pageHeight: number} | null>(null);

  // Click / Drag placement coordinates in PDF points
  const [pin, setPin] = useState<{page: number; x: number; y: number}>({page: 1, x: 72, y: 100});
  const [dragItem, setDragItem] = useState<'text' | 'image' | null>(null);
  const dragStageRef = useRef<HTMLDivElement | null>(null);

  // Edit fields
  const [addTextVal, setAddTextVal] = useState('');
  const [addTextSize, setAddTextSize] = useState(14);
  const [addTextColor, setAddTextColor] = useState('#0f172a');
  const [commentVal, setCommentVal] = useState('');
  const [watermarkVal, setWatermarkVal] = useState('CONFIDENTIAL');

  // Image tool (with drag & resize)
  const [processedImgUrl, setProcessedImgUrl] = useState('');
  const [imgSize, setImgSize] = useState<{w: number; h: number}>({w: 160, h: 110});

  // Organize fields: thumbnail grid (reorder, select), page numbers, crop, split
  const [pageOrder, setPageOrder] = useState<number[]>([]);
  const [selectedPages, setSelectedPages] = useState<Set<number>>(new Set());
  const [dragIndex, setDragIndex] = useState<number | null>(null);
  const [pageNumPosition, setPageNumPosition] = useState('bottom-center');
  const [pageNumStart, setPageNumStart] = useState(1);
  const [cropMargins, setCropMargins] = useState<{top: number; bottom: number; left: number; right: number}>({top: 0, bottom: 0, left: 36, right: 36});
  const [cropScope, setCropScope] = useState<'all' | 'selected'>('all');
  const [splitMode, setSplitMode] = useState<'every_page' | 'every_n' | 'ranges'>('every_page');
  const [splitN, setSplitN] = useState(2);
  const [splitRanges, setSplitRanges] = useState('');

  // Optimize fields: compress, repair, flatten, PDF/A, metadata
  const [compressLevel, setCompressLevel] = useState<'low' | 'medium' | 'high'>('medium');
  const [compressResult, setCompressResult] = useState<{originalSizeBytes: number; compressedSizeBytes: number; savedPercent: number; imagesCompressed: number} | null>(null);
  const [repairResult, setRepairResult] = useState<{issuesFixed: string[]} | null>(null);
  const [pdfaValid, setPdfaValid] = useState<boolean | null>(null);
  const [metaFields, setMetaFields] = useState<{title: string; author: string; subject: string; keywords: string; creator: string; producer: string}>({title: '', author: '', subject: '', keywords: '', creator: '', producer: ''});
  const [metaLoaded, setMetaLoaded] = useState(false);

  // Security fields (Phase 5: redact, forms, permissions)
  const [redactSearchText, setRedactSearchText] = useState('');
  const [redactResult, setRedactResult] = useState<{redactedCount: number} | null>(null);
  const [permissions, setPermissions] = useState<{encrypted: boolean; permissions: Record<string, boolean>} | null>(null);
  const [permFlags, setPermFlags] = useState<Record<string, boolean>>({print: true, copy: false, modify: false, annotate: false, form: false, assemble: false, accessibility: true, print_hq: false});
  const [formFields, setFormFields] = useState<Array<{name: string; type: string; value: string; page: number; choices: string[]}>>([]);
  const [formValues, setFormValues] = useState<Record<string, string>>({});
  const [securityLoaded, setSecurityLoaded] = useState(false);

  // AI fields (Phase 6: chat, key info, structured data, tables, translate, explain, report)
  const [chatHistory, setChatHistory] = useState<Array<{role: string; content: string; timestamp: string; sourcePages?: number[]; mode?: string}>>([]);
  const [chatMessage, setChatMessage] = useState('');
  const [keyInfoResult, setKeyInfoResult] = useState<{fields: Array<{label: string; value: string}>; answer: string} | null>(null);
  const [structuredDataResult, setStructuredDataResult] = useState<{data: unknown; answer: string} | null>(null);
  const [schemaHint, setSchemaHint] = useState('');
  const [tablesAiResult, setTablesAiResult] = useState<{tableCount: number; tables: Array<{page: number; index: number; rows: string[][]}>; description: string} | null>(null);
  const [translateTarget, setTranslateTarget] = useState('French');
  const [translateResult, setTranslateResult] = useState<{mode: string; translatedText: string; answer: string} | null>(null);
  const [explainResult, setExplainResult] = useState<{answer: string} | null>(null);
  const [reportTitle, setReportTitle] = useState('');

  // Sign fields
  const [signerName, setSignerName] = useState('');
  const sigCanvasRef = useRef<HTMLCanvasElement>(null);
  const drawingRef = useRef(false);
  const [hasDrawnSig, setHasDrawnSig] = useState(false);

  // Security fields
  const [encPassword, setEncPassword] = useState('');
  const [ownerPassword, setOwnerPassword] = useState('');
  const [unlockPassword, setUnlockPassword] = useState('');

  // AI fields
  const [aiQuestion, setAiQuestion] = useState('');
  const [aiResult, setAiResult] = useState<{mode: string; summary: string; insights: string[]; answer: string} | null>(null);
  const [aiTitle, setAiTitle] = useState('');
  const [aiPrompt, setAiPrompt] = useState('');

  const uploadInputRef = useRef<HTMLInputElement>(null);
  const mergeInputRef = useRef<HTMLInputElement>(null);
  const imageInputRef = useRef<HTMLInputElement>(null);
  const highlightRef = useRef<HTMLDivElement>(null);
  const pageWrapRefs = useRef<Record<number, HTMLDivElement | null>>({});

  useEffect(() => {
    if (activeHighlight) {
      if (scrollAll && pageWrapRefs.current[activeHighlight.page]) {
        pageWrapRefs.current[activeHighlight.page]?.scrollIntoView({behavior: 'smooth', block: 'center'});
      }
      setTimeout(() => {
        highlightRef.current?.scrollIntoView({behavior: 'smooth', block: 'center', inline: 'center'});
      }, 60);
    }
  }, [activeHighlight, page, scrollAll, renderTick]);

  useEffect(() => {
    if (!doc) return;
    setPageOrder(Array.from({length: doc.pageCount}, (_, i) => i + 1));
    setSelectedPages(new Set());
  }, [doc?.docId, doc?.pageCount]);

  useEffect(() => {
    setCompressResult(null);
    setRepairResult(null);
    setPdfaValid(null);
    setMetaLoaded(false);
    setSecurityLoaded(false);
    setRedactResult(null);
    setChatHistory([]);
    setKeyInfoResult(null);
    setStructuredDataResult(null);
    setTablesAiResult(null);
    setTranslateResult(null);
    setExplainResult(null);
  }, [doc?.docId]);

  useEffect(() => {
    if (toolTab !== 'optimize' || !doc || metaLoaded) return;
    let active = true;
    fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/metadata`, {credentials: 'same-origin'})
      .then(res => res.json())
      .then(data => { if (active) { setMetaFields(data); setMetaLoaded(true); } })
      .catch(() => {/* metadata panel is a convenience; ignore transient failures */});
    return () => { active = false; };
  }, [toolTab, doc?.docId, metaLoaded]);

  useEffect(() => {
    if (toolTab !== 'security' || !doc || securityLoaded) return;
    let active = true;
    setSecurityLoaded(true);
    Promise.all([
      fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/permissions`, {credentials: 'same-origin'}).then(r => r.json()),
      fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/form-fields`, {credentials: 'same-origin'}).then(r => r.json()),
    ]).then(([perms, forms]) => {
      if (!active) return;
      setPermissions(perms);
      setPermFlags(perms.permissions);
      setFormFields(forms.fields || []);
      setFormValues(Object.fromEntries((forms.fields || []).map((f: {name: string; value: string}) => [f.name, f.value])));
    }).catch(() => {/* security panel is a convenience; ignore transient failures */});
    return () => { active = false; };
  }, [toolTab, doc?.docId, securityLoaded]);

  useEffect(() => {
    if (toolTab !== 'ai' || !doc || chatHistory.length) return;
    let active = true;
    fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/chat`, {credentials: 'same-origin'})
      .then(res => res.json())
      .then(data => { if (active && data.history?.length) setChatHistory(data.history); })
      .catch(() => {/* chat history is a convenience; ignore transient failures */});
    return () => { active = false; };
  }, [toolTab, doc?.docId, chatHistory.length]);

  const pageMetaFor = (pno: number) =>
    doc?.pages?.find(p => p.page === pno) || {page: pno, width: 595, height: 842, wordCount: 0};

  const formatBytes = (n: number) => (n >= 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(2)} MB` : `${(n / 1024).toFixed(1)} KB`);

  const currentPageMeta = pageMetaFor(page);

  const uploadPdf = async (file: File) => {
    setBusy('Uploading PDF…');
    setError('');
    setStatus('');
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await fetch('/api/assist/pdf-studio/upload', {method: 'POST', credentials: 'same-origin', body: fd});
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Upload failed.');
      setDoc(data);
      setPage(1);
      setPin({page: 1, x: 72, y: 100});
      setRenderTick(t => t + 1);
      setActiveHighlight(null);
      setSearchHits([]);
      setAiResult(null);
      setStatus(`Loaded ${data.filename} (${data.pageCount} page${data.pageCount === 1 ? '' : 's'}). Detected ${data.terminals?.length || 0} terminal reference(s).`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const loadDocById = async (docId: string) => {
    setBusy('Opening PDF…');
    setError('');
    setStatus('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(docId)}`, {credentials: 'same-origin'});
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not open this PDF.');
      setDoc(data);
      setPage(1);
      setPin({page: 1, x: 72, y: 100});
      setRenderTick(t => t + 1);
      setActiveHighlight(null);
      setSearchHits([]);
      setAiResult(null);
      setStatus(`Reopened ${data.filename} (${data.pageCount} page${data.pageCount === 1 ? '' : 's'}).`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const openedOnMount = useRef(false);
  useEffect(() => {
    if (openedOnMount.current) return;
    openedOnMount.current = true;
    if (initialFile) void uploadPdf(initialFile);
    else if (initialDocId) void loadDocById(initialDocId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const runSearch = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (!doc || !query.trim()) return;
    setBusy('Searching…');
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/search?q=${encodeURIComponent(query.trim())}`, {credentials: 'same-origin'});
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Search failed.');
      setSearchHits(data.matches || []);
      if (data.matches?.length) {
        const first = data.matches[0];
        setPage(first.page);
        setActiveHighlight(first);
      } else {
        setStatus(`No text matches for "${query.trim()}". If this is a scanned PDF, click "Scanned → Searchable PDF".`);
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const makeSearchable = async () => {
    if (!doc) return;
    setBusy('Running OCR to make scanned PDF searchable…');
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/make-searchable`, {method: 'POST', credentials: 'same-origin'});
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'OCR failed.');
      setDoc(data);
      setRenderTick(t => t + 1);
      setStatus(`Searchable PDF ready! Recognized ${data.recognizedWords || 0} words and ${data.terminals?.length || 0} terminal references.`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const downloadBlob = async (url: string, init: RequestInit, fallbackName: string) => {
    const res = await fetch(url, {credentials: 'same-origin', ...init});
    if (!res.ok) {
      let msg = 'Operation failed.';
      try {
        const j = await res.json();
        if (j.detail) msg = j.detail;
      } catch {/* ignore */}
      throw new Error(msg);
    }
    const blob = await res.blob();
    const cd = res.headers.get('content-disposition') || '';
    const m = cd.match(/filename="?([^"]+)"?/i);
    const link = document.createElement('a');
    const objUrl = URL.createObjectURL(blob);
    link.href = objUrl;
    link.download = m?.[1] || fallbackName;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(objUrl);
  };

  const convertToWord = async () => {
    if (!doc) return;
    setBusy('Converting PDF to Word (.docx)…');
    setError('');
    try {
      await downloadBlob(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/to-word`, {method: 'POST'}, `${doc.filename.replace(/\.pdf$/i, '')}.docx`);
      const refreshed = await (await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}`, {credentials: 'same-origin'})).json();
      setDoc(refreshed);
      setStatus('Word (.docx) file downloaded.');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const convertToExcel = async () => {
    if (!doc) return;
    setBusy('Converting PDF to Excel (.xlsx)…');
    setError('');
    try {
      await downloadBlob(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/to-excel`, {method: 'POST'}, `${doc.filename.replace(/\.pdf$/i, '')}.xlsx`);
      const refreshed = await (await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}`, {credentials: 'same-origin'})).json();
      setDoc(refreshed);
      setStatus('Excel (.xlsx) file downloaded.');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const convertToPptx = async () => {
    if (!doc) return;
    setBusy('Converting PDF to PowerPoint (.pptx)…');
    setError('');
    try {
      await downloadBlob(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/to-pptx`, {method: 'POST'}, `${doc.filename.replace(/\.pdf$/i, '')}.pptx`);
      const refreshed = await (await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}`, {credentials: 'same-origin'})).json();
      setDoc(refreshed);
      setStatus('PowerPoint (.pptx) file downloaded.');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const extractSinglePage = async () => {
    if (!doc) return;
    setBusy(`Extracting page ${page}…`);
    setError('');
    try {
      await downloadBlob(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/extract/${page}`, {method: 'GET'}, `${doc.filename.replace(/\.pdf$/i, '')}_page_${page}.pdf`);
      setStatus(`Extracted single page ${page} as PDF.`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const applyEdit = async (payload: Record<string, unknown>, successMsg: string) => {
    if (!doc) return;
    setBusy('Applying PDF edit…');
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/edit`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Edit failed.');
      setDoc(data);
      if (page > data.pageCount) setPage(data.pageCount);
      setRenderTick(t => t + 1);
      setStatus(successMsg);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const mergePdfFile = async (file: File) => {
    if (!doc) return;
    setBusy('Merging PDF…');
    setError('');
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/merge`, {method: 'POST', credentials: 'same-origin', body: fd});
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Merge failed.');
      setDoc(data);
      setRenderTick(t => t + 1);
      setStatus(`Merged ${file.name}. Total pages: ${data.pageCount}.`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const applyOrganize = async (endpoint: string, payload: Record<string, unknown>, successMsg: string) => {
    if (!doc) return;
    setBusy('Processing pages…');
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/${endpoint}`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Operation failed.');
      setDoc(data);
      setPage(p => Math.min(p, data.pageCount));
      setRenderTick(t => t + 1);
      setStatus(successMsg);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const downloadOrganizeFile = async (endpoint: string, payload: Record<string, unknown>, fallbackName: string, successMsg: string) => {
    if (!doc) return;
    setBusy('Preparing download…');
    setError('');
    try {
      await downloadBlob(
        `/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/${endpoint}`,
        {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)},
        fallbackName,
      );
      setStatus(successMsg);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const selectedRanges = () => Array.from(selectedPages).sort((a, b) => a - b).join(',');

  const removeSelectedPages = () => {
    const ranges = selectedRanges();
    if (!ranges) { setError('Select at least one page to remove.'); return; }
    void applyOrganize('remove-pages', {ranges}, `Removed ${selectedPages.size} page(s).`);
  };

  const extractSelectedPages = () => {
    const ranges = selectedRanges();
    if (!ranges || !doc) { setError('Select at least one page to extract.'); return; }
    void downloadOrganizeFile('extract-pages', {ranges}, `${doc.filename.replace(/\.pdf$/i, '')}_extracted.pdf`, 'Extracted pages downloaded.');
  };

  const rotateSelectedPages = (angle: number) => {
    const pages = selectedPages.size ? Array.from(selectedPages) : null;
    void applyOrganize('rotate-pages', {pages, angle}, pages ? `Rotated ${pages.length} page(s) by ${angle}°.` : `Rotated all pages by ${angle}°.`);
  };

  const applyReorder = () => {
    void applyOrganize('reorder-pages', {order: pageOrder}, 'Pages reordered.');
  };

  const applyPageNumbers = () => {
    void applyOrganize('page-numbers', {position: pageNumPosition, startAt: pageNumStart}, 'Page numbers added.');
  };

  const applyCrop = () => {
    const pages = cropScope === 'selected' && selectedPages.size ? Array.from(selectedPages) : null;
    void applyOrganize('crop', {margins: cropMargins, pages}, 'Pages cropped.');
  };

  const runSplit = () => {
    if (!doc) return;
    void downloadOrganizeFile(
      'split',
      {mode: splitMode, pagesPerFile: splitN, ranges: splitRanges},
      `${doc.filename.replace(/\.pdf$/i, '')}_split.zip`,
      'Split files downloaded as a ZIP.',
    );
  };

  const runCompress = async () => {
    if (!doc) return;
    setBusy(`Compressing PDF (${compressLevel})…`);
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/compress`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({level: compressLevel}),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Compression failed.');
      setDoc(data);
      setCompressResult({
        originalSizeBytes: data.originalSizeBytes,
        compressedSizeBytes: data.compressedSizeBytes,
        savedPercent: data.savedPercent,
        imagesCompressed: data.imagesCompressed,
      });
      setRenderTick(t => t + 1);
      setStatus(`Compressed: saved ${data.savedPercent}% (${data.imagesCompressed} image(s) recompressed).`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const runRepair = async () => {
    if (!doc) return;
    setBusy('Repairing PDF…');
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/repair`, {method: 'POST', credentials: 'same-origin'});
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Repair failed.');
      setDoc(data);
      setRepairResult({issuesFixed: data.issuesFixed || []});
      setRenderTick(t => t + 1);
      setStatus(data.issuesFixed?.length ? `Repaired ${data.issuesFixed.length} issue(s).` : 'Validated — no issues found.');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const runFlatten = async () => {
    if (!doc) return;
    setBusy('Flattening annotations and form fields…');
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/flatten`, {method: 'POST', credentials: 'same-origin'});
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Flatten failed.');
      setDoc(data);
      setRenderTick(t => t + 1);
      setStatus(data.flattenedPages ? `Flattened ${data.flattenedPages} page(s).` : 'No annotations or form fields to flatten.');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const runPdfA = async () => {
    if (!doc) return;
    setBusy('Converting to PDF/A…');
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/pdfa`, {method: 'POST', credentials: 'same-origin'});
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'PDF/A conversion failed.');
      setDoc(data);
      setPdfaValid(!!data.pdfaValid);
      setRenderTick(t => t + 1);
      setStatus(data.pdfaValid ? 'Converted to PDF/A and validated.' : 'PDF/A conversion completed; conformance unverified.');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const saveMetadata = async () => {
    if (!doc) return;
    setBusy('Saving metadata…');
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/metadata`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({fields: metaFields}),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Saving metadata failed.');
      setDoc(data);
      setStatus('Metadata updated.');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const removeAllMetadata = async () => {
    if (!doc) return;
    setBusy('Removing metadata…');
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/metadata`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({removeAll: true}),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Removing metadata failed.');
      setDoc(data);
      setMetaFields({title: '', author: '', subject: '', keywords: '', creator: '', producer: ''});
      setStatus('All metadata removed.');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  // --- Phase 5: Security (redact, forms, permissions) ---

  const runRedact = async () => {
    if (!doc || !redactSearchText.trim()) return;
    setBusy('Redacting…');
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/redact`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({searchText: redactSearchText}),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Redaction failed.');
      setDoc(data);
      setRenderTick(t => t + 1);
      setRedactResult({redactedCount: data.redactedCount});
      setStatus(`Permanently redacted ${data.redactedCount} area(s).`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const saveFormFields = async () => {
    if (!doc) return;
    setBusy('Saving form fields…');
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/fill-form`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({values: formValues}),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Filling form failed.');
      setDoc(data);
      setRenderTick(t => t + 1);
      setStatus(`Filled ${data.filledFields.length} form field(s).`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const encryptWithPermissions = async () => {
    if (!doc || !encPassword) return;
    setBusy('Encrypting PDF with custom permissions…');
    setError('');
    try {
      await downloadBlob(
        `/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/encrypt`,
        {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({password: encPassword, ownerPassword, permissions: permFlags}),
        },
        `${doc.filename.replace(/\.pdf$/i, '')}_encrypted.pdf`,
      );
      setStatus('AES-256 encrypted PDF (with custom permissions) downloaded.');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  // --- Phase 6: Chopper AI PDF Intelligence (chat, key info, structured data, translate, explain, report) ---

  const sendChatMessage = async () => {
    if (!doc || !chatMessage.trim()) return;
    const message = chatMessage.trim();
    setBusy('Chopper is reading the document…');
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/chat`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({message}),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Chat failed.');
      setChatHistory(data.history);
      setChatMessage('');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const runKeyInfo = async () => {
    if (!doc) return;
    setBusy('Extracting key information…');
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/extract-key-info`, {method: 'POST', credentials: 'same-origin'});
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Extraction failed.');
      setKeyInfoResult(data);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const runStructuredData = async () => {
    if (!doc) return;
    setBusy('Extracting structured data…');
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/structured-data`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({schemaHint}),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Extraction failed.');
      setStructuredDataResult(data);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const runTablesAi = async () => {
    if (!doc) return;
    setBusy('Extracting tables…');
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/extract-tables-ai`, {method: 'POST', credentials: 'same-origin'});
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Extraction failed.');
      setTablesAiResult(data);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const runTranslate = async () => {
    if (!doc || !translateTarget.trim()) return;
    setBusy(`Translating to ${translateTarget}…`);
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/translate`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({targetLanguage: translateTarget}),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Translation failed.');
      setTranslateResult(data);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const runExplain = async () => {
    if (!doc) return;
    setBusy('Explaining document…');
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/explain`, {method: 'POST', credentials: 'same-origin'});
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Explanation failed.');
      setExplainResult(data);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const runGenerateReport = async () => {
    if (!doc) return;
    setBusy('Generating report PDF…');
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/generate-report`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({title: reportTitle}),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Report generation failed.');
      setStatus(`Generated report "${data.filename}". Open it from Recent processing history on the PDF Studio dashboard, or go back and reopen it.`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const applySignature = async () => {
    if (!doc) return;
    setBusy('Applying e-signature…');
    setError('');
    try {
      const sigDataUrl = hasDrawnSig && sigCanvasRef.current ? sigCanvasRef.current.toDataURL('image/png') : '';
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/sign`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          signer: signerName,
          page,
          x: pin.page === page ? pin.x : 72,
          y: pin.page === page ? pin.y : Math.max(80, currentPageMeta.height - 110),
          signatureDataUrl: sigDataUrl,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Signature failed.');
      setDoc(data);
      setRenderTick(t => t + 1);
      setStatus('Digital e-signature applied and recorded in audit trail.');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const encryptAndDownload = async () => {
    if (!doc || !encPassword) return;
    setBusy('Encrypting PDF (AES-256)…');
    setError('');
    try {
      await downloadBlob(
        `/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/encrypt`,
        {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({password: encPassword, ownerPassword}),
        },
        `${doc.filename.replace(/\.pdf$/i, '')}_encrypted.pdf`,
      );
      const refreshed = await (await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}`, {credentials: 'same-origin'})).json();
      setDoc(refreshed);
      setStatus('AES-256 encrypted PDF downloaded.');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const unlockDocument = async () => {
    if (!doc || !unlockPassword) return;
    setBusy('Unlocking PDF…');
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/decrypt`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({password: unlockPassword}),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not unlock PDF.');
      setDoc(data);
      setRenderTick(t => t + 1);
      setStatus('PDF unlocked successfully.');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const runAiInsights = async () => {
    if (!doc) return;
    setBusy('Analyzing PDF with AI…');
    setError('');
    try {
      const res = await fetch(`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/ai-insights`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({question: aiQuestion}),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'AI analysis failed.');
      setAiResult(data);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const createAiPdf = async () => {
    if (!aiPrompt.trim() && !aiTitle.trim()) return;
    setBusy('Generating PDF with AI…');
    setError('');
    try {
      const res = await fetch('/api/assist/pdf-studio/ai-create', {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({title: aiTitle || 'AI Generated Document', prompt: aiPrompt}),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'AI PDF creation failed.');
      setDoc(data);
      setPage(1);
      setPin({page: 1, x: 72, y: 100});
      setRenderTick(t => t + 1);
      setStatus(`Created "${data.filename}" with AI.`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const runImageTool = async (file: File, action: 'remove_bg' | 'resize') => {
    setBusy(`Processing image (${action})…`);
    setError('');
    try {
      const fd = new FormData();
      fd.append('file', file);
      fd.append('action', action);
      fd.append('width', '640');
      fd.append('height', '480');
      const res = await fetch('/api/assist/pdf-studio/image-tool', {method: 'POST', credentials: 'same-origin', body: fd});
      if (!res.ok) throw new Error('Image processing failed.');
      const blob = await res.blob();
      const reader = new FileReader();
      reader.onload = () => {
        setProcessedImgUrl(String(reader.result || ''));
        setStatus('Image ready! Drag the image box directly on the PDF page to position it, then click "Insert into Page".');
      };
      reader.readAsDataURL(blob);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const updateCoordsFromPointer = (stage: HTMLDivElement, pno: number, clientX: number, clientY: number) => {
    const rect = stage.getBoundingClientRect();
    const meta = pageMetaFor(pno);
    const xPct = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
    const yPct = Math.max(0, Math.min(1, (clientY - rect.top) / rect.height));
    setPage(pno);
    setPin({
      page: pno,
      x: Math.round(xPct * meta.width),
      y: Math.round(yPct * meta.height),
    });
  };

  const jumpToPage = (targetPage: number) => {
    setPage(targetPage);
    setPin(prev => ({...prev, page: targetPage}));
    if (scrollAll && pageWrapRefs.current[targetPage]) {
      pageWrapRefs.current[targetPage]?.scrollIntoView({behavior: 'smooth', block: 'start'});
    }
  };

  const jumpToHit = (hit: {page: number; x: number; y: number; w: number; h: number; pageWidth: number; pageHeight: number}) => {
    setPage(hit.page);
    setActiveHighlight(hit);
  };

  const jumpToNextTerminal = (t: TerminalHit) => {
    const same = (doc?.terminals || []).filter(item => item.terminal.toUpperCase() === t.terminal.toUpperCase());
    if (same.length <= 1) {
      jumpToHit(t);
      return;
    }
    const idx = same.findIndex(item => item.page === t.page && Math.abs(item.x - t.x) < 2 && Math.abs(item.y - t.y) < 2);
    const next = same[(idx + 1) % same.length];
    jumpToHit(next);
    setStatus(`Navigated ${t.terminal}: Page ${t.page} → Page ${next.page}`);
  };

  const cycleSearchHit = (delta: number) => {
    if (!searchHits.length) return;
    const idx = searchHits.findIndex(h => activeHighlight && h.page === activeHighlight.page && Math.abs(h.x - activeHighlight.x) < 2 && Math.abs(h.y - activeHighlight.y) < 2);
    const nextIdx = idx < 0 ? 0 : (idx + delta + searchHits.length) % searchHits.length;
    jumpToHit(searchHits[nextIdx]);
  };

  const filteredTerminals = (doc?.terminals || []).filter(t =>
    !termFilter.trim() || t.terminal.toLowerCase().includes(termFilter.trim().toLowerCase()),
  );

  const orderChanged = !!doc && pageOrder.length === doc.pageCount && pageOrder.some((p, i) => p !== i + 1);

  // Canvas signature drawing handlers
  const startDraw = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const canvas = sigCanvasRef.current;
    if (!canvas) return;
    drawingRef.current = true;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const rect = canvas.getBoundingClientRect();
    ctx.strokeStyle = '#0f172a';
    ctx.lineWidth = 2.2;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(((e.clientX - rect.left) / rect.width) * canvas.width, ((e.clientY - rect.top) / rect.height) * canvas.height);
  };
  const moveDraw = (e: React.PointerEvent<HTMLCanvasElement>) => {
    if (!drawingRef.current || !sigCanvasRef.current) return;
    const canvas = sigCanvasRef.current;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const rect = canvas.getBoundingClientRect();
    ctx.lineTo(((e.clientX - rect.left) / rect.width) * canvas.width, ((e.clientY - rect.top) / rect.height) * canvas.height);
    ctx.stroke();
    setHasDrawnSig(true);
  };
  const endDraw = () => {
    drawingRef.current = false;
  };
  const clearSig = () => {
    const canvas = sigCanvasRef.current;
    if (!canvas) return;
    canvas.getContext('2d')?.clearRect(0, 0, canvas.width, canvas.height);
    setHasDrawnSig(false);
  };

  const renderPageStage = (pno: number) => {
    if (!doc) return null;
    const meta = pageMetaFor(pno);
    return (
      <div
        key={`${pno}-${renderTick}`}
        ref={el => { pageWrapRefs.current[pno] = el; }}
        className="pdfScrollPageWrap"
      >
        {scrollAll && <span className="pdfScrollPageLabel">Page {pno} of {doc.pageCount}</span>}
        <div
          className="pdfPageStage"
          onClick={e => updateCoordsFromPointer(e.currentTarget, pno, e.clientX, e.clientY)}
          onPointerMove={e => {
            if (!dragItem || dragStageRef.current !== e.currentTarget) return;
            updateCoordsFromPointer(e.currentTarget, pno, e.clientX, e.clientY);
          }}
          onPointerUp={() => {
            setDragItem(null);
            dragStageRef.current = null;
          }}
        >
          <img
            src={`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/page/${pno}.png?v=${renderTick}`}
            alt={`Page ${pno}`}
            loading={scrollAll ? 'lazy' : 'eager'}
          />
          {/* Clickable terminal hotspots directly on the PDF page: click X7 -> jumps to next X7 */}
          {(doc.terminals || []).filter(t => t.page === pno).map((t, i) => (
            <button
              key={`term-${i}`}
              type="button"
              className="pdfLinkHotspot"
              title={`Click ${t.terminal} to jump to next ${t.terminal}`}
              style={{
                left: `${(t.x / meta.width) * 100}%`,
                top: `${(t.y / meta.height) * 100}%`,
                width: `${(t.w / meta.width) * 100}%`,
                height: `${(t.h / meta.height) * 100}%`,
              }}
              onClick={e => {
                e.stopPropagation();
                jumpToNextTerminal(t);
              }}
            />
          ))}
          {/* Clickable cross-reference links */}
          {(doc.links || []).filter(l => l.fromPage === pno).map((lnk, i) => (
            <button
              key={i}
              type="button"
              className="pdfLinkHotspot"
              title={`Jump to page ${lnk.toPage}`}
              style={{
                left: `${(lnk.x / meta.width) * 100}%`,
                top: `${(lnk.y / meta.height) * 100}%`,
                width: `${(lnk.w / meta.width) * 100}%`,
                height: `${(lnk.h / meta.height) * 100}%`,
              }}
              onClick={e => {
                e.stopPropagation();
                jumpToPage(lnk.toPage);
              }}
            />
          ))}
          {/* Comment pins */}
          {(doc.comments || []).filter(c => c.page === pno).map((c, i) => (
            <button
              key={`c-${i}`}
              type="button"
              className="pdfCommentPin"
              title={`${c.author}: ${c.text}`}
              style={{
                left: `${(c.x / meta.width) * 100}%`,
                top: `${(c.y / meta.height) * 100}%`,
              }}
              onClick={e => {
                e.stopPropagation();
                setStatus(`Comment on Page ${c.page} (${c.author}): ${c.text}`);
              }}
            >
              {i + 1}
            </button>
          ))}
          {/* Blinking highlight box on selected EPLAN terminal / search match */}
          {activeHighlight && activeHighlight.page === pno && (
            <div
              ref={highlightRef}
              className="pdfBlinkHighlight"
              style={{
                left: `${Math.max(0, (activeHighlight.x / activeHighlight.pageWidth) * 100 - 0.5)}%`,
                top: `${Math.max(0, (activeHighlight.y / activeHighlight.pageHeight) * 100 - 0.5)}%`,
                width: `${Math.min(100, (activeHighlight.w / activeHighlight.pageWidth) * 100 + 1.0)}%`,
                height: `${Math.min(100, (activeHighlight.h / activeHighlight.pageHeight) * 100 + 1.0)}%`,
              }}
            />
          )}
          {/* Draggable live preview for Text */}
          {toolTab === 'edit' && addTextVal.trim() && pin.page === pno && (
            <div
              className="pdfDraggableBox"
              title="Drag to move text position"
              style={{
                left: `${(pin.x / meta.width) * 100}%`,
                top: `${(pin.y / meta.height) * 100}%`,
              }}
              onPointerDown={e => {
                e.stopPropagation();
                dragStageRef.current = e.currentTarget.parentElement as HTMLDivElement;
                setDragItem('text');
              }}
            >
              <span className="pdfDraggableText" style={{fontSize: Math.max(10, addTextSize), color: addTextColor}}>
                <Move size={11} style={{marginRight: 4, verticalAlign: 'middle'}}/>{addTextVal}
              </span>
            </div>
          )}
          {/* Draggable live preview for Image */}
          {toolTab === 'edit' && processedImgUrl && pin.page === pno && (
            <div
              className="pdfDraggableBox"
              title="Drag to move image position"
              style={{
                left: `${(pin.x / meta.width) * 100}%`,
                top: `${(pin.y / meta.height) * 100}%`,
                width: `${(imgSize.w / meta.width) * 100}%`,
                height: `${(imgSize.h / meta.height) * 100}%`,
              }}
              onPointerDown={e => {
                e.stopPropagation();
                dragStageRef.current = e.currentTarget.parentElement as HTMLDivElement;
                setDragItem('image');
              }}
            >
              <img src={processedImgUrl} alt="Draggable preview"/>
            </div>
          )}
          {pin.page === pno && (
            <div
              className="pdfPlacementPin"
              style={{
                left: `${(pin.x / meta.width) * 100}%`,
                top: `${(pin.y / meta.height) * 100}%`,
              }}
            />
          )}
        </div>
      </div>
    );
  };

  return (
    <div className="pdfStudioRoot">
      <input
        ref={uploadInputRef}
        type="file"
        accept=".pdf,application/pdf"
        hidden
        onChange={e => {
          const f = e.target.files?.[0];
          if (f) void uploadPdf(f);
          e.target.value = '';
        }}
      />
      <input
        ref={mergeInputRef}
        type="file"
        accept=".pdf,application/pdf"
        hidden
        onChange={e => {
          const f = e.target.files?.[0];
          if (f) void mergePdfFile(f);
          e.target.value = '';
        }}
      />
      <input
        ref={imageInputRef}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        hidden
        onChange={e => {
          const f = e.target.files?.[0];
          if (f) void runImageTool(f, 'remove_bg');
          e.target.value = '';
        }}
      />

      <div className="pdfStudioBar">
        {onBack && (
          <button type="button" className="btn" onClick={onBack}>
            <ChevronLeft size={15}/> PDF Studio
          </button>
        )}
        <button type="button" className="btn primary" disabled={!!busy} onClick={() => uploadInputRef.current?.click()}>
          <Upload size={15}/> Upload PDF
        </button>
        {doc && (
          <>
            <button type="button" className="btn" disabled={!!busy || doc.encrypted} onClick={() => void convertToWord()}>
              <FileText size={15}/> PDF → Word (.docx)
            </button>
            <button type="button" className="btn" disabled={!!busy || doc.encrypted} onClick={() => void convertToExcel()}>
              <FileText size={15}/> PDF → Excel (.xlsx)
            </button>
            <button type="button" className="btn" disabled={!!busy || doc.encrypted} onClick={() => void convertToPptx()}>
              <FileText size={15}/> PDF → PowerPoint (.pptx)
            </button>
            <button type="button" className="btn" disabled={!!busy || doc.encrypted} onClick={() => void makeSearchable()}>
              <ScanSearch size={15}/> Scanned → Searchable PDF
            </button>
            <button type="button" className="btn" disabled={!!busy || doc.encrypted} onClick={() => void extractSinglePage()}>
              <FileText size={15}/> Extract Page {page}
            </button>
            <a className="btn" href={`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/download`}>
              <Download size={15}/> Download PDF
            </a>
            <a className="btn" href={`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/export-linked`}>
              <Download size={15}/> Export Linked PDF
            </a>
          </>
        )}
        <button type="button" className="btn" onClick={() => setToolTab('ai')}>
          <Sparkles size={15}/> Generative AI PDF
        </button>
        {busy && <span style={{fontSize: '0.85rem', fontWeight: 600, color: '#0d9488'}}>{busy}</span>}
      </div>

      {status && <div className="pdfStudioStatus" role="status">{status}</div>}
      {error && <div className="pdfStudioError" role="alert">{error}</div>}

      {!doc ? (
        <section className="card" style={{padding: 24, display: 'grid', gap: 14}}>
          <h2 style={{margin: 0}}>uSOPp PDF Studio</h2>
          <p style={{margin: 0, color: '#475569'}}>
            Upload any PDF (including EPLAN schematics or scanned PDFs) to search, click terminal numbers to jump &amp; blink-highlight, convert to Word, add comments, drag &amp; place images/text, apply e-signatures, encrypt with AES-256, or generate new PDFs with AI.
          </p>
          <div style={{display: 'flex', gap: 10, flexWrap: 'wrap'}}>
            <button type="button" className="btn primary" onClick={() => uploadInputRef.current?.click()}>
              <Upload size={15}/> Choose PDF file
            </button>
          </div>
          <hr style={{border: 0, borderTop: '1px solid #e2e8f0', width: '100%'}}/>
          <div className="pdfToolSection" style={{maxWidth: 620}}>
            <strong>Or Create a New PDF with Generative AI</strong>
            <label>Document Title<input value={aiTitle} onChange={e => setAiTitle(e.target.value)} placeholder="e.g. Ringframe Commissioning Checklist"/></label>
            <label>Prompt / Instructions<textarea rows={3} value={aiPrompt} onChange={e => setAiPrompt(e.target.value)} placeholder="Describe the SOP, checklist, or technical PDF to generate..."/></label>
            <button type="button" className="btn primary" disabled={!!busy} onClick={() => void createAiPdf()}>
              <FilePlus2 size={15}/> Generate &amp; Open PDF
            </button>
          </div>
        </section>
      ) : (
        <div className="pdfStudioWorkspace">
          {/* Left: PDF Viewer */}
          <div className="pdfViewerPanel">
            <div className="pdfViewerNav">
              <div style={{display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap'}}>
                <button type="button" className="btn" disabled={page <= 1} onClick={() => jumpToPage(Math.max(1, page - 1))}><ChevronLeft size={15}/></button>
                <select
                  aria-label="Select page"
                  value={page}
                  onChange={e => jumpToPage(Number(e.target.value))}
                  style={{padding: '5px 8px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: '0.85rem', fontWeight: 600}}
                >
                  {Array.from({length: doc.pageCount}, (_, i) => i + 1).map(n => (
                    <option key={n} value={n}>Page {n} / {doc.pageCount}</option>
                  ))}
                </select>
                <button type="button" className="btn" disabled={page >= doc.pageCount} onClick={() => jumpToPage(Math.min(doc.pageCount, page + 1))}><ChevronRight size={15}/></button>
                <button
                  type="button"
                  className={'btn' + (scrollAll ? ' primary' : '')}
                  onClick={() => setScrollAll(v => !v)}
                  title="Toggle between single page and scrolling all pages"
                >
                  <Layers size={14}/> {scrollAll ? 'Single Page' : 'Scroll All Pages'}
                </button>
              </div>
              <small style={{color: '#475569'}}>
                {doc.filename} {doc.isScanned ? '· Scanned' : ''} · Pin P{pin.page} ({pin.x}, {pin.y})
              </small>
            </div>

            {doc.encrypted ? (
              <div style={{padding: 20, textAlign: 'center'}}>
                <Lock size={28}/>
                <p>This PDF is password-protected. Unlock it in the <strong>Security</strong> tab.</p>
              </div>
            ) : (
              <div className="pdfCanvasScroll">
                {scrollAll
                  ? Array.from({length: doc.pageCount}, (_, i) => i + 1).map(n => renderPageStage(n))
                  : renderPageStage(page)}
              </div>
            )}
          </div>

          {/* Right: Studio Tools */}
          <div className="pdfToolsPanel">
            <div className="pdfToolTabs">
              <button type="button" className={'pdfToolTab' + (toolTab === 'search' ? ' active' : '')} onClick={() => setToolTab('search')}><Search size={13}/> Search &amp; Terminals</button>
              <button type="button" className={'pdfToolTab' + (toolTab === 'edit' ? ' active' : '')} onClick={() => setToolTab('edit')}><Wand2 size={13}/> Edit &amp; Comment</button>
              <button type="button" className={'pdfToolTab' + (toolTab === 'organize' ? ' active' : '')} onClick={() => setToolTab('organize')}><Layers size={13}/> Organize Pages</button>
              <button type="button" className={'pdfToolTab' + (toolTab === 'optimize' ? ' active' : '')} onClick={() => setToolTab('optimize')}><Minimize2 size={13}/> Optimize</button>
              <button type="button" className={'pdfToolTab' + (toolTab === 'sign' ? ' active' : '')} onClick={() => setToolTab('sign')}><PenTool size={13}/> Sign &amp; Track</button>
              <button type="button" className={'pdfToolTab' + (toolTab === 'security' ? ' active' : '')} onClick={() => setToolTab('security')}><Lock size={13}/> Security</button>
              <button type="button" className={'pdfToolTab' + (toolTab === 'ai' ? ' active' : '')} onClick={() => setToolTab('ai')}><Sparkles size={13}/> AI Tools</button>
            </div>

            {toolTab === 'search' && (
              <div className="pdfToolSection">
                <form onSubmit={e => void runSearch(e)} style={{display: 'flex', gap: 6}}>
                  <input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search text or terminal (e.g. -X1:12)"/>
                  <button type="submit" className="btn primary" disabled={!!busy}>Find</button>
                </form>
                {searchHits.length > 0 && (
                  <>
                    <div style={{display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6}}>
                      <strong style={{fontSize: '0.82rem'}}>Search Matches ({searchHits.length})</strong>
                      <div style={{display: 'flex', gap: 4}}>
                        <button type="button" className="btn" onClick={() => cycleSearchHit(-1)}>Prev</button>
                        <button type="button" className="btn" onClick={() => cycleSearchHit(1)}>Next</button>
                      </div>
                    </div>
                    <div className="pdfListScroll">
                      {searchHits.map((hit, i) => (
                        <button key={i} type="button" className="pdfJumpItem" onClick={() => jumpToHit(hit)}>
                          <span>{hit.text}</span>
                          <span>Page {hit.page}</span>
                        </button>
                      ))}
                    </div>
                  </>
                )}
                <hr style={{border: 0, borderTop: '1px solid #e2e8f0', width: '100%'}}/>
                <strong style={{fontSize: '0.85rem'}}>EPLAN Terminal Navigator ({filteredTerminals.length})</strong>
                <input value={termFilter} onChange={e => setTermFilter(e.target.value)} placeholder="Filter terminal number (e.g. X1:12)…"/>
                <div className="pdfListScroll">
                  {filteredTerminals.length === 0 ? (
                    <small style={{color: '#64748b'}}>No terminal numbers detected yet. For scanned schematics, click "Scanned → Searchable PDF".</small>
                  ) : filteredTerminals.map((t, i) => (
                    <button key={i} type="button" className="pdfJumpItem" onClick={() => jumpToHit(t)}>
                      <strong>{t.terminal}</strong>
                      <span>Page {t.page} · Highlight</span>
                    </button>
                  ))}
                </div>
              </div>
            )}

            {toolTab === 'edit' && (
              <div className="pdfToolSection">
                <label>Add Text at Page {pin.page} ({pin.x}, {pin.y}) — drag preview on page to move
                  <input value={addTextVal} onChange={e => setAddTextVal(e.target.value)} placeholder="Enter annotation or label…"/>
                </label>
                <div style={{display: 'flex', gap: 8}}>
                  <label style={{flex: 1}}>Size<input type="number" min={6} max={48} value={addTextSize} onChange={e => setAddTextSize(Number(e.target.value))}/></label>
                  <label style={{flex: 1}}>Color<input type="color" value={addTextColor} onChange={e => setAddTextColor(e.target.value)}/></label>
                </div>
                <button
                  type="button"
                  className="btn primary"
                  disabled={!addTextVal.trim() || !!busy}
                  onClick={() => void applyEdit({op: 'add_text', page: pin.page, x: pin.x, y: pin.y, text: addTextVal, fontSize: addTextSize, color: addTextColor}, 'Text added to page.').then(() => setAddTextVal(''))}
                >
                  Insert Text
                </button>

                <hr style={{border: 0, borderTop: '1px solid #e2e8f0', width: '100%'}}/>
                <label>Add Comment / Sticky Note at Page {pin.page} ({pin.x}, {pin.y})
                  <textarea rows={2} value={commentVal} onChange={e => setCommentVal(e.target.value)} placeholder="Write review comment…"/>
                </label>
                <button
                  type="button"
                  className="btn"
                  disabled={!commentVal.trim() || !!busy}
                  onClick={() => void applyEdit({op: 'add_comment', page: pin.page, x: pin.x, y: pin.y, text: commentVal}, 'Comment added to PDF.').then(() => setCommentVal(''))}
                >
                  <MessageSquarePlus size={14}/> Add Comment
                </button>
                {(doc.comments || []).length > 0 && (
                  <div className="pdfListScroll" style={{maxHeight: 120}}>
                    {(doc.comments || []).map((c, idx) => (
                      <button key={idx} type="button" className="pdfJumpItem" onClick={() => jumpToPage(c.page)}>
                        <span>#{idx + 1} {c.text.slice(0, 42)}</span>
                        <span>P{c.page}</span>
                      </button>
                    ))}
                  </div>
                )}

                <hr style={{border: 0, borderTop: '1px solid #e2e8f0', width: '100%'}}/>
                <strong style={{fontSize: '0.84rem'}}>AI Image Tool (Drag on page to position &amp; resize)</strong>
                <button type="button" className="btn" disabled={!!busy} onClick={() => imageInputRef.current?.click()}>
                  <ImageIcon size={14}/> Upload Image &amp; Remove Background
                </button>
                {processedImgUrl && (
                  <div style={{display: 'grid', gap: 6}}>
                    <div style={{display: 'flex', gap: 8}}>
                      <label style={{flex: 1}}>Width (pt)<input type="number" min={24} max={500} value={imgSize.w} onChange={e => setImgSize(s => ({...s, w: Number(e.target.value)}))}/></label>
                      <label style={{flex: 1}}>Height (pt)<input type="number" min={24} max={500} value={imgSize.h} onChange={e => setImgSize(s => ({...s, h: Number(e.target.value)}))}/></label>
                    </div>
                    <button
                      type="button"
                      className="btn primary"
                      disabled={!!busy}
                      onClick={() => void applyEdit({op: 'insert_image', page: pin.page, x: pin.x, y: pin.y, width: imgSize.w, height: imgSize.h, imageDataUrl: processedImgUrl}, 'Image inserted into PDF.').then(() => setProcessedImgUrl(''))}
                    >
                      Save Image onto Page {pin.page}
                    </button>
                  </div>
                )}

                <hr style={{border: 0, borderTop: '1px solid #e2e8f0', width: '100%'}}/>
                <div style={{display: 'flex', gap: 8, flexWrap: 'wrap'}}>
                  <button type="button" className="btn" disabled={!!busy} onClick={() => void applyEdit({op: 'rotate_page', page, angle: 90}, `Rotated page ${page} by 90°.`)}>
                    <RotateCw size={14}/> Rotate 90°
                  </button>
                  <button type="button" className="btn" disabled={!!busy || doc.pageCount <= 1} onClick={() => void applyEdit({op: 'delete_page', page}, `Deleted page ${page}.`)}>
                    <Trash2 size={14}/> Delete Page
                  </button>
                  <button type="button" className="btn" disabled={!!busy} onClick={() => mergeInputRef.current?.click()}>
                    <FilePlus2 size={14}/> Merge PDF
                  </button>
                </div>

                <label>Watermark All Pages
                  <div style={{display: 'flex', gap: 6}}>
                    <input value={watermarkVal} onChange={e => setWatermarkVal(e.target.value)}/>
                    <button type="button" className="btn" disabled={!watermarkVal.trim() || !!busy} onClick={() => void applyEdit({op: 'watermark', text: watermarkVal}, 'Watermark applied.')}>Apply</button>
                  </div>
                </label>
              </div>
            )}

            {toolTab === 'organize' && (
              <div className="pdfToolSection">
                <div style={{display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6}}>
                  <strong style={{fontSize: '0.85rem'}}>Pages ({doc.pageCount}) · {selectedPages.size} selected</strong>
                  <div style={{display: 'flex', gap: 6}}>
                    <button type="button" className="btn" onClick={() => setSelectedPages(new Set(pageOrder))}>Select all</button>
                    <button type="button" className="btn" onClick={() => setSelectedPages(new Set())}>Clear</button>
                  </div>
                </div>
                <small style={{color: '#64748b'}}>Drag a page to reorder. Check pages to remove, extract, or rotate just those.</small>
                <div className="pdfThumbGrid">
                  {pageOrder.map(pno => (
                    <div
                      key={pno}
                      draggable
                      onDragStart={() => setDragIndex(pageOrder.indexOf(pno))}
                      onDragOver={e => e.preventDefault()}
                      onDrop={() => {
                        if (dragIndex === null) return;
                        const from = dragIndex;
                        const to = pageOrder.indexOf(pno);
                        setDragIndex(null);
                        if (from === to) return;
                        setPageOrder(prev => {
                          const next = [...prev];
                          const [moved] = next.splice(from, 1);
                          next.splice(to, 0, moved);
                          return next;
                        });
                      }}
                      className={'pdfThumbCard' + (selectedPages.has(pno) ? ' selected' : '')}
                    >
                      <input
                        type="checkbox"
                        className="pdfThumbCheck"
                        aria-label={`Select page ${pno}`}
                        checked={selectedPages.has(pno)}
                        onChange={() => setSelectedPages(prev => {
                          const next = new Set(prev);
                          if (next.has(pno)) next.delete(pno); else next.add(pno);
                          return next;
                        })}
                      />
                      <img src={`/api/assist/pdf-studio/${encodeURIComponent(doc.docId)}/page/${pno}.png?zoom=0.5&v=${renderTick}`} alt={`Page ${pno} thumbnail`}/>
                      <span className="pdfThumbLabel"><GripVertical size={11}/> Page {pno}</span>
                    </div>
                  ))}
                </div>

                <div style={{display: 'flex', gap: 8, flexWrap: 'wrap'}}>
                  <button type="button" className="btn primary" disabled={!orderChanged || !!busy} onClick={applyReorder}>
                    Apply new page order
                  </button>
                  <button type="button" className="btn" disabled={!selectedPages.size || !!busy} onClick={() => rotateSelectedPages(90)}>
                    <RotateCw size={14}/> Rotate selected 90°
                  </button>
                  <button type="button" className="btn" disabled={!selectedPages.size || !!busy} onClick={extractSelectedPages}>
                    <FileText size={14}/> Extract selected as new PDF
                  </button>
                  <button type="button" className="btn" disabled={!selectedPages.size || doc.pageCount - selectedPages.size < 1 || !!busy} onClick={removeSelectedPages}>
                    <Trash2 size={14}/> Remove selected pages
                  </button>
                </div>

                <ToolSection icon={<Hash size={14}/>} title="Add Page Numbers">
                  <div style={{display: 'flex', gap: 8, flexWrap: 'wrap'}}>
                    <label style={{flex: 1}}>Position
                      <select value={pageNumPosition} onChange={e => setPageNumPosition(e.target.value)}>
                        <option value="bottom-center">Bottom center</option>
                        <option value="bottom-left">Bottom left</option>
                        <option value="bottom-right">Bottom right</option>
                        <option value="top-center">Top center</option>
                        <option value="top-left">Top left</option>
                        <option value="top-right">Top right</option>
                      </select>
                    </label>
                    <label style={{flex: 1}}>Start at<input type="number" min={1} value={pageNumStart} onChange={e => setPageNumStart(Number(e.target.value))}/></label>
                  </div>
                  <button type="button" className="btn" disabled={!!busy} onClick={applyPageNumbers}>Add page numbers</button>
                </ToolSection>

                <ToolSection icon={<Crop size={14}/>} title="Crop Pages">
                  <div style={{display: 'flex', gap: 8, flexWrap: 'wrap'}}>
                    {(['top', 'bottom', 'left', 'right'] as const).map(side => (
                      <label key={side} style={{flex: 1, minWidth: 70}}>{side[0].toUpperCase() + side.slice(1)} (pt)
                        <input type="number" min={0} value={cropMargins[side]} onChange={e => setCropMargins(m => ({...m, [side]: Number(e.target.value)}))}/>
                      </label>
                    ))}
                  </div>
                  <label style={{display: 'flex', alignItems: 'center', gap: 6}}>
                    <input type="checkbox" checked={cropScope === 'selected'} disabled={!selectedPages.size} onChange={e => setCropScope(e.target.checked ? 'selected' : 'all')}/>
                    Apply only to {selectedPages.size || 0} selected page(s)
                  </label>
                  <button type="button" className="btn" disabled={!!busy} onClick={applyCrop}>Crop pages</button>
                </ToolSection>

                <ToolSection icon={<Scissors size={14}/>} title="Split PDF" subtitle="Downloads a ZIP">
                  <label>Mode
                    <select value={splitMode} onChange={e => setSplitMode(e.target.value as typeof splitMode)}>
                      <option value="every_page">Every page into its own file</option>
                      <option value="every_n">Every N pages per file</option>
                      <option value="ranges">Custom page-range groups</option>
                    </select>
                  </label>
                  {splitMode === 'every_n' && (
                    <label>Pages per file<input type="number" min={1} max={doc.pageCount} value={splitN} onChange={e => setSplitN(Number(e.target.value))}/></label>
                  )}
                  {splitMode === 'ranges' && (
                    <label>Groups (separate output files with ;)<input value={splitRanges} onChange={e => setSplitRanges(e.target.value)} placeholder="e.g. 1-3;4-5;6"/></label>
                  )}
                  <button type="button" className="btn" disabled={!!busy} onClick={runSplit}>
                    <Scissors size={14}/> Split &amp; Download ZIP
                  </button>
                </ToolSection>
              </div>
            )}

            {toolTab === 'optimize' && (
              <div className="pdfToolSection">
                <ToolSection icon={<Minimize2 size={14}/>} title="Compress PDF" subtitle={compressResult ? `${compressResult.savedPercent}% saved` : undefined} defaultOpen>
                  <label>Compression level
                    <select value={compressLevel} onChange={e => setCompressLevel(e.target.value as typeof compressLevel)}>
                      <option value="low">Low (best quality)</option>
                      <option value="medium">Medium (recommended)</option>
                      <option value="high">High (smallest file)</option>
                    </select>
                  </label>
                  <button type="button" className="btn primary" disabled={!!busy} onClick={() => void runCompress()}>
                    <Minimize2 size={14}/> Compress PDF
                  </button>
                  {compressResult && (
                    <div style={{padding: 10, borderRadius: 8, background: '#ffffff', border: '1px solid #e2e8f0', fontSize: '0.8rem'}}>
                      <div>{formatBytes(compressResult.originalSizeBytes)} → {formatBytes(compressResult.compressedSizeBytes)}</div>
                      <strong style={{color: '#0d9488'}}>{compressResult.savedPercent}% saved</strong> · {compressResult.imagesCompressed} image(s) recompressed
                    </div>
                  )}
                </ToolSection>

                <ToolSection icon={<Wrench size={14}/>} title="Repair PDF" subtitle="Fix a damaged PDF">
                  <small style={{color: '#64748b'}}>Detect and recover a damaged or corrupted PDF structure.</small>
                  <button type="button" className="btn" disabled={!!busy} onClick={() => void runRepair()}>
                    <Wrench size={14}/> Repair PDF
                  </button>
                  {repairResult && (
                    <div style={{padding: 10, borderRadius: 8, background: '#ffffff', border: '1px solid #e2e8f0', fontSize: '0.8rem'}}>
                      {repairResult.issuesFixed.length === 0 ? 'No issues found — structure already valid.' : (
                        <ul style={{margin: 0, paddingLeft: 18}}>
                          {repairResult.issuesFixed.map((issue, i) => <li key={i}>{issue}</li>)}
                        </ul>
                      )}
                    </div>
                  )}
                </ToolSection>

                <ToolSection icon={<Layers2 size={14}/>} title="Flatten PDF" subtitle="Annotations + forms">
                  <small style={{color: '#64748b'}}>Bakes annotations and form fields into the page so they can no longer be edited, keeping the same appearance.</small>
                  <button type="button" className="btn" disabled={!!busy} onClick={() => void runFlatten()}>
                    <Layers2 size={14}/> Flatten PDF
                  </button>
                </ToolSection>

                <ToolSection icon={<Archive size={14}/>} title="Convert to PDF/A" subtitle="Archival format">
                  <small style={{color: '#64748b'}}>Archival format for long-term storage. Requires the optional Intelligence Worker (OCRmyPDF).</small>
                  <button type="button" className="btn" disabled={!!busy} onClick={() => void runPdfA()}>
                    <Archive size={14}/> Convert to PDF/A
                  </button>
                  {pdfaValid !== null && (
                    <small style={{color: pdfaValid ? '#0d9488' : '#b45309'}}>
                      {pdfaValid ? 'Converted and validated as PDF/A.' : 'Converted, but conformance could not be verified.'}
                    </small>
                  )}
                </ToolSection>

                <ToolSection icon={<Tag size={14}/>} title="Document Metadata" subtitle="View, edit, remove">
                  {(['title', 'author', 'subject', 'keywords', 'creator', 'producer'] as const).map(field => (
                    <label key={field}>{field[0].toUpperCase() + field.slice(1)}
                      <input value={metaFields[field]} onChange={e => setMetaFields(m => ({...m, [field]: e.target.value}))}/>
                    </label>
                  ))}
                  <div style={{display: 'flex', gap: 8, flexWrap: 'wrap'}}>
                    <button type="button" className="btn primary" disabled={!!busy} onClick={() => void saveMetadata()}>Save Metadata</button>
                    <button type="button" className="btn" disabled={!!busy} onClick={() => void removeAllMetadata()}>
                      <Trash2 size={14}/> Remove All Metadata
                    </button>
                  </div>
                </ToolSection>
              </div>
            )}

            {toolTab === 'sign' && (
              <div className="pdfToolSection">
                <label>Signer Name<input value={signerName} onChange={e => setSignerName(e.target.value)} placeholder="Enter full name…"/></label>
                <span style={{fontSize: '0.8rem', fontWeight: 600}}>Draw Signature (or leave blank for digital stamp)</span>
                <canvas
                  ref={sigCanvasRef}
                  className="pdfSigCanvas"
                  width={320}
                  height={110}
                  onPointerDown={startDraw}
                  onPointerMove={moveDraw}
                  onPointerUp={endDraw}
                  onPointerLeave={endDraw}
                />
                <div style={{display: 'flex', gap: 8}}>
                  <button type="button" className="btn" onClick={clearSig}>Clear</button>
                  <button type="button" className="btn primary" disabled={!!busy} onClick={() => void applySignature()}>
                    <PenTool size={14}/> Apply E-Signature on Page {page}
                  </button>
                </div>

                <hr style={{border: 0, borderTop: '1px solid #e2e8f0', width: '100%'}}/>
                <strong style={{fontSize: '0.84rem'}}>Document Change Tracking ({doc.audit?.length || 0})</strong>
                <div className="pdfAuditList">
                  {(doc.audit || []).slice().reverse().map(item => (
                    <div key={item.id} className="pdfAuditRow">
                      <strong>{item.action}</strong> · {item.user} <small>({item.timestamp})</small>
                      <div>{item.detail}</div>
                      {item.sha256 && <small style={{color: '#64748b'}}>SHA256: {item.sha256}</small>}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {toolTab === 'security' && (
              <div className="pdfToolSection">
                <ToolSection icon={<Lock size={14}/>} title="Protect PDF with Password" defaultOpen>
                  <label>Open Password<input type="password" value={encPassword} onChange={e => setEncPassword(e.target.value)} placeholder="Password required to open PDF"/></label>
                  <label>Owner Password (optional)<input type="password" value={ownerPassword} onChange={e => setOwnerPassword(e.target.value)} placeholder="Permissions password"/></label>
                  <button type="button" className="btn primary" disabled={!encPassword || !!busy} onClick={() => void encryptAndDownload()}>
                    <Lock size={14}/> Encrypt &amp; Download Protected PDF
                  </button>
                </ToolSection>

                {doc.encrypted && (
                  <ToolSection icon={<Unlock size={14}/>} title="Unlock Password-Protected PDF" defaultOpen>
                    <label>Unlock Encrypted PDF<input type="password" value={unlockPassword} onChange={e => setUnlockPassword(e.target.value)} placeholder="Enter PDF password"/></label>
                    <button type="button" className="btn" disabled={!unlockPassword || !!busy} onClick={() => void unlockDocument()}>
                      <Unlock size={14}/> Unlock PDF
                    </button>
                  </ToolSection>
                )}

                <ToolSection icon={<ShieldCheck size={14}/>} title="View &amp; Manage Permissions" subtitle={permissions?.encrypted ? 'Encrypted' : 'Not encrypted'}>
                  <small style={{color: '#64748b'}}>Current working-copy permissions (always open here). Set restricted permissions on an exported encrypted copy below — this needs a separate Owner password to actually take effect (see Protect PDF above).</small>
                  {permissions && (
                    <div style={{display: 'flex', flexWrap: 'wrap', gap: 6}}>
                      {Object.entries(permissions.permissions).map(([name, allowed]) => (
                        <span key={name} className="badge" style={{background: allowed ? '#ecfdf5' : '#fef2f2', color: allowed ? '#047857' : '#b91c1c'}}>{name.replace('_', ' ')}: {allowed ? 'allowed' : 'denied'}</span>
                      ))}
                    </div>
                  )}
                  <strong style={{fontSize: '0.8rem', marginTop: 6}}>Set custom permissions on export</strong>
                  <div style={{display: 'flex', flexWrap: 'wrap', gap: 10}}>
                    {Object.keys(permFlags).map(name => (
                      <label key={name} style={{flexDirection: 'row', alignItems: 'center', gap: 6, fontWeight: 400}}>
                        <input type="checkbox" checked={permFlags[name]} onChange={e => setPermFlags(p => ({...p, [name]: e.target.checked}))}/>
                        {name.replace('_', ' ')}
                      </label>
                    ))}
                  </div>
                  <button type="button" className="btn" disabled={!encPassword || !ownerPassword || !!busy} onClick={() => void encryptWithPermissions()}>
                    <Lock size={14}/> Encrypt with These Permissions
                  </button>
                  {!ownerPassword && <small style={{color: '#b45309'}}>Enter an Owner password above (in Protect PDF) different from the Open password — permission restrictions only take effect with a distinct owner password.</small>}
                </ToolSection>

                <ToolSection icon={<EyeOff size={14}/>} title="Redact Sensitive Information" subtitle="Permanent">
                  <small style={{color: '#64748b'}}>Permanently removes matching text (not a visual overlay — the underlying content is deleted).</small>
                  <label>Text to redact (every match on every page)<input value={redactSearchText} onChange={e => setRedactSearchText(e.target.value)} placeholder="e.g. a name, account number, or tag"/></label>
                  <button type="button" className="btn primary" disabled={!redactSearchText.trim() || !!busy} onClick={() => void runRedact()}>
                    <EyeOff size={14}/> Redact &amp; Save
                  </button>
                  {redactResult && <small style={{color: '#0d9488'}}>Permanently redacted {redactResult.redactedCount} area(s).</small>}
                </ToolSection>

                <ToolSection icon={<ListChecks size={14}/>} title="Fill &amp; Manage PDF Forms" subtitle={formFields.length ? `${formFields.length} field(s)` : 'No form fields'}>
                  {formFields.length === 0 ? (
                    <small style={{color: '#64748b'}}>This document has no AcroForm fields.</small>
                  ) : (
                    <>
                      {formFields.map(field => (
                        <label key={field.name}>{field.name} <small style={{fontWeight: 400, color: '#94a3b8'}}>(p{field.page} · {field.type})</small>
                          {field.choices.length ? (
                            <select value={formValues[field.name] ?? ''} onChange={e => setFormValues(v => ({...v, [field.name]: e.target.value}))}>
                              <option value="">—</option>
                              {field.choices.map(choice => <option key={choice} value={choice}>{choice}</option>)}
                            </select>
                          ) : (
                            <input value={formValues[field.name] ?? ''} onChange={e => setFormValues(v => ({...v, [field.name]: e.target.value}))}/>
                          )}
                        </label>
                      ))}
                      <button type="button" className="btn primary" disabled={!!busy} onClick={() => void saveFormFields()}>Save Form Fields</button>
                    </>
                  )}
                </ToolSection>
              </div>
            )}

            {toolTab === 'ai' && (
              <div className="pdfToolSection">
                <ToolSection icon={<Sparkles size={14}/>} title="AI PDF Summarizer &amp; Q&amp;A" defaultOpen>
                  <label>Ask AI about this PDF (optional)<input value={aiQuestion} onChange={e => setAiQuestion(e.target.value)} placeholder="Summarize key points, or ask a question…"/></label>
                  <button type="button" className="btn primary" disabled={!!busy} onClick={() => void runAiInsights()}>
                    <Sparkles size={14}/> Generate Summary &amp; Insights
                  </button>
                  {aiResult && (
                    <div style={{padding: 10, borderRadius: 8, background: '#ffffff', border: '1px solid #e2e8f0', fontSize: '0.83rem'}}>
                      <strong>{aiResult.mode}</strong>
                      <p style={{whiteSpace: 'pre-wrap', margin: '6px 0 0'}}>{aiResult.answer}</p>
                    </div>
                  )}
                </ToolSection>

                <ToolSection icon={<MessageCircle size={14}/>} title="Chat with PDF" subtitle={chatHistory.length ? `${chatHistory.length / 2} turn(s)` : undefined}>
                  <div className="pdfListScroll" style={{maxHeight: 220}}>
                    {chatHistory.length === 0 && <small style={{color: '#64748b'}}>Ask a follow-up question — answers cite the pages they used.</small>}
                    {chatHistory.map((turn, i) => (
                      <div key={i} style={{padding: '6px 8px', borderRadius: 6, background: turn.role === 'user' ? '#eef2ff' : '#ffffff', border: '1px solid #e2e8f0', marginBottom: 4, fontSize: '0.8rem'}}>
                        <strong style={{textTransform: 'capitalize'}}>{turn.role}</strong>{turn.mode && <small style={{color: '#64748b'}}> · {turn.mode}</small>}
                        <p style={{whiteSpace: 'pre-wrap', margin: '4px 0 0'}}>{turn.content}</p>
                        {!!turn.sourcePages?.length && (
                          <div style={{display: 'flex', gap: 4, marginTop: 4}}>
                            {turn.sourcePages.map(p => <button key={p} type="button" className="chip" onClick={() => jumpToPage(p)}>Page {p}</button>)}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                  <div style={{display: 'flex', gap: 6}}>
                    <input value={chatMessage} onChange={e => setChatMessage(e.target.value)} placeholder="Ask a question about this document…" onKeyDown={e => { if (e.key === 'Enter') void sendChatMessage(); }}/>
                    <button type="button" className="btn primary" disabled={!chatMessage.trim() || !!busy} onClick={() => void sendChatMessage()}>Send</button>
                  </div>
                </ToolSection>

                <ToolSection icon={<KeyRound size={14}/>} title="Extract Key Information">
                  <button type="button" className="btn primary" disabled={!!busy} onClick={() => void runKeyInfo()}>
                    <KeyRound size={14}/> Extract Key Information
                  </button>
                  {keyInfoResult && (
                    <div style={{padding: 10, borderRadius: 8, background: '#ffffff', border: '1px solid #e2e8f0', fontSize: '0.8rem'}}>
                      {keyInfoResult.fields.map((f, i) => <div key={i}><strong>{f.label}:</strong> {f.value}</div>)}
                    </div>
                  )}
                </ToolSection>

                <ToolSection icon={<Braces size={14}/>} title="Convert PDF into Structured Data">
                  <label>Schema hint (optional)<input value={schemaHint} onChange={e => setSchemaHint(e.target.value)} placeholder="e.g. {title, date, sections: [...]}"/></label>
                  <button type="button" className="btn primary" disabled={!!busy} onClick={() => void runStructuredData()}>
                    <Braces size={14}/> Extract Structured Data
                  </button>
                  {structuredDataResult && (
                    <pre style={{padding: 10, borderRadius: 8, background: '#ffffff', border: '1px solid #e2e8f0', fontSize: '0.76rem', overflow: 'auto', maxHeight: 220}}>
                      {JSON.stringify(structuredDataResult.data, null, 2)}
                    </pre>
                  )}
                </ToolSection>

                <ToolSection icon={<Table size={14}/>} title="Extract Tables from PDF" subtitle={tablesAiResult ? `${tablesAiResult.tableCount} table(s)` : undefined}>
                  <small style={{color: '#64748b'}}>For an Excel download instead, use PDF → Excel in the top bar.</small>
                  <button type="button" className="btn primary" disabled={!!busy} onClick={() => void runTablesAi()}>
                    <Table size={14}/> Extract Tables
                  </button>
                  {tablesAiResult && <p style={{fontSize: '0.82rem'}}>{tablesAiResult.description}</p>}
                </ToolSection>

                <ToolSection icon={<Languages size={14}/>} title="Translate PDF">
                  <label>Target language<input value={translateTarget} onChange={e => setTranslateTarget(e.target.value)} placeholder="e.g. French, Tamil, German"/></label>
                  <button type="button" className="btn primary" disabled={!translateTarget.trim() || !!busy} onClick={() => void runTranslate()}>
                    <Languages size={14}/> Translate
                  </button>
                  {translateResult && (
                    translateResult.mode === 'Unavailable'
                      ? <small style={{color: '#b45309'}}>{translateResult.answer}</small>
                      : <div style={{padding: 10, borderRadius: 8, background: '#ffffff', border: '1px solid #e2e8f0', fontSize: '0.82rem', whiteSpace: 'pre-wrap'}}>{translateResult.translatedText}</div>
                  )}
                </ToolSection>

                <ToolSection icon={<BookOpen size={14}/>} title="Explain Technical Document">
                  <button type="button" className="btn primary" disabled={!!busy} onClick={() => void runExplain()}>
                    <BookOpen size={14}/> Explain in Plain Language
                  </button>
                  {explainResult && <div style={{padding: 10, borderRadius: 8, background: '#ffffff', border: '1px solid #e2e8f0', fontSize: '0.82rem', whiteSpace: 'pre-wrap'}}>{explainResult.answer}</div>}
                </ToolSection>

                <ToolSection icon={<FileOutput size={14}/>} title="Generate Report from PDF">
                  <label>Report title (optional)<input value={reportTitle} onChange={e => setReportTitle(e.target.value)} placeholder="e.g. Weekly Status Report"/></label>
                  <button type="button" className="btn primary" disabled={!!busy} onClick={() => void runGenerateReport()}>
                    <FileOutput size={14}/> Generate Report PDF
                  </button>
                </ToolSection>

                <ToolSection icon={<FilePlus2 size={14}/>} title="Create New PDF with Generative AI">
                  <label>Title<input value={aiTitle} onChange={e => setAiTitle(e.target.value)} placeholder="e.g. Ringframe Safety SOP"/></label>
                  <label>Instructions<textarea rows={2} value={aiPrompt} onChange={e => setAiPrompt(e.target.value)} placeholder="Describe what to generate…"/></label>
                  <button type="button" className="btn" disabled={!!busy} onClick={() => void createAiPdf()}>
                    <FilePlus2 size={14}/> Generate New PDF
                  </button>
                </ToolSection>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
