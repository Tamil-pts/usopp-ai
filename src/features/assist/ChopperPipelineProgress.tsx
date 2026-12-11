import {useEffect, useRef, useState} from 'react';
import {AlertTriangle, CheckCircle2, Circle, Download, Eye, Loader2, PlayCircle, XCircle} from 'lucide-react';
import {trackPipelineCompletion} from './pipelineNotifications';

export interface PipelineStep {
  id: string;
  title: string;
  status: 'pending' | 'running' | 'complete' | 'error' | 'skipped';
  detail?: string;
}

export interface PipelineOutput {
  stepTitle: string;
  fileName: string;
  type: string;
  status: string;
  downloadUrl: string;
}

export interface PipelineCardProps {
  pipelineId: string;
  projectName?: string;
  steps: PipelineStep[];
  outputs?: PipelineOutput[];
}

interface PipelineState {
  status: string;
  steps: PipelineStep[];
  outputs: PipelineOutput[];
  counts?: {pass: number; fail: number; warning: number; error: number; groups: number} | null;
  stopReason?: string;
  canResume?: boolean;
}

const TERMINAL = new Set(['complete', 'error', 'stopped-for-correction']);

function stepIcon(status: string) {
  if (status === 'complete') return <CheckCircle2 size={16} className="pipelineIcon complete"/>;
  if (status === 'running') return <Loader2 size={16} className="pipelineIcon running spin"/>;
  if (status === 'error') return <XCircle size={16} className="pipelineIcon error"/>;
  if (status === 'skipped') return <Circle size={16} className="pipelineIcon skipped"/>;
  return <Circle size={16} className="pipelineIcon pending"/>;
}

export function ChopperPipelineProgress({card}: {card: PipelineCardProps}) {
  const [state, setState] = useState<PipelineState>({
    status: 'running', steps: card.steps || [], outputs: card.outputs || [], counts: null, stopReason: '',
  });
  const [pollEpoch, setPollEpoch] = useState(0);
  const [resuming, setResuming] = useState(false);
  const [resumeError, setResumeError] = useState('');
  const timer = useRef<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function poll() {
      try {
        const res = await fetch(`/api/assist/pipeline/${card.pipelineId}`, {credentials: 'include'});
        if (res.ok) {
          const data = await res.json();
          if (!cancelled) setState(data);
          if (!cancelled && !TERMINAL.has(data.status)) {
            timer.current = window.setTimeout(poll, 2000);
          }
          return;
        }
      } catch {
        // retry below
      }
      if (!cancelled) timer.current = window.setTimeout(poll, 4000);
    }
    void poll();
    return () => {
      cancelled = true;
      if (timer.current) window.clearTimeout(timer.current);
    };
  }, [card.pipelineId, pollEpoch]);

  async function approveAndContinue() {
    if (resuming) return;
    setResuming(true);
    setResumeError('');
    try {
      const res = await fetch(`/api/assist/pipeline/${card.pipelineId}/resume`, {method: 'POST', credentials: 'include'});
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || 'Could not resume the pipeline.');
      }
      setState(current => ({...current, status: 'running', stopReason: ''}));
      setPollEpoch(epoch => epoch + 1);
      trackPipelineCompletion(card.pipelineId, card.projectName); // re-arm notification coverage past the override
    } catch (reason) {
      setResumeError(reason instanceof Error ? reason.message : 'Could not resume the pipeline.');
    } finally {
      setResuming(false);
    }
  }

  const steps = state.steps?.length ? state.steps : card.steps;
  const outputs = state.outputs || [];
  const activeStep = steps.find(s => s.status === 'running') || [...steps].reverse().find(s => s.status === 'complete' || s.status === 'error');

  const statusLabel = state.status === 'running' ? 'Running'
    : state.status === 'complete' ? 'Complete'
    : state.status === 'stopped-for-correction' ? 'Stopped for correction'
    : state.status === 'error' ? 'Error'
    : state.status;

  return (
    <div className="chopperActionCard pipelineCard" role="region" aria-label="Task Pipeline Execution">
      <div className="actionCardHeader">
        <span className="actionBadge plan">Task Execution</span>
        <h4>{card.projectName || 'Project'} — {statusLabel}</h4>
      </div>

      <div className="pipelineStepper">
        {steps.map((step, i) => (
          <div key={step.id} className={`pipelineStepperNode ${step.status}`}>
            {stepIcon(step.status)}
            <span>{i + 1}. {step.title}</span>
          </div>
        ))}
      </div>

      {activeStep && (
        <div className="pipelineStepDetail">
          <strong>{activeStep.title}</strong>
          <span className={`pipelineStepStatus ${activeStep.status}`}>{activeStep.status}</span>
          {activeStep.detail && <p>{activeStep.detail}</p>}
        </div>
      )}

      {state.status === 'stopped-for-correction' && (
        <>
          <div className="actionNotice warning">
            <AlertTriangle size={14}/>
            <span>{state.stopReason || 'Byte-packet check did not pass. Fix the project and run the pipeline again, or approve continuing with the current result.'}</span>
          </div>
          {state.canResume !== false && (
            <div className="actionCardFooter pipelineResumeRow">
              <button type="button" className="actionPrimaryBtn" disabled={resuming} onClick={() => void approveAndContinue()}>
                <PlayCircle size={14}/> {resuming ? 'Resuming…' : 'Approve & continue anyway'}
              </button>
              <span className="pipelineResumeHint">Generates metadata, correction notes, the validation report and closure report using this check result. The decision is recorded in the audit log.</span>
            </div>
          )}
          {resumeError && <p className="errorMsg">{resumeError}</p>}
        </>
      )}

      {state.status === 'error' && (
        <div className="actionNotice warning">
          <AlertTriangle size={14}/>
          <span>{activeStep?.detail || 'The pipeline stopped because a step failed.'}</span>
        </div>
      )}

      {outputs.length > 0 && (
        <div className="pipelineOutputs">
          <strong>Outputs</strong>
          <table>
            <thead><tr><th>File</th><th>Type</th><th>Status</th><th/></tr></thead>
            <tbody>
              {outputs.map((output, i) => (
                <tr key={i}>
                  <td>{output.fileName}</td>
                  <td>{output.type}</td>
                  <td>{output.status}</td>
                  <td className="pipelineOutputActions">
                    <a href={output.downloadUrl} target="_blank" rel="noreferrer" title={`Download ${output.fileName}`}><Download size={14}/></a>
                    <a href={output.downloadUrl} target="_blank" rel="noreferrer" title={`Preview ${output.fileName}`}><Eye size={14}/></a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
