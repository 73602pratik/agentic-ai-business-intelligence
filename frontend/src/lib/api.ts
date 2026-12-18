export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public requestId: string | null,
  ) {
    super(message);
  }
}

export async function request<T>(url: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(url, {
    cache: 'no-store',
    ...options,
    headers: options.body ? { 'Content-Type': 'application/json' } : undefined,
  });
  const data = await response.json().catch(() => null);
  if (!response.ok || data == null) {
    if (response.status === 401 && url.startsWith('/api/v1/')) {
      window.dispatchEvent(new Event('session-expired'));
    }
    throw new ApiError(
      data?.detail?.message || 'Could not load your data. Please try again.',
      response.status,
      response.headers.get('x-request-id'),
    );
  }
  return data as T;
}
export function describeError(error: unknown) {
  if (error instanceof ApiError) {
    return error.message + (error.requestId ? ` Reference ${error.requestId}` : '');
  }
  return 'Could not reach the workspace. Check your connection and try again.';
}
