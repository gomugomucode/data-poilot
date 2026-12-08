import { API_BASE_URL, ApiError, request } from './client';
import type { ChatResponse, DiscoveryResponse, FindingFeedbackResponse, HealthResponse } from './types';

export async function discoverPatterns(
  datasetId: string,
  maxFindings: number = 5
): Promise<DiscoveryResponse> {
  return request<DiscoveryResponse>('/api/v1/discovery', {
    method: 'POST',
    body: JSON.stringify({
      dataset_id: datasetId,
      max_findings: maxFindings,
    }),
  });
}

export async function discoverPatternsStream(
  datasetId: string,
  maxFindings: number = 8,
  onStage?: (stage: string, detail?: string) => void,
  onPartial?: (partial: DiscoveryResponse) => void
): Promise<DiscoveryResponse> {
  const endpoint = '/api/v1/discovery/stream';
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${endpoint}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
      },
      body: JSON.stringify({
        dataset_id: datasetId,
        max_findings: maxFindings,
      }),
    });
  } catch {
    return discoverPatterns(datasetId, maxFindings);
  }

  if (!response.ok || !response.body) {
    if (response.status === 404 || response.status === 405) {
      return discoverPatterns(datasetId, maxFindings);
    }
    let msg = `Discovery failed with status ${response.status}`;
    try {
      const errJson = await response.json();
      if (typeof errJson?.detail === 'string') msg = errJson.detail;
    } catch {
      // ignore parse failure
    }
    throw new ApiError(msg, response.status);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let finalReport: DiscoveryResponse | null = null;

  const processEventBlock = (block: string) => {
    const lines = block.split(/\r?\n/);
    let eventName = 'message';
    const dataLines: string[] = [];
    for (const line of lines) {
      if (line.startsWith('event:')) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (dataLines.length === 0) return;
    const rawData = dataLines.join('\n');
    const parsed = JSON.parse(rawData);
    if (eventName === 'stage' && onStage) {
      onStage(parsed.stage, parsed.detail);
    } else if (eventName === 'partial' && onPartial) {
      onPartial(parsed as DiscoveryResponse);
    } else if (eventName === 'complete') {
      finalReport = parsed as DiscoveryResponse;
    } else if (eventName === 'error') {
      throw new ApiError(parsed.detail || 'Discovery error', 500);
    }
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split(/\r?\n\r?\n/);
    buffer = parts.pop() || '';
    for (const part of parts) {
      if (part.trim()) processEventBlock(part);
    }
  }
  if (buffer.trim()) {
    processEventBlock(buffer);
  }

  if (!finalReport) {
    return discoverPatterns(datasetId, maxFindings);
  }
  return finalReport;
}

export async function investigateFinding(
  datasetId: string,
  question: string
): Promise<ChatResponse> {
  return request<ChatResponse>(`/api/v1/datasets/${encodeURIComponent(datasetId)}/chat`, {
    method: 'POST',
    body: JSON.stringify({ question }),
  });
}

export async function submitFindingFeedback(payload: {
  finding_id: string;
  finding_type: string;
  columns: string[];
  vote: 'up' | 'down' | 'clear';
  previous_vote?: 'up' | 'down' | null;
}): Promise<FindingFeedbackResponse> {
  return request<FindingFeedbackResponse>('/api/v1/findings/feedback', {
    method: 'POST',
    body: JSON.stringify({
      ...payload,
      previous_vote: payload.previous_vote ?? undefined,
    }),
  });
}

export async function checkHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return request<HealthResponse>('/health', {
    method: 'GET',
    signal,
  });
}
