// LCS Hub module types
export type ModuleType = 'icc_xml' | 'alt_text_pdf' | 'alt_text_epub' | 'alt_text_ppt' | 'pdf_to_epub' | 'pdf_to_html';

export const MODULE_LABELS: Record<ModuleType, string> = {
  icc_xml:       'ICC XML v1→2',
  alt_text_pdf:  'Alt Text PDF',
  alt_text_epub: 'Alt Text ePUB',
  alt_text_ppt:  'Alt Text PPT',
  pdf_to_epub:   'PDF → EPUB',
  pdf_to_html:   'PDF → HTML',
};

export const ALL_MODULES: ModuleType[] = ['icc_xml', 'alt_text_pdf', 'alt_text_epub', 'alt_text_ppt', 'pdf_to_epub', 'pdf_to_html'];

// Auth types
export interface AuthUser {
  id: number;
  username: string;
  email: string | null;
  role: 'super_admin' | 'admin' | 'user';
  is_active: boolean;
  created_at: string;
  created_by_id: number | null;
  spend_limit_usd: number | null;
  module_access: ModuleType[];
}

export interface UserStats {
  user_id: number;
  username: string;
  role: string;
  is_active: boolean;
  spend_limit_usd: number | null;
  total_jobs: number;
  completed_jobs: number;
  failed_jobs: number;
  running_jobs: number;
  queued_jobs: number;
  total_tokens: number;
  total_spend_usd: number;
  jobs_today: number;
  last_active_at: string | null;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  user_id: number;
  username: string;
  role: string;
}

export interface UserCreateRequest {
  username: string;
  password: string;
  email?: string;
  role?: 'super_admin' | 'admin' | 'user';
  spend_limit_usd?: number;
  module_access?: ModuleType[];
}

export interface UserUpdateRequest {
  password?: string;
  email?: string;
  role?: 'super_admin' | 'admin' | 'user';
  is_active?: boolean;
  spend_limit_usd?: number | null;
}

export type BackendJobStatus = 'queued' | 'processing' | 'paused' | 'completed' | 'failed' | 'interrupted';
export type FrontendJobStatus = 'queued' | 'running' | 'paused' | 'done' | 'failed';

export interface StageResponse {
  stage_number: number;
  stage_name: string;
  stage_description: string;
  status: 'pending' | 'running' | 'completed' | 'failed' | 'skipped';
  duration_ms: number | null;
}

export interface JobStatusResponse {
  job_id: string;
  status: BackendJobStatus;
  progress: number;
  current_stage: string | null;
  stage_detail: string | null;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  completed_at: string | null;
  input_filename: string | null;
  input_file_size: number | null;
  input_file_type: string | null;
  output_filename: string | null;
  error_message: string | null;
  model: string | null;
  model_provider: string | null;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  cost_usd: number;
  stages: StageResponse[];
  statistics: Record<string, unknown> | null;
  user_id: number | null;
  username: string | null;
  module_type: ModuleType;
}

export interface ConvertResponse {
  job_id: string;
  status: string;
  message: string;
  cached?: boolean;
}

export interface UserBreakdown {
  user_id: number;
  username: string;
  role: string;
  is_active: boolean;
  spend_limit_usd: number | null;
  total_jobs: number;
  completed_jobs: number;
  failed_jobs: number;
  running_jobs: number;
  total_tokens: number;
  total_spend_usd: number;
  jobs_today: number;
  last_active_at: string | null;
}

export interface DailyTrend {
  date: string;
  total: number;
  completed: number;
  failed: number;
  cost_usd: number;
}

export interface ActivityStats {
  jobs_today: number;
  success_rate: number;
  avg_conversion_seconds: number;
  spend_all_time_usd: number;
  total_tokens_all_time?: number;
  total_jobs: number;
  completed_jobs: number;
  failed_jobs: number;
  deleted_count?: number;
  deleted_spend_usd?: number;
}

export interface DeletedJobSummary {
  job_id: string;
  input_filename: string;
  input_file_size: number | null;
  status: string;
  cost_usd: number;
  total_tokens: number;
  input_tokens: number;
  output_tokens: number;
  model: string | null;
  deleted_by: string | null;
  created_at: string | null;
  completed_at: string | null;
  deleted_at: string;
}

export interface DeletedJobsPage {
  total: number;
  limit: number;
  offset: number;
  items: DeletedJobSummary[];
}

export interface ActivityEvent {
  id: number;
  event_type: string;
  message: string;
  job_id: string | null;
  created_at: string;
  extra: Record<string, unknown> | null;
}

export interface HealthResponse {
  status: string;
  timestamp: string;
  version: string;
  environment: string;
}

export interface ValidationResult {
  valid: boolean;
  xsd_valid: boolean;
  schematron_valid: boolean;
  errors: string[];
  warnings: string[];
}

export interface JobFileResponse {
  id: number;
  job_id: string;
  file_type: 'input' | 'output' | 'intermediate' | 'log';
  original_filename: string;
  content_type: string;
  file_size_bytes: number | null;
  s3_key: string | null;
  s3_bucket: string | null;
  uploaded_at: string;
  download_url: string | null;
}

// Frontend job shape used in UI (mapped from JobStatusResponse)
export interface UIJob {
  id: string;
  fileName: string;
  fileSize: number;
  sourceType: string;
  status: FrontendJobStatus;
  progress: number;
  currentStageIndex: number;
  stageProgress: number;
  inputTokens: number;
  outputTokens: number;
  model: { name: string; provider: string };
  createdAt: number; // ms timestamp
  durationsMs: Record<string, number | null>;
  stages: StageResponse[];
  cost_usd: number;
  error?: string;
  owner?: { id: number; username: string };
}

export interface AppSettings {
  defaultModel: string;
  validation: 'strict' | 'lenient' | 'skip';
  priority: 'low' | 'normal' | 'high';
  autoRetry: boolean;
  emailOnFail: boolean;
  emailOnComplete: boolean;
  retentionDays: number;
}

// Mapping helpers
export function mapBackendStatus(s: BackendJobStatus): FrontendJobStatus {
  if (s === 'processing') return 'running';
  if (s === 'completed') return 'done';
  if (s === 'interrupted') return 'paused';
  return s as FrontendJobStatus;
}

export const STAGE_DEFS = [
  { key: 'parse',     name: 'Parse',     desc: 'Tokenize source XML/JSON and build the input AST.', weight: 1.0 },
  { key: 'normalize', name: 'Normalize', desc: 'Strip whitespace, unify encodings, resolve namespaces.', weight: 0.9 },
  { key: 'classify',  name: 'Classify',  desc: 'LLM identifies content type, schema family, intent.', weight: 1.4 },
  { key: 'transform', name: 'Transform', desc: 'Map source elements onto the ICC v2 schema tree.', weight: 1.5 },
  { key: 'enrich',    name: 'Enrich',    desc: 'Resolve references, attach metadata, fill gaps.', weight: 1.3 },
  { key: 'validate',  name: 'Validate',  desc: 'Run ICC v2 XSD checks and integrity assertions.', weight: 0.9 },
] as const;

export const MODELS_INFO: Record<string, { name: string; provider: string }> = {
  'gpt-5-mini':        { name: 'GPT-5 Mini',        provider: 'OpenAI' },
  'claude-haiku-4-5':  { name: 'Claude Haiku 4.5',  provider: 'Anthropic' },
  'claude-sonnet-4-5': { name: 'Claude Sonnet 4.5',  provider: 'Anthropic' },
  'claude-sonnet-4-6': { name: 'Claude Sonnet 4.6',  provider: 'Anthropic' },
  'gpt-4.1-mini':      { name: 'GPT-4.1 mini',       provider: 'OpenAI' },
  'gemini-2.5-pro':    { name: 'Gemini 2.5 Pro',     provider: 'Google' },
};

// Maps orchestrator stage name prefixes to STAGE_DEFS indices (0-based)
const _STAGE_NAME_IDX: [string, number][] = [
  ['pars', 0], ['normaliz', 1], ['classif', 2], ['transform', 3], ['enrich', 4], ['validat', 5],
];

export function toUIJob(r: JobStatusResponse): UIJob {
  const frontendStatus = mapBackendStatus(r.status);
  const stagesArr = r.stages ?? [];

  let currentStageIndex = 0;
  let stageProgress = 0;

  if (frontendStatus === 'done') {
    // Always show full progress regardless of whether DB stage tracking ran
    currentStageIndex = STAGE_DEFS.length - 1;
    stageProgress = 1;
  } else {
    // Prefer DB-tracked stage status (set by start_stage / complete_stage)
    const runningIdx = stagesArr.findIndex(s => s.status === 'running');
    if (runningIdx >= 0) {
      currentStageIndex = runningIdx;
      stageProgress = r.progress / 100;
    } else {
      const lastDoneIdx = stagesArr.map(s => s.status).lastIndexOf('completed');
      if (lastDoneIdx >= 0) {
        currentStageIndex = lastDoneIdx + 1 < STAGE_DEFS.length ? lastDoneIdx + 1 : lastDoneIdx;
        stageProgress = 0;
      } else if (r.current_stage) {
        // Fall back: derive from stage name string sent by the orchestrator
        const sl = r.current_stage.toLowerCase();
        for (const [pfx, idx] of _STAGE_NAME_IDX) {
          if (sl.startsWith(pfx)) { currentStageIndex = idx; break; }
        }
        stageProgress = r.progress / 100;
      }
    }
  }

  const durationsMs: Record<string, number | null> = {};
  STAGE_DEFS.forEach(sd => { durationsMs[sd.key] = null; });
  stagesArr.forEach(s => {
    const key = s.stage_name.toLowerCase();
    if (key in durationsMs) durationsMs[key] = s.duration_ms ?? null;
  });

  const modelId = r.model ?? 'gpt-5-mini';
  const modelInfo = MODELS_INFO[modelId] ?? { name: modelId, provider: r.model_provider ?? 'Anthropic' };

  return {
    id: r.job_id,
    fileName: r.input_filename ?? 'unknown',
    fileSize: r.input_file_size ?? 0,
    sourceType: r.input_file_type ?? 'xml',
    status: frontendStatus,
    progress: r.progress,
    currentStageIndex,
    stageProgress,
    inputTokens: r.input_tokens ?? 0,
    outputTokens: r.output_tokens ?? 0,
    model: modelInfo,
    createdAt: new Date(r.created_at).getTime(),
    durationsMs,
    stages: stagesArr,
    cost_usd: r.cost_usd ?? 0,
    error: r.error_message ?? undefined,
    owner: r.user_id && r.username ? { id: r.user_id, username: r.username } : undefined,
  };
}
