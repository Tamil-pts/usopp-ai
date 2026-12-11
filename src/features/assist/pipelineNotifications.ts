import {desktopStatus} from '../../shared/desktopNotifications';

const TERMINAL = new Set(['complete', 'error', 'stopped-for-correction']);
const POLL_MS = 4000;
const tracked = new Map<string, string>();
let timer: number | null = null;

function describe(status: string, projectName: string): {title: string; body: string} {
 const name = projectName || 'Project';
 if (status === 'complete') return {title: 'Task pipeline complete', body: `${name}: all steps finished. Outputs are ready to download in Chopper.`};
 if (status === 'stopped-for-correction') return {title: 'Task pipeline needs correction', body: `${name}: the byte-packet check did not pass. Open Chopper to review the issues, then fix and re-run or approve to continue anyway.`};
 return {title: 'Task pipeline failed', body: `${name}: a step failed. Open Chopper for details.`};
}

async function poll() {
 const entries = [...tracked.entries()];
 if (!entries.length) { timer = null; return; }
 await Promise.all(entries.map(async ([id, projectName]) => {
  try {
   const res = await fetch(`/api/assist/pipeline/${id}`, {credentials: 'include'});
   if (!res.ok) return;
   const data = await res.json();
   if (!TERMINAL.has(data.status)) return;
   tracked.delete(id);
   if (desktopStatus() !== 'granted') return;
   const {title, body} = describe(data.status, data.projectName || projectName);
   try {
    const notification = new Notification(title, {body, tag: 'usopp-chopper-pipeline-' + id});
    notification.onclick = () => { window.focus(); window.dispatchEvent(new Event('usopp-open-chopper')); notification.close(); };
    setTimeout(() => notification.close(), 15000);
   } catch { /* desktop alerts unavailable; status remains visible in the chat card */ }
  } catch { /* network hiccup — retry on the next tick */ }
 }));
 timer = tracked.size ? window.setTimeout(poll, POLL_MS) : null;
}

/**
 * Watch a running Chopper task pipeline and fire a desktop notification the
 * moment it reaches a terminal status — independent of whether the chat card
 * that started it is still mounted (minimized/closed). A no-op opt-in: stays
 * silent until the user enables system alerts in Settings (the same
 * permission gate the WorkHub notification bell already uses). Safe to call
 * more than once for the same pipeline (e.g. chat start, then again after an
 * approved resume) — re-tracking an already-tracked id is a no-op, and a
 * pipeline that already finished is tracked again from scratch.
 */
export function trackPipelineCompletion(pipelineId: string, projectName = ''): void {
 if (!pipelineId || tracked.has(pipelineId)) return;
 tracked.set(pipelineId, projectName);
 if (timer == null) timer = window.setTimeout(poll, POLL_MS);
}
