import axios, { type AxiosInstance } from 'axios';

// Routes through nginx /alttext/ → pdf-alt-text service
const ALT_TEXT_BASE = '/alttext';

export type JobStatus = 'pending' | 'running' | 'completed' | 'failed';
export type JobType = 'standard' | 'bilingual' | 's3_batch' | 'from_upload';
export type PipelineMode = 'standard' | 'bilingual';

export interface AltTextJobSummary {
  job_id: string;
  job_type: JobType;
  status: JobStatus;
  created_at: string;
  updated_at: string;
  chapter_name: string | null;
  images_count: number | null;
  error: string | null;
}

export interface AltTextJobDetail extends AltTextJobSummary {
  result: Record<string, unknown> | null;
  excel_filename: string | null;
  json_filename: string | null;
  zip_filename: string | null;
  total_pdfs: number | null;
  logs: string[];
}

export interface AppConfig {
  model: ModelConfig;
  length: LengthConfig;
  processing: ProcessingConfig;
  prompts: PromptsConfig;
  s3: S3Config;
}

export interface ModelConfig {
  generation_model: string;
  review_model: string;
  translation_model: string;
  max_retries: number;
  initial_backoff: number;
}

export interface LengthConfig {
  short_min_words: number;
  short_max_words: number;
  short_min_chars: number;
  short_max_chars: number;
}

export interface ProcessingConfig {
  output_language: 'english' | 'italian';
  alt_workers: number;
  thumbnail_size: [number, number];
}

export interface PromptsConfig {
  core_guidelines: string | null;
  symbol_rules: string | null;
  word_substitution_rules: string | null;
  formatting_rules: string | null;
}

export interface S3Config {
  bucket_name: string;
  aws_region: string;
  s3_workers: number;
}

class AltTextAPI {
  private client: AxiosInstance;

  constructor() {
    this.client = axios.create({
      baseURL: ALT_TEXT_BASE,
      timeout: 60000,
      maxContentLength: 500 * 1024 * 1024,
      maxBodyLength: 500 * 1024 * 1024,
    });
  }

  // ── Process ──────────────────────────────────────────────────────────────

  /**
   * Primary upload endpoint — accepts a single PDF or a ZIP of PDFs.
   * The server extracts images, optionally pushes to S3, generates alt text,
   * and produces an Excel report (or ZIP of reports for multi-PDF batches).
   */
  async submitUpload(
    file: File,
    mode: PipelineMode,
    chapterName?: string,
  ): Promise<AltTextJobDetail> {
    const form = new FormData();
    form.append('file', file);
    form.append('mode', mode);
    if (chapterName) form.append('chapter_name', chapterName);
    const res = await this.client.post<AltTextJobDetail>('/process/upload', form, {
      timeout: 120000,
    });
    return res.data;
  }

  async submitStandard(
    pdf: File,
    images: File[],
    chapterName: string,
  ): Promise<AltTextJobDetail> {
    const form = new FormData();
    form.append('pdf', pdf);
    for (const img of images) form.append('images', img);
    form.append('chapter_name', chapterName);
    const res = await this.client.post<AltTextJobDetail>('/process/standard', form, {
      timeout: 120000,
    });
    return res.data;
  }

  async submitBilingual(
    images: File[],
    chapterName: string,
    pdf?: File,
  ): Promise<AltTextJobDetail> {
    const form = new FormData();
    for (const img of images) form.append('images', img);
    form.append('chapter_name', chapterName);
    if (pdf) form.append('pdf', pdf);
    const res = await this.client.post<AltTextJobDetail>('/process/bilingual', form, {
      timeout: 120000,
    });
    return res.data;
  }

  // ── Jobs ─────────────────────────────────────────────────────────────────

  async listJobs(status?: JobStatus, jobType?: JobType): Promise<AltTextJobSummary[]> {
    const params: Record<string, string> = {};
    if (status) params.status = status;
    if (jobType) params.job_type = jobType;
    const res = await this.client.get<AltTextJobSummary[]>('/jobs/', { params });
    return res.data;
  }

  async getJob(jobId: string): Promise<AltTextJobDetail> {
    const res = await this.client.get<AltTextJobDetail>(`/jobs/${jobId}`);
    return res.data;
  }

  downloadExcelUrl(jobId: string): string {
    return `${ALT_TEXT_BASE}/jobs/${jobId}/download/excel`;
  }

  downloadJsonUrl(jobId: string): string {
    return `${ALT_TEXT_BASE}/jobs/${jobId}/download/json`;
  }

  downloadZipUrl(jobId: string): string {
    return `${ALT_TEXT_BASE}/jobs/${jobId}/download/zip`;
  }

  // ── Config ────────────────────────────────────────────────────────────────

  async getConfig(): Promise<AppConfig> {
    const res = await this.client.get<AppConfig>('/config/');
    return res.data;
  }

  async updateModelConfig(data: ModelConfig): Promise<ModelConfig> {
    const res = await this.client.put<ModelConfig>('/config/model', data);
    return res.data;
  }

  async updateLengthConfig(data: LengthConfig): Promise<LengthConfig> {
    const res = await this.client.put<LengthConfig>('/config/length', data);
    return res.data;
  }

  async updateProcessingConfig(data: ProcessingConfig): Promise<ProcessingConfig> {
    const res = await this.client.put<ProcessingConfig>('/config/processing', data);
    return res.data;
  }

  // ── Health ────────────────────────────────────────────────────────────────

  async health(): Promise<{ status: string }> {
    const res = await this.client.get<{ status: string }>('/health');
    return res.data;
  }

  /**
   * Delete a tracked job.
   */
  async deleteJob(jobId: string): Promise<void> {
    await this.client.delete(`/jobs/${jobId}`);
  }
}

export const altTextApi = new AltTextAPI();

