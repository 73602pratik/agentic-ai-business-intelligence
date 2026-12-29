import assert from 'node:assert/strict';
import test, { type TestContext } from 'node:test';
import { ApiError, createConversationHistory, describeError, streamChat } from '../src/lib/api';
import { hasSavedAnswer, requestIdFor, turn } from '../src/lib/conversations';

const reply = {
  question: 'Revenue?',
  status: 'success',
  answer: '£250',
  selected_agent: 'sales',
  routing_reason: 'Revenue',
  conversation_id: 'thread',
  client_request_id: crypto.randomUUID(),
  message_id: 'answer',
} as const;

function stream(t: TestContext) {
  let writer!: ReadableStreamDefaultController<Uint8Array>;
  const cancel = t.mock.fn();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      writer = controller;
    },
    cancel,
  });
  const fetch = t.mock.method(
    globalThis,
    'fetch',
    async () =>
      new Response(body, {
        headers: { 'Content-Type': 'text/event-stream; charset=utf-8', 'X-Request-ID': '123' },
      }),
  );
  const controller = new AbortController();
  const stages: string[] = [];
  const result = streamChat(
    reply.question,
    'thread',
    reply.client_request_id,
    controller.signal,
    (stage) => stages.push(stage),
  );
  return { writer, result, fetch, stages, controller, cancel };
}

const encode = (text: string) => new TextEncoder().encode(text);

test('chat renders early progress and decodes split SSE frames and Unicode', async (t) => {
  const { fetch, writer, stages, result } = stream(t);
  const [url, options] = fetch.mock.calls[0].arguments;
  assert.equal(url, '/api/v1/chat/stream');
  assert.equal(options?.method, 'POST');
  assert.deepEqual(JSON.parse(String(options?.body)), {
    question: reply.question,
    conversation_id: 'thread',
    client_request_id: reply.client_request_id,
  });
  writer.enqueue(encode(': heartbeat\n\nevent: pro'));
  writer.enqueue(encode('gress\r\ndata: {"stage":"routing"}\r\n\r'));
  writer.enqueue(encode('\n'));
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(stages, ['routing']);
  const bytes = encode(
    'event: progress\ndata: {"stage":"querying"}\n\nevent: result\ndata: ' +
      JSON.stringify(reply) +
      '\n\n',
  );
  const split = bytes.indexOf(0xc2) + 1;
  writer.enqueue(bytes.slice(0, split));
  writer.enqueue(bytes.slice(split));
  writer.close();
  assert.deepEqual(await result, reply);
  assert.deepEqual(stages, ['routing', 'querying']);
});

test('stream errors use controlled messages, status and request ID', async (t) => {
  const { writer, result } = stream(t);
  writer.enqueue(
    encode('event: error\ndata: {"status":409,"code":"CONVERSATION_CONFLICT","message":"private"}\n\n'),
  );
  writer.close();
  await assert.rejects(result, (error: unknown) => {
    assert.ok(error instanceof ApiError);
    assert.equal(error.status, 409);
    assert.match(describeError(error), /conversation changed.*Reference 123/);
    assert.doesNotMatch(describeError(error), /private/);
    return true;
  });
});

test('a policy rejection explains the available data without exposing input', async (t) => {
  const { writer, result } = stream(t);
  writer.enqueue(
    encode('event: error\ndata: {"status":422,"code":"UNSUPPORTED_REQUEST","message":"private"}\n\n'),
  );
  writer.close();
  await assert.rejects(result, {
    status: 422,
    message: 'Ask a read-only question about retail sales, products or customers.',
  });
});

test('malformed or truncated responses never turn into successful answers', async (t) => {
  for (const payload of [
    'event: result\ndata: private\n\n',
    'event: result\ndata: {}\n\n',
    'event: result\ndata: ' +
      JSON.stringify({ ...reply, client_request_id: crypto.randomUUID() }) +
      '\n\n',
    'event: result\ndata: ' + JSON.stringify({ ...reply, conversation_id: 'other' }) + '\n\n',
    'event: result\ndata: ' + JSON.stringify({ ...reply, message_id: null }) + '\n\n',
    'event: progress\ndata: {"stage":"routing"}\n\n',
  ]) {
    const { writer, result } = stream(t);
    writer.enqueue(encode(payload));
    writer.close();
    await assert.rejects(result, {
      status: 502,
      requestId: '123',
      message: 'The chat connection was interrupted.',
    });
  }
});

test('only the same interrupted submission can recover its saved answer', () => {
  const { question, client_request_id: requestId } = reply;
  const interrupted = { question, requestId };
  assert.equal(requestIdFor(question, interrupted), requestId);
  assert.notEqual(requestIdFor(question + ' in 2010', interrupted), requestId);
  assert.notEqual(requestIdFor(question), requestIdFor(question));
  const messages = turn(question, reply, new Date().toISOString());
  assert.equal(messages[1].id, reply.message_id);
  assert.equal(hasSavedAnswer(messages, requestId), true);
  assert.equal(hasSavedAnswer(messages, crypto.randomUUID()), false);
  assert.equal(hasSavedAnswer([{ ...messages[1], response_payload: null }], requestId), false);
});

test('reopening waits for feedback on that conversation only', async (t) => {
  const vote = Promise.withResolvers<Response>();
  const history = createConversationHistory();
  const signal = new AbortController().signal;
  const fetch = t.mock.method(globalThis, 'fetch', async (url: unknown) =>
    String(url).endsWith('/feedback')
      ? vote.promise
      : Response.json({ messages: [{ id: 'answer', rating: 'up' }] }),
  );
  const save = history.rate('thread', 'answer', 'up');
  const reopened = history.messages('thread', signal);
  await history.messages('other', signal);
  assert.equal(fetch.mock.callCount(), 2);
  assert.equal(fetch.mock.calls[1].arguments[0], '/api/v1/conversations/other/messages?limit=100');
  vote.resolve(Response.json({ rating: 'up' }));
  await save;
  assert.equal((await reopened)[0].rating, 'up');
  assert.equal(fetch.mock.callCount(), 3);
});

test('a rating saved while checking history cannot be replaced by an older response', async (t) => {
  const initial = Promise.withResolvers<Response>();
  const history = createConversationHistory();
  let reads = 0;
  t.mock.method(globalThis, 'fetch', async (url: unknown) => {
    if (String(url).endsWith('/feedback')) return Response.json({ rating: null });
    if (++reads === 1) return initial.promise;
    return Response.json({ messages: [{ id: 'answer', rating: null }] });
  });
  const reopened = history.messages('thread', new AbortController().signal);
  await history.rate('thread', 'answer', null);
  initial.resolve(Response.json({ messages: [{ id: 'answer', rating: 'up' }] }));
  assert.equal((await reopened)[0].rating, null);
  assert.equal(reads, 2);
});

test('stopping an open response cancels the reader and preserves AbortError', async (t) => {
  const { writer, result, controller, cancel, stages } = stream(t);
  writer.enqueue(encode('event: progress\ndata: {"stage":"querying"}\n\n'));
  await new Promise((resolve) => setImmediate(resolve));
  controller.abort();
  await assert.rejects(result, { name: 'AbortError' });
  assert.deepEqual(stages, ['querying']);
  assert.equal(cancel.mock.callCount(), 1);
});

test('the timeout also applies after headers arrive', async (t) => {
  const timeout = new AbortController();
  t.mock.method(AbortSignal, 'timeout', () => timeout.signal);
  const { result, cancel } = stream(t);
  await new Promise((resolve) => setImmediate(resolve));
  timeout.abort();
  await assert.rejects(result, { status: 504, requestId: '123' });
  assert.equal(cancel.mock.callCount(), 1);
});
