import { useEffect, useState } from 'react';
import { Check, Copy } from 'lucide-react';
import { copyText } from '../../lib/download';
import { Button } from './Button';

interface CopyButtonProps {
  text: string;
  label?: string;
  iconOnly?: boolean;
  disabled?: boolean;
}

export function CopyButton({ text, label = 'Copy', iconOnly = false, disabled = false }: CopyButtonProps) {
  const [state, setState] = useState<'idle' | 'copied' | 'failed'>('idle');

  useEffect(() => {
    if (state === 'idle') return;
    const timer = window.setTimeout(() => setState('idle'), 1600);
    return () => window.clearTimeout(timer);
  }, [state]);

  const onClick = async () => {
    setState((await copyText(text)) ? 'copied' : 'failed');
  };

  const text_ = state === 'copied' ? 'Copied' : state === 'failed' ? 'Copy failed' : label;
  const icon = state === 'copied' ? <Check className="h-3.5 w-3.5 text-pass" aria-hidden="true" /> : <Copy className="h-3.5 w-3.5" aria-hidden="true" />;

  if (iconOnly) {
    return (
      <button
        type="button"
        onClick={onClick}
        disabled={disabled}
        aria-label={`${label}${state === 'copied' ? ' (copied)' : ''}`}
        title={text_}
        className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-xs text-faint hover:bg-subtle hover:text-ink disabled:opacity-40"
      >
        {icon}
      </button>
    );
  }
  return (
    <Button size="sm" variant="secondary" onClick={onClick} disabled={disabled} icon={icon} aria-live="polite">
      {text_}
    </Button>
  );
}
