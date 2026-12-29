import { useEffect, useId, useRef, useState } from 'react';
import { Eye, EyeOff, KeyRound } from 'lucide-react';
import { API_BASE_URL } from '../../lib/api';
import { useConfig, useHealth } from '../../state/contexts';
import { Button } from '../ui/Button';
import { StatusTag } from '../ui/StatusTag';

/** BYOK + request options. The key lives in React state only and is cleared on reload. */
export function ApiConfigPopover() {
  const [open, setOpen] = useState(false);
  const [reveal, setReveal] = useState(false);
  const { apiKey, setApiKey, clearApiKey, bypassCache, setBypassCache } = useConfig();
  const { health, status } = useHealth();
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelId = useId();
  const keyId = useId();

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: PointerEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    document.addEventListener('pointerdown', onPointer);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('pointerdown', onPointer);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const close = () => {
    setOpen(false);
    setReveal(false);
  };

  return (
    <div ref={rootRef} className="relative">
      <Button
        ref={triggerRef}
        size="sm"
        variant={open ? 'secondary' : 'ghost'}
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => (open ? close() : setOpen(true))}
        icon={<KeyRound className="h-3.5 w-3.5" aria-hidden="true" />}
      >
        Config
        {apiKey ? <span className="ml-0.5 font-mono text-2xs text-pass">BYOK</span> : null}
        {bypassCache ? <span className="font-mono text-2xs text-warn">NO-CACHE</span> : null}
      </Button>
      {open ? (
        <div
          id={panelId}
          role="dialog"
          aria-label="API configuration"
          className="absolute top-full right-0 z-40 mt-1.5 w-[360px] border border-line-strong bg-surface shadow-[0_12px_32px_-12px_rgba(14,23,38,0.28)]"
        >
          <div className="border-b border-line px-3 py-2.5">
            <label htmlFor={keyId} className="label-caps">
              Gemini API key (optional)
            </label>
            <div className="mt-1.5 flex gap-1.5">
              <input
                id={keyId}
                type={reveal ? 'text' : 'password'}
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value.trim())}
                autoComplete="off"
                spellCheck={false}
                placeholder="Uses the server key when empty"
                className="field font-mono"
                name="byok-session-only"
                data-lpignore="true"
                data-1p-ignore="true"
              />
              <Button
                size="md"
                variant="secondary"
                onClick={() => setReveal((r) => !r)}
                disabled={!apiKey}
                aria-label={reveal ? 'Hide key' : 'Show key'}
                icon={reveal ? <EyeOff className="h-3.5 w-3.5" aria-hidden="true" /> : <Eye className="h-3.5 w-3.5" aria-hidden="true" />}
              />
              <Button size="md" variant="secondary" onClick={clearApiKey} disabled={!apiKey}>
                Clear
              </Button>
            </div>
            <p className="mt-1.5 text-2xs text-muted">
              Sent as <code className="font-mono">X-Gemini-Api-Key</code> on compile start and run execute only. Held in memory; never
              stored, logged or placed in a URL. Reloading the page discards it.
            </p>
          </div>

          <div className="border-b border-line px-3 py-2.5">
            <label className="flex items-start gap-2 text-xs text-ink">
              <input
                type="checkbox"
                checked={bypassCache}
                onChange={(e) => setBypassCache(e.target.checked)}
                className="mt-0.5 accent-ink"
              />
              <span>
                <span className="font-mono">bypass_cache</span>
                <span className="block text-2xs text-muted">Skip the server prompt-hash cache for compile and run requests.</span>
              </span>
            </label>
          </div>

          <div className="px-3 py-2.5">
            <div className="flex items-center justify-between">
              <span className="label-caps">Server model cascade</span>
              {status === 'offline' ? <StatusTag tone="block" label="Offline" plain /> : null}
            </div>
            {health ? (
              <div className="mt-1.5 space-y-2">
                {Object.entries(health.models).map(([tier, models]) => (
                  <div key={tier}>
                    <div className="flex items-baseline justify-between">
                      <span className={`font-mono text-2xs font-semibold uppercase ${tier === 'titan' ? 'text-titan' : 'text-mimas'}`}>{tier}</span>
                      <span className="num text-2xs text-muted">{health.rpm[tier] ?? '—'} RPM</span>
                    </div>
                    <ol className="mt-0.5 space-y-px">
                      {models.map((m, i) => (
                        <li key={m} className="flex gap-2 font-mono text-xs">
                          <span className="w-3 text-right text-faint">{i + 1}</span>
                          <span className={i === 0 ? 'text-ink' : 'text-ink-2'}>{m}</span>
                        </li>
                      ))}
                    </ol>
                  </div>
                ))}
                <dl className="grid grid-cols-2 gap-x-3 gap-y-0.5 border-t border-line pt-2 text-2xs">
                  <dt className="text-muted">Server key</dt>
                  <dd className="font-mono text-ink">{health.api_key_configured ? 'configured' : 'not configured'}</dd>
                  <dt className="text-muted">Server cache</dt>
                  <dd className="font-mono text-ink">{health.cache_enabled ? 'enabled' : 'disabled'}</dd>
                  <dt className="text-muted">Base URL</dt>
                  <dd className="truncate font-mono text-ink" title={API_BASE_URL}>
                    {API_BASE_URL}
                  </dd>
                </dl>
              </div>
            ) : (
              <p className="mt-1.5 text-xs text-muted">Cascade is read from /api/health once the backend responds.</p>
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}
