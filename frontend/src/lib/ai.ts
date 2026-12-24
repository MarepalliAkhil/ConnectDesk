/**
 * The assistant: status, consent, streaming chat and confirmation cards.
 * The server decides everything (role, tools, limits); this file only talks to it.
 */
import { ApiError, csrfToken, ensureCsrf, getCurrentOrg, refreshSession, tellOrgChanged } from './api';

export interface AiConsent {
  accepted: boolean;
  version: string;
  accepted_at: string | null;
  notice: string;
}

export interface AiStatus {
  available: boolean;
  consent: AiConsent;
}

export interface AiProposal {
  id: string;
  tool: string;
  summary: string;
  status: 'pending' | 'done' | 'cancelled' | 'expired' | 'failed';
  expires_at: string;
  result: { summary?: string } | null;
}

/** What the assistant answers without a model: the pages that match. */
export interface BasicReply {
  answer: string;
  links: { label: string; link: string }[];
}

export type AiEvent =
  | { type: 'meta'; agent: string; ai: boolean }
  | { type: 'text'; delta: string }
  | { type: 'proposal'; proposal: AiProposal }
  | { type: 'done'; answer: string; agent: string; outcome: string; ai_generated: boolean; proposals?: AiProposal[] }
  | { type: 'basic'; reason: string; reply: BasicReply };

export interface AiSettings {
  enabled: boolean;
  agents: Record<string, boolean>;
  per_user_daily_requests: number;
  org_daily_requests: number;
  monthly_budget: string;
  currency: string;
  timeout_seconds: number;
  retries: number;
  breaker_failures: number;
  breaker_cooldown_seconds: number;
  max_tool_calls: number;
  max_output_tokens: number;
  memory_turns: number;
  provider: string;
  chat_model: string;
  provider_key: 'set' | 'missing';
  budget_shutoff_month: string;
  updated_at: string | null;
}

export interface AiUsage {
  days: number;
  turns: number;
  by_outcome: Record<string, number>;
  input_tokens: number;
  output_tokens: number;
  month_spend: string;
  breaker_open: boolean;
  recent: { id: string; at: string; role: string; agent: string; outcome: string; tools: string[]; latency_ms: number }[];
}

function parseEvents(chunk: string): AiEvent[] {
  return chunk
    .split('\n')
    .filter((line) => line.startsWith('data: '))
    .map((line) => JSON.parse(line.slice(6)) as AiEvent);
}

/**
 * Send one question and read the answer as it streams. Resolves 'consent' when the person has not
 * accepted the AI notice yet (HTTP 428), otherwise 'ok' after the last event.
 */
export async function streamChat(message: string, onEvent: (event: AiEvent) => void, retry = true): Promise<'ok' | 'consent'> {
  await ensureCsrf();
  const response = await fetch('/api/ai/chat', {
    method: 'POST',
    credentials: 'same-origin',
    headers: { Accept: 'text/event-stream', 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken(), 'X-Org': getCurrentOrg() },
    body: JSON.stringify({ message }),
  });
  if (response.status === 401 && retry && (await refreshSession())) return streamChat(message, onEvent, false);
  if (response.status === 428) return 'consent';
  if (!response.ok) {
    let data: unknown = null;
    try {
      data = JSON.parse(await response.text());
    } catch {
      data = null;
    }
    if (response.status === 409) tellOrgChanged();
    throw new ApiError(response.status, data);
  }
  const reader = response.body?.getReader();
  if (!reader) {
    // No streaming support: the whole answer at once.
    for (const part of (await response.text()).split('\n\n')) parseEvents(part).forEach(onEvent);
    return 'ok';
  }
  const decoder = new TextDecoder();
  let buffer = '';
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let cut = buffer.indexOf('\n\n');
    while (cut >= 0) {
      parseEvents(buffer.slice(0, cut)).forEach(onEvent);
      buffer = buffer.slice(cut + 2);
      cut = buffer.indexOf('\n\n');
    }
  }
  if (buffer.trim()) parseEvents(buffer).forEach(onEvent);
  return 'ok';
}
