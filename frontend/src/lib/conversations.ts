import type { ChatResponse, Conversation, Message } from './types';
import { sampleAnswer } from './sample';

export const examples = [
  ['Monthly revenue trends', 'Show monthly net revenue from January to November 2011.'],
  ['Top performing products', 'Show the top five products by net revenue in 2011.'],
  ['Revenue by country', 'Which five countries generated the most revenue in 2011?'],
  ['Customer overview', 'Show monthly unique customers in 2010.'],
  ['Sales forecast', 'Forecast net revenue for the next three months.'],
  ['Average order value', 'Show monthly average order value in 2010.'],
  ['Orders by quarter', 'Show total orders by quarter in 2011.'],
];

export type Thread = Conversation & { messages: Message[] };

export function turn(question: string, response: ChatResponse, at: string): Message[] {
  return [
    { id: crypto.randomUUID(), role: 'user', content: question, created_at: at },
    {
      id: crypto.randomUUID(),
      role: 'assistant',
      content: response.answer,
      created_at: at,
      response_payload: response,
    },
  ];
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

export function suggestions(response?: ChatResponse | null) {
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
