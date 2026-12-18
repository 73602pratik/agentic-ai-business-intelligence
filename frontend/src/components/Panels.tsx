import { useEffect, useState } from 'react';
import { request, describeError } from '@/lib/api';
import type { Session } from '@/lib/types';
import { Modal } from './UI';

export function Account({
  session,
  close,
  change,
}: {
  session: Session;
  close: () => void;
  change: (session: Session) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(values: FormData) {
    setError('');
    setBusy(true);
    try {
      const data = await request<Session>(
        '/api/session',
        session.user
          ? { method: 'DELETE' }
          : {
              method: 'POST',
              body: JSON.stringify(Object.fromEntries(values)),
            },
      );
      change(data);
    } catch (e) {
      setError(describeError(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={session.user ? 'Live workspace' : 'Connect to your workspace'} onClose={close}>
      <form
        className="account stack"
        onSubmit={(e) => {
          e.preventDefault();
          void submit(new FormData(e.currentTarget));
        }}
      >
        {session.user ? (
          <p>
            Signed in as <b>{session.user}</b>. Sign out to return to the demo workspace.
          </p>
        ) : (
          <>
            <p>
              You’re in demo mode. Questions use local retail aggregates and a limited set of queries.
              Demo conversations stay in this browser.
            </p>
            {session.configured ? (
              <>
                <p>Sign in to ask your FastAPI assistant and open your saved conversation history.</p>
                <label>
                  Username
                  <input
                    required
                    name="username"
                    autoComplete="username"
                    placeholder="user_a or user_b"
                  />
                </label>
                <label>
                  Password
                  <input required name="password" type="password" autoComplete="current-password" />
                </label>
              </>
            ) : (
              <p>
                To enable live sign-in, configure the server credentials in{' '}
                <code>frontend/.env.local</code> and restart Next.js. See the frontend README for setup.
              </p>
            )}
          </>
        )}
        {!!error && (
          <p className="error-text" role="alert">
            {error}
          </p>
        )}
        {session.configured && (
          <button className="primary" disabled={busy}>
            {busy ? 'Please wait…' : session.user ? 'Sign out' : 'Sign in'}
          </button>
        )}
      </form>
    </Modal>
  );
}

export function Source({ live, close }: { live: boolean; close: () => void }) {
  const [health, status] = useState('Checking…');
  useEffect(() => {
    if (!live) return;
    const c = new AbortController();
    request<{ status: string }>('/api/v1/health', { signal: c.signal })
      .then((response) => status(response.status))
      .catch(() => {
        if (!c.signal.aborted) status('Unavailable');
      });
    return () => c.abort();
  }, [live]);
  return (
    <Modal title="Online Retail II" onClose={close}>
      <div className="stack">
        <p>
          UK online retail transactions from <b>1 December 2009 to 9 December 2011</b>. December 2011 is
          incomplete. Amounts are in British pounds.
        </p>
        <p>
          {live
            ? 'FastAPI connection · ' + health
            : 'Demo mode uses local aggregates. It supports a selection of questions about sales, customers, products, countries and forecasts. Queries do not reach the warehouse.'}
        </p>
        <p>
          Net revenue is gross sales less eligible cancellation credits. Unique customer counts exclude
          unknown customers.
        </p>
        <p className="fine">
          <a href="https://doi.org/10.24432/C5CG6D" target="_blank" rel="noreferrer">
            Online Retail II
          </a>{' '}
          by Daqing Chen, UCI Machine Learning Repository. Aggregated for this workspace under{' '}
          <a href="https://creativecommons.org/licenses/by/4.0/" rel="noreferrer" target="_blank">
            CC BY 4.0
          </a>
          .
        </p>
      </div>
    </Modal>
  );
}

export function Help({ close }: { close: () => void }) {
  return (
    <Modal title="Help & shortcuts" onClose={close}>
      <div className="stack">
        <p>
          Start with a metric and a period, for example “Show monthly net revenue in 2010.” Follow up in
          the same chat to refine the result.
        </p>
        <p>
          Use the tabs above each result to see the table or SQL. Select the agent name for query
          details, or open Key insights for findings and recommendations.
        </p>
        <dl className="info-list">
          <dt>Search chats</dt>
          <dd>
            <kbd>Ctrl / ⌘ K</kbd>
          </dd>
          <dt>New chat</dt>
          <dd>
            <kbd>Ctrl / ⌘ Shift O</kbd>
          </dd>
          <dt>Send a question</dt>
          <dd>
            <kbd>Enter</kbd>
          </dd>
          <dt>New line</dt>
          <dd>
            <kbd>Shift Enter</kbd>
          </dd>
          <dt>Close a dialog</dt>
          <dd>
            <kbd>Esc</kbd>
          </dd>
        </dl>
      </div>
    </Modal>
  );
}
