interface SwitchProps {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string;
  description?: string;
  disabled?: boolean;
  pending?: boolean;
  id: string;
}

/** Accessible switch row. `checked` must reflect confirmed state; `pending` shows an in-flight change. */
export function Switch({ checked, onChange, label, description, disabled = false, pending = false, id }: SwitchProps) {
  const labelId = `${id}-label`;
  const descId = description ? `${id}-desc` : undefined;
  return (
    <div className="flex items-center justify-between gap-3 py-1.5">
      <div className="min-w-0">
        <span id={labelId} className="block font-mono text-xs text-ink">
          {label}
        </span>
        {description ? (
          <span id={descId} className="block text-2xs text-muted">
            {description}
          </span>
        ) : null}
      </div>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        aria-labelledby={labelId}
        aria-describedby={descId}
        aria-busy={pending || undefined}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={`relative inline-flex h-[18px] w-8 shrink-0 items-center rounded-full border transition-colors duration-100 disabled:opacity-50 ${
          checked ? 'border-block bg-block' : 'border-line-strong bg-sunken'
        } ${pending ? 'animate-pulse-soft' : ''}`}
      >
        <span
          aria-hidden="true"
          className={`inline-block h-3 w-3 rounded-full bg-white shadow-[0_0_0_1px_rgba(14,23,38,0.12)] transition-transform duration-100 ${
            checked ? 'translate-x-[15px]' : 'translate-x-[2px]'
          }`}
        />
      </button>
    </div>
  );
}
