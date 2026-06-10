import axios, { type AxiosInstance } from 'axios';

// Routes through nginx /alttext-epub/ → epub-alt-text service
const EPUB_ALT_TEXT_BASE = '/alttext-epub';

export type EpubJobStatus = 'queued' | 'processing' | 'done' | 'error';

export interface EpubJobResponse {
  job_id: string;
  status: EpubJobStatus;
  error?: string | null;
}

export interface EpubConfig {
  generation_model: string;
  review_model: string;
  alt_workers: number;
  short_min_words: number;
  short_max_words: number;
  long_max_words: number;
  s3_bucket: string;
  aws_region: string;
}

class AltTextEpubAPI {
  private client: AxiosInstance;

  constructor() {
    this.client = axios.create({
      baseURL: EPUB_ALT_TEXT_BASE,
      timeout: 60000,
      maxContentLength: 500 * 1024 * 1024,
      maxBodyLength: 500 * 1024 * 1024,
    });
  }

  /**
   * Submit a single .epub or a .zip of .epub files.
   * Returns a job_id to poll with getJob().
   */
  async submitGenerate(file: File): Promise<EpubJobResponse> {
    const form = new FormData();
    form.append('file', file);
    const res = await this.client.post<EpubJobResponse>('/api/v1/generate', form, {
      timeout: 120000,
    });
    return res.data;
  }

  async getJob(jobId: string): Promise<EpubJobResponse> {
    const res = await this.client.get<EpubJobResponse>(`/api/v1/jobs/${jobId}`);
    return res.data;
  }

  downloadUrl(jobId: string): string {
    return `${EPUB_ALT_TEXT_BASE}/api/v1/jobs/${jobId}/download`;
  }

  async health(): Promise<{ status: string }> {
    const res = await this.client.get<{ status: string }>('/api/v1/health');
    return res.data;
  }

  async getConfig(): Promise<EpubConfig> {
    const res = await this.client.get<EpubConfig>('/api/v1/config');
    return res.data;
  }

  async updateConfig(data: EpubConfig): Promise<EpubConfig> {
    const res = await this.client.put<EpubConfig>('/api/v1/config', data);
    return res.data;
  }

  /**
   * Delete a tracked job.
   */
  async deleteJob(jobId: string): Promise<void> {
    await this.client.delete(`/api/v1/jobs/${jobId}`);
  }
}

export const altTextEpubApi = new AltTextEpubAPI();

