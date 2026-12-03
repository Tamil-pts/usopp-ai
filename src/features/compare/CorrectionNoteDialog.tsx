import {useState} from 'react';
import {Download, FileCheck2, X} from 'lucide-react';
import './correction-note-dialog.css';

export interface CorrectionNoteForm {
  version: string;
  checklistNo: string;
  machineModel: string;
  system: string;
  baseVersion: string;
  modifiedVersion: string;
  defectNumber: string;
  correctionDescription: string;
  developedBy: string;
  developedDate: string;
  background: string;
  objective: string;
  introduction: string;
  format: 'pdf' | 'docx';
}

const ddmmyyyy = () => {
  const d = new Date();
  return `${String(d.getDate()).padStart(2, '0')}/${String(d.getMonth() + 1).padStart(2, '0')}/${d.getFullYear()}`;
};

export function CorrectionNoteDialog({
  sessionId,
  endpointUrl,
  projectName,
  baseName,
  developedName,
  username,
  skipLayout = false,
  onClose,
}: {
  sessionId: string;
  endpointUrl?: string;
  projectName: string;
  baseName: string;
  developedName: string;
  username: string;
  skipLayout?: boolean;
  onClose: () => void;
}) {
  const [form, setForm] = useState<CorrectionNoteForm>({
    version: '001',
    checklistNo: 'SOP_MEC_CL_015',
    machineModel: projectName || developedName || '',
    system: 'B&R',
    baseVersion: baseName || '',
    modifiedVersion: developedName || '',
    defectNumber: '-',
    correctionDescription: '',
    developedBy: username || '',
    developedDate: ddmmyyyy(),
    background: '',
    objective: '',
    introduction: '',
    format: 'pdf',
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const set = <K extends keyof CorrectionNoteForm>(key: K, value: CorrectionNoteForm[K]) =>
    setForm(prev => ({...prev, [key]: value}));

  const generate = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      const targetUrl = endpointUrl || `/api/local/compare/correction-note/${encodeURIComponent(sessionId)}`;
      const response = await fetch(targetUrl, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({...form, skipLayoutProperties: skipLayout}),
      });
      if (!response.ok) {
        let detail = 'Could not generate Software Correction Note.';
        try {
          const data = await response.json();
          if (typeof data.detail === 'string') detail = data.detail;
        } catch {/* ignore */}
        throw new Error(detail);
      }
      const blob = await response.blob();
      const cd = response.headers.get('content-disposition') || '';
      const match = cd.match(/filename="?([^"]+)"?/i);
      const ext = form.format === 'docx' ? 'docx' : 'pdf';
      const filename = match?.[1] || `${developedName || 'MatchView'}_Software_Correction_Note.${ext}`;
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to prepare Software Correction Note.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="scnDialogBackdrop" role="dialog" aria-modal="true" aria-labelledby="scn-dialog-title">
      <form className="scnDialogCard" onSubmit={e => void generate(e)}>
        <div className="scnDialogHead">
          <div>
            <h3 id="scn-dialog-title"><FileCheck2 size={18}/> Prepare Software Correction Note</h3>
            <p>Exports SOP_MEC_CL_015 format with HMI / Screen previews, highlighted PLC code/network diffs, and subroutine summaries.</p>
          </div>
          <button type="button" className="scnCloseBtn" onClick={onClose} aria-label="Close"><X size={16}/></button>
        </div>

        <div className="scnFormatBar">
          <span>Output format:</span>
          <label className={'scnFormatOption' + (form.format === 'pdf' ? ' active' : '')}>
            <input type="radio" name="scnFormat" checked={form.format === 'pdf'} onChange={() => set('format', 'pdf')}/>
            PDF Document (.pdf)
          </label>
          <label className={'scnFormatOption' + (form.format === 'docx' ? ' active' : '')}>
            <input type="radio" name="scnFormat" checked={form.format === 'docx'} onChange={() => set('format', 'docx')}/>
            Word Document (.docx)
          </label>
        </div>

        <div className="scnGrid">
          <label className="scnField">Version<input maxLength={40} value={form.version} onChange={e => set('version', e.target.value)} required/></label>
          <label className="scnField">Check List No<input maxLength={80} value={form.checklistNo} onChange={e => set('checklistNo', e.target.value)} required/></label>
          <label className="scnField">Machine / Model<input maxLength={120} value={form.machineModel} onChange={e => set('machineModel', e.target.value)} required/></label>
          <label className="scnField">System<input maxLength={80} value={form.system} onChange={e => set('system', e.target.value)} required/></label>
          <label className="scnField">Base Version No.<input maxLength={120} value={form.baseVersion} onChange={e => set('baseVersion', e.target.value)} required/></label>
          <label className="scnField">Modified Version No.<input maxLength={120} value={form.modifiedVersion} onChange={e => set('modifiedVersion', e.target.value)} required/></label>
          <label className="scnField">Defect number (Only for defects)<input maxLength={80} value={form.defectNumber} onChange={e => set('defectNumber', e.target.value)}/></label>
          <label className="scnField">Developed by<input maxLength={120} value={form.developedBy} onChange={e => set('developedBy', e.target.value)} required/></label>
          <label className="scnField">Developed Date<input maxLength={40} value={form.developedDate} onChange={e => set('developedDate', e.target.value)} required/></label>
        </div>

        <label className="scnField">
          Correction Description (leave blank to auto-generate numbered list from MatchView changes)
          <textarea rows={3} maxLength={4000} value={form.correctionDescription} onChange={e => set('correctionDescription', e.target.value)} placeholder="1. Added Machine stoppage reason screen&#10;2. Modified IP address min/max..."/>
        </label>

        <details className="scnDetails">
          <summary>Background, Objective &amp; Introduction (optional)</summary>
          <div className="scnDetailsBody">
            <label className="scnField">Background of software correction<textarea rows={2} maxLength={2000} value={form.background} onChange={e => set('background', e.target.value)}/></label>
            <label className="scnField">Objective of work done<textarea rows={2} maxLength={2000} value={form.objective} onChange={e => set('objective', e.target.value)}/></label>
            <label className="scnField">Introduction<textarea rows={2} maxLength={2000} value={form.introduction} onChange={e => set('introduction', e.target.value)}/></label>
          </div>
        </details>

        {error && <p className="scnError" role="alert">{error}</p>}

        <div className="scnActions">
          <button type="button" className="btn" onClick={onClose} disabled={busy}>Cancel</button>
          <button type="submit" className="btn primary" disabled={busy}>
            <Download size={14}/> {busy ? `Preparing ${form.format.toUpperCase()}…` : `Generate & Download ${form.format.toUpperCase()}`}
          </button>
        </div>
      </form>
    </div>
  );
}
