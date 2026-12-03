import {useEffect, useRef, useState} from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Download,
  FilePlus2,
  FileText,
  Image as ImageIcon,
  Layers,
  Lock,
  MessageSquarePlus,
  Move,
  PenTool,
  RotateCw,
  ScanSearch,
  Search,
  Sparkles,
  Trash2,
  Unlock,
  Upload,
  Wand2,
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

type ToolTab = 'search' | 'edit' | 'sign' | 'security' | 'ai';

export default function PdfStudio() {
  const [doc, setDoc] = useState<PdfDocInfo | null>(null);
  const [page, setPage] = useState(1);
  const [scrollAll, setScrollAll] = useState(false);
  const [renderTick, setRenderTick] = useState(0);
  const [toolTab, setToolTab] = useState<ToolTab>('search');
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

  const pageMetaFor = (pno: number) =>
    doc?.pages?.find(p => p.page === pno) || {page: pno, width: 595, height: 842, wordCount: 0};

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
        <button type="button" className="btn primary" disabled={!!busy} onClick={() => uploadInputRef.current?.click()}>
          <Upload size={15}/> Upload PDF
        </button>
        {doc && (
          <>
            <button type="button" className="btn" disabled={!!busy || doc.encrypted} onClick={() => void convertToWord()}>
              <FileText size={15}/> PDF → Word (.docx)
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
                <strong style={{fontSize: '0.85rem'}}>AES-256 File Encryption</strong>
                <label>Open Password<input type="password" value={encPassword} onChange={e => setEncPassword(e.target.value)} placeholder="Password required to open PDF"/></label>
                <label>Owner Password (optional)<input type="password" value={ownerPassword} onChange={e => setOwnerPassword(e.target.value)} placeholder="Permissions password"/></label>
                <button type="button" className="btn primary" disabled={!encPassword || !!busy} onClick={() => void encryptAndDownload()}>
                  <Lock size={14}/> Encrypt &amp; Download Protected PDF
                </button>

                {doc.encrypted && (
                  <>
                    <hr style={{border: 0, borderTop: '1px solid #e2e8f0', width: '100%'}}/>
                    <label>Unlock Encrypted PDF<input type="password" value={unlockPassword} onChange={e => setUnlockPassword(e.target.value)} placeholder="Enter PDF password"/></label>
                    <button type="button" className="btn" disabled={!unlockPassword || !!busy} onClick={() => void unlockDocument()}>
                      <Unlock size={14}/> Unlock PDF
                    </button>
                  </>
                )}
              </div>
            )}

            {toolTab === 'ai' && (
              <div className="pdfToolSection">
                <strong style={{fontSize: '0.85rem'}}>AI-Powered Insights &amp; Summary</strong>
                <label>Ask AI about this PDF (optional)<input value={aiQuestion} onChange={e => setAiQuestion(e.target.value)} placeholder="Summarize key points, or ask a question…"/></label>
                <button type="button" className="btn primary" disabled={!!busy} onClick={() => void runAiInsights()}>
                  <Sparkles size={14}/> Generate Summary &amp; Insights
                </button>
                {aiResult && (
                  <div style={{padding: 10, borderRadius: 8, background: '#f8fafc', border: '1px solid #e2e8f0', fontSize: '0.83rem'}}>
                    <strong>{aiResult.mode}</strong>
                    <p style={{whiteSpace: 'pre-wrap', margin: '6px 0 0'}}>{aiResult.answer}</p>
                  </div>
                )}

                <hr style={{border: 0, borderTop: '1px solid #e2e8f0', width: '100%'}}/>
                <strong style={{fontSize: '0.85rem'}}>Create New PDF with Generative AI</strong>
                <label>Title<input value={aiTitle} onChange={e => setAiTitle(e.target.value)} placeholder="e.g. Ringframe Safety SOP"/></label>
                <label>Instructions<textarea rows={2} value={aiPrompt} onChange={e => setAiPrompt(e.target.value)} placeholder="Describe what to generate…"/></label>
                <button type="button" className="btn" disabled={!!busy} onClick={() => void createAiPdf()}>
                  <FilePlus2 size={14}/> Generate New PDF
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
