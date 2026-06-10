/**
 * Shared catalogue of LLM / vision models with USD cost-per-million-tokens.
 *
 * Used by:
 *   • ICC XML Settings (`pages/Settings.tsx`)
 *   • Alt Text PDF Config (`modules/alt-text-pdf`)
 *   • Alt Text ePUB Config (`modules/alt-text-epub`)
 *
 * Rates are list prices from each vendor at the time of writing — keep in
 * sync with backend pricing tables.
 */
export interface ModelInfo {
  id: string;
  name: string;
  provider: string;
  /** USD per 1 000 000 input tokens */
  inRate: number;
  /** USD per 1 000 000 output tokens */
  outRate: number;
  /** Whether the model supports image / vision input */
  vision?: boolean;
}

/** Vision-capable models suitable for alt-text generation. */
export const ALT_TEXT_MODELS: ModelInfo[] = [
  { id: 'gpt-4o-mini',  name: 'GPT-4o Mini',  provider: 'OpenAI', inRate: 0.15, outRate: 0.60, vision: true },
  { id: 'gpt-4o',       name: 'GPT-4o',       provider: 'OpenAI', inRate: 2.50, outRate: 10.00, vision: true },
  { id: 'gpt-4.1-mini', name: 'GPT-4.1 Mini', provider: 'OpenAI', inRate: 0.40, outRate: 1.60, vision: true },
  { id: 'gpt-4.1',      name: 'GPT-4.1',      provider: 'OpenAI', inRate: 2.00, outRate: 8.00, vision: true },
  { id: 'gpt-5-mini',   name: 'GPT-5 Mini',   provider: 'OpenAI', inRate: 0.40, outRate: 1.60, vision: true },
];

/** Models used by the ICC XML pipeline (text-only). */
export const ICC_MODELS: ModelInfo[] = [
  { id: 'gpt-5-mini',        name: 'GPT-5 Mini',        provider: 'OpenAI',    inRate: 0.40, outRate: 1.60 },
  { id: 'claude-haiku-4-5',  name: 'Claude Haiku 4.5',  provider: 'Anthropic', inRate: 1.00, outRate: 5.00 },
  { id: 'claude-sonnet-4-6', name: 'Claude Sonnet 4.6', provider: 'Anthropic', inRate: 3.00, outRate: 15.00 },
  { id: 'gpt-4.1-mini',      name: 'GPT-4.1 Mini',      provider: 'OpenAI',    inRate: 0.40, outRate: 1.60 },
  { id: 'gemini-2.5-pro',    name: 'Gemini 2.5 Pro',    provider: 'Google',    inRate: 1.25, outRate: 5.00 },
];

/** Look a model up by id across both catalogues. */
export function findModel(id: string): ModelInfo | undefined {
  return ALT_TEXT_MODELS.find(m => m.id === id) ?? ICC_MODELS.find(m => m.id === id);
}

/** Human label e.g. "GPT-4o Mini — $0.15/M in · $0.60/M out". */
export function formatModelOption(m: ModelInfo): string {
  return `${m.name} — $${m.inRate.toFixed(2)}/M in · $${m.outRate.toFixed(2)}/M out`;
}

/** Estimate USD cost given token counts. */
export function estimateCost(modelId: string, inputTokens: number, outputTokens: number): number {
  const m = findModel(modelId);
  if (!m) return 0;
  return (inputTokens / 1_000_000) * m.inRate + (outputTokens / 1_000_000) * m.outRate;
}
