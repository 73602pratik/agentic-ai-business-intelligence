import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { Check, Copy, X } from 'lucide-react';

export function Logo({ size = 30 }: { size?: number }) {
  return (
    <svg viewBox="0 0 36 36" width={size} height={size} aria-hidden="true">
      <path fill="#345eee" d="M1 30V13l8-6v23z" />
      <path fill="#7495ff" d="M13 30V17l8-6v19z" />
      <path fill="#345eee" d="M25 30V8l8-6v28z" />
    </svg>
  );
}

export function Spark({ size = 23 }: { size?: number }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 28 28" fill="currentColor">
      <path d="M12.4 3.6c.25-1.1 1.68-1.1 1.94 0 1.48 6.36 3.48 8.45 9.76 10 .99.25.99 1.57 0 1.88-6.28 1.55-8.28 3.62-9.76 9.98-.26 1.11-1.69 1.11-1.94 0-1.5-6.36-3.49-8.43-9.74-9.98-1.04-.31-1.04-1.63 0-1.88 6.25-1.55 8.24-3.64 9.74-10Z" />
      <path d="m23 1 1.45 3.55L28 6l-3.55 1.45L23 11l-1.45-3.55L18 6l3.55-1.45Z" />
    </svg>
  );
}

export function Modal({
  title,
  children,
  onClose,
  wide = false,
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      className={wide ? 'modal wide' : 'modal'}
      ref={ref}
      aria-labelledby={id}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="modal-inner">
        <div className="mb-5 flex items-center justify-between gap-4">
          <h2 className="text-xl font-semibold tracking-tight" id={id}>
            {title}
          </h2>
          <button className="icon-btn" aria-label="Close" onClick={onClose}>
            <X size={18} />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

export function CopyButton({ text, label = 'Copy answer' }: { text: string; label?: string }) {
  const [state, set] = useState('');
  useEffect(() => {
    if (state) {
      const timer = setTimeout(() => set(''), 2100);
      return () => clearTimeout(timer);
    }
  }, [state]);
  return (
    <button
      className="icon-btn relative"
      title={label}
      aria-label={label}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          set('Copied');
        } catch {
          set('Clipboard unavailable');
        }
      }}
    >
      {state === 'Copied' ? <Check size={16} /> : <Copy size={16} />}
      {state && (
        <span className="hint" role="status">
          {state}
        </span>
      )}
    </button>
  );
}

export function Highlight({ text }: { text: string }) {
  return (
    <>
      {text.split(/(\*\*[^*]+\*\*|£[\d,.]+[MK]?|\b\d+[.\d]*%)/g).map((part, i) =>
        i % 2 ? (
          <strong key={i} className="font-semibold">
            {part.replaceAll('**', '')}
          </strong>
        ) : (
          part
        ),
      )}
    </>
  );
}
