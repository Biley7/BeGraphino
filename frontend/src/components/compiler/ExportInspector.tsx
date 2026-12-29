import { useEffect, useState } from 'react';
import { Download } from 'lucide-react';
import { api, describeError, isAbortError } from '../../lib/api';
import { downloadText, safeFilename } from '../../lib/download';
import { prettyJson, shortNodeId } from '../../lib/format';
import type { ExportBundleResponse } from '../../types/api';
import { useWorkflowRegistry } from '../../state/contexts';
import { Button } from '../ui/Button';
import { CodeView } from '../ui/CodeView';
import { CopyButton } from '../ui/CopyButton';
import { Drawer } from '../ui/Drawer';
import { EmptyState, Notice } from '../ui/Notice';
import { Tabs } from '../ui/Tabs';

type Tab = 'python' | 'card' | 'spec';

interface ExportInspectorProps {
  open: boolean;
  onClose: () => void;
  sessionId: string;
  nodeId: string;
}

type LoadState = { key: string; phase: 'loading' } | { key: string; phase: 'ready'; bundle: ExportBundleResponse } | { key: string; phase: 'error'; error: unknown };

/** `GET /api/compile/{session_id}/export?node_id=` rendered verbatim (Python, AgentCard, IR). */
export default function ExportInspector({ open, onClose, sessionId, nodeId }: ExportInspectorProps) {
  const key = `${sessionId}|${nodeId}`;
  const [tab, setTab] = useState<Tab>('python');
  const [state, setState] = useState<LoadState>({ key, phase: 'loading' });
  const [nonce, setNonce] = useState(0);
  const { registerSpec } = useWorkflowRegistry();

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    api
      .compileExport(sessionId, nodeId, controller.signal)
      .then((bundle) => {
        setState({ key, phase: 'ready', bundle });
        registerSpec(bundle.workflow_spec);
      })
      .catch((error: unknown) => {
        if (!isAbortError(error)) setState({ key, phase: 'error', error });
      });
    return () => controller.abort();
  }, [open, sessionId, nodeId, key, nonce, registerSpec]);

  const current: LoadState = state.key === key ? state : { key, phase: 'loading' };
  const bundle = current.phase === 'ready' ? current.bundle : null;
  const base = safeFilename(`${bundle?.workflow_spec.workflow_id ?? 'workflow'}_${shortNodeId(nodeId)}`);
  const cardJson = bundle ? prettyJson(bundle.agent_card) : '';
  const specJson = bundle ? prettyJson(bundle.workflow_spec) : '';

  const views: Record<Tab, { text: string; file: string; mime: string; lang: 'python' | 'json'; label: string }> = {
    python: { text: bundle?.python_source ?? '', file: `${base}.py`, mime: 'text/x-python', lang: 'python', label: 'python_source' },
    card: { text: cardJson, file: `${base}_agent_card.json`, mime: 'application/json', lang: 'json', label: 'agent_card' },
    spec: { text: specJson, file: `${base}_workflow_spec.json`, mime: 'application/json', lang: 'json', label: 'workflow_spec' },
  };
  const view = views[tab];

  return (
    <Drawer
      open={open}
      onClose={onClose}
      title="Compiled code & A2A card"
      subtitle={
        <span className="font-mono">
          GET /api/compile/{'{session_id}'}/export · node {shortNodeId(nodeId)}
        </span>
      }
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4">
        <Tabs<Tab>
          idPrefix="export"
          label="Export bundle"
          value={tab}
          onChange={setTab}
          items={[
            { id: 'python', label: 'python_source' },
            { id: 'card', label: 'agent_card' },
            { id: 'spec', label: 'workflow_spec' },
          ]}
        />
        <div className="flex items-center gap-1.5 py-1">
          <CopyButton text={view.text} disabled={!bundle || !view.text} />
          <Button
            size="sm"
            disabled={!bundle || !view.text}
            onClick={() => downloadText(view.file, view.text, view.mime)}
            icon={<Download className="h-3.5 w-3.5" aria-hidden="true" />}
          >
            Download
          </Button>
        </div>
      </div>
      <div role="tabpanel" id={`export-panel-${tab}`} aria-labelledby={`export-tab-${tab}`} className="p-4">
        {current.phase === 'loading' ? (
          <EmptyState title="Transpiling workflow on the backend…" />
        ) : current.phase === 'error' ? (
          <Notice
            tone="block"
            role="alert"
            title="Export unavailable"
            action={
              <Button size="sm" onClick={() => setNonce((n) => n + 1)}>
                Retry
              </Button>
            }
          >
            {describeError(current.error)}
          </Notice>
        ) : !view.text ? (
          <EmptyState title={`${view.label} is empty in the export bundle.`} />
        ) : (
          <>
            <p className="pb-2 font-mono text-2xs text-muted">
              {view.file} · {view.text.split('\n').length} lines · {new Blob([view.text]).size.toLocaleString('en-US')} bytes
            </p>
            <CodeView code={view.text} language={view.lang} label={view.label} />
          </>
        )}
      </div>
    </Drawer>
  );
}
