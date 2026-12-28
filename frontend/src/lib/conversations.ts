import type { ChatResponse, Conversation, Message } from './types';
import { sampleAnswer } from './sample';

const customerSegments = ['Customer segments', 'Show RFM segments in 2011.'];

export const examples = [
  ['Monthly revenue trends', 'Show monthly net revenue from January to November 2011.'],
  ['Top performing products', 'Show the top five products by net revenue in 2011.'],
  ['Revenue by country', 'Which five countries generated the most revenue in 2011?'],
  ['Customer overview', 'Show monthly unique customers in 2010.'],
  ['Sales forecast', 'Forecast net revenue for the next three months.'],
  ['Average order value', 'Show monthly average order value in 2010.'],
  ['Orders by quarter', 'Show total orders by quarter in 2011.'],
  customerSegments,
];

export const welcomeExamples = [examples[0], examples[1], customerSegments, examples[4]];

export type Thread = Conversation & { messages: Message[] };

export function turn(question: string, response: ChatResponse, at: string): Message[] {
  return [
    { id: crypto.randomUUID(), role: 'user', content: question, created_at: at },
    {
      id: response.message_id ?? crypto.randomUUID(),
      localOnly: !response.message_id,
      role: 'assistant',
      content: response.answer,
      created_at: at,
      response_payload: response,
    },
  ];
}

export function requestIdFor(question: string, interrupted?: { question: string; requestId: string }) {
  return interrupted?.question === question ? interrupted.requestId : crypto.randomUUID();
}

/** Another tab can ask the same question. Only the original request resolves an interruption. */
export function hasSavedAnswer(messages: Message[], requestId: string) {
  return messages.some(
    (item) => item.role === 'assistant' && item.response_payload?.client_request_id === requestId,
  );
}

export async function initialDemo(): Promise<Thread[]> {
  const now = Date.now();
  return Promise.all(
    examples.map(async ([title, question], i) => {
      const time = new Date(now - (i === 0 ? 0 : i * 20 * 3600 * 1000)).toISOString();
      const response = await sampleAnswer(question);
      return {
        id: 'example-' + i,
        title,
        created_at: time,
        updated_at: time,
        messages: turn(question, response, time),
      };
    }),
  );
}

export function readLocal<T>(key: string, fallback: T): T {
  try {
    const data = localStorage.getItem('meridian:' + key);
    return data ? JSON.parse(data) : fallback;
  } catch {
    return fallback;
  }
}

export function writeLocal(key: string, value: unknown) {
  try {
    localStorage.setItem('meridian:' + key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}

function generalQuestions(response?: ChatResponse | null) {
  if (!response || response.status !== 'success') return [examples[0][1], examples[1][1]];
  if (response.forecast) return ['Show monthly gross sales in 2011', 'Show revenue by country'];
  if (response.analytics?.dimensions.includes('country'))
    return ['Show the top 5 products', 'Show monthly net revenue in 2011'];
  if (response.analytics?.dimensions.includes('product'))
    return ['Break it down by country', 'Show monthly net revenue in 2011'];
  if (response.analytics && !['net_revenue', 'gross_sales'].includes(response.analytics.metric_id)) {
    return [
      'Show monthly net revenue in 2010',
      'Show top 5 products by revenue in 2011',
      'Forecast net revenue for 3 months',
    ];
  }
  return ['Break it down by country', 'Show the top 5 products', 'Forecast the next 3 months'];
}

export function suggestions(response?: ChatResponse | null) {
  if (response?.status !== 'success' || response.selected_agent !== 'customer' || !response.analytics)
    return generalQuestions(response).map((question) => ({ question, label: question }));

  const { dimensions, metric_id, start_date } = response.analytics;
  const year = start_date.startsWith('2010') ? '2010' : '2011';
  const prompts = [];
  if (!dimensions.includes('rfm_segment'))
    prompts.push({ label: `RFM segments · ${year}`, question: `Show RFM segments in ${year}` });
  if (metric_id !== 'repeat_customer_rate')
    prompts.push({
      label: `Repeat purchase rate · ${year}`,
      question: `Show repeat customer rate in ${year}`,
    });
  if (metric_id !== 'customer_retention_rate')
    prompts.push({
      label: 'Retention · Jan–Nov 2011',
      question: 'Show customer retention rate from January to November 2011',
    });
  if (!dimensions.includes('customer'))
    prompts.push({
      label: `Top 5 customers by net revenue · ${year}`,
      question: `Show the top five customers by net revenue in ${year}`,
    });
  return prompts.slice(0, 3);
}
