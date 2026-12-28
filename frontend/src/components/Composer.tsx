import { forwardRef, useState } from 'react';
import { ArrowUp, ChevronDown, Database, Square } from 'lucide-react';

interface Props {
  followup: boolean;
  pending: boolean;
  disabled: boolean;
  initialQuestion: string;
  onSend: (value: string) => void;
  onData: () => void;
  onStop: () => void;
}

export const Composer = forwardRef<HTMLTextAreaElement, Props>(function Composer(
  { followup, pending, disabled, initialQuestion, onSend, onData, onStop },
  ref,
) {
  const [question, setQuestion] = useState(initialQuestion);
  function send() {
    if (!question.trim() || pending || disabled) return;
    onSend(question.trim());
    setQuestion('');
  }
  return (
    <div className="compose-wrap">
      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          send();
        }}
      >
        <textarea
          ref={ref}
          rows={1}
          value={question}
          maxLength={2000}
          disabled={disabled}
          aria-label="Ask a question"
          placeholder={followup ? 'Ask a follow-up question…' : 'Ask a question about your data…'}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              send();
            }
          }}
        />
        <div className="flex items-center justify-between gap-2">
          <button type="button" onClick={onData} className="source-button" title="Dataset details">
            <Database size={15} />
            Online Retail II
            <ChevronDown size={14} />
          </button>
          <div className="flex items-center gap-3">
            {question.length > 1800 && <span className="fine">{question.length}/2000</span>}
            {pending ? (
              <button
                type="button"
                className="send"
                onClick={onStop}
                title="Stop waiting"
                aria-label="Stop waiting"
              >
                <Square size={14} fill="currentColor" />
              </button>
            ) : (
              <button
                type="submit"
                className="send"
                aria-label="Send question"
                disabled={!question.trim() || disabled}
              >
                <ArrowUp size={21} strokeWidth={2.3} />
              </button>
            )}
          </div>
        </div>
      </form>
      <p className="disclaimer">Meridian can make mistakes. Verify important results.</p>
    </div>
  );
});
