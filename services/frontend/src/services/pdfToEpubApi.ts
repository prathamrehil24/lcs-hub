import axios, { type AxiosInstance } from 'axios';

// Routes through nginx /pdf2epub/ → pdf-to-epub service
const PDF2EPUB_BASE = '/pdf2epub';

export interface UploadResponse {
  session_id: string;
  status: string;
  message: string;
  original_filename: string;
}

export interface ProcessingProgress {
  stage: string;
  current: number;
  total: number;
  percentage: number;
  message: string;
}

export interface ProcessingStatus {
  status: 'processing' | 'complete' | 'error' | 'cancelled' | 'unknown';
  session_id: string;
  progress?: ProcessingProgress;
  // Complete result fields
  extracted_content?: SectionContent[];
  page_count?: number;
  title?: string;
  filename?: string;
  language?: string;
  detected_language?: string;
  suggested_sections?: SuggestedSection[];
  error?: string;
  url?: string;
  html_zip_url?: string;
  structure?: any[];
}

export interface SectionContent {
  id: string;
  title: string;
  content: string;
  original_page_index: number;
  actual_page_number: string;
}

export interface SuggestedSection {
  title: string;
  type: 'frontmatter' | 'bodymatter' | 'backmatter';
  startPage: number;
  endPage: number;
}

export interface GenerateEpubRequest {
  title: string;
  sections: { title: string; type: string; content: string; fullXhtml?: string }[];
  filename?: string;
  language?: string;
  session_id?: string;
  metadata?: Record<string, string>;
}

export interface GenerateEpubResponse {
  download_url: string;
  download_name: string;
  s3_url: string | null;
}

export interface GenerateHtmlZipRequest {
  title: string;
  sections: { title: string; content: string; fullXhtml?: string }[];
  session_id?: string;
}

export interface TrackedJob {
  job_id: string;
  filename: string;
  status: 'processing' | 'completed' | 'error' | 'cancelled';
  job_type: 'pdf_to_epub' | 'pdf_to_html';
  created_at: string;
  updated_at: string;
  s3_url: string | null;
  output_filename: string | null;
  error: string | null;
}

export interface LanguageInfo {
  languages: Record<string, { code: string; name: string }>;
  available_dictionaries: string[];
  default: string;
}

class PdfToEpubAPI {
  private client: AxiosInstance;

  constructor() {
    this.client = axios.create({
      baseURL: PDF2EPUB_BASE,
      timeout: 120000,
      maxContentLength: 500 * 1024 * 1024,
      maxBodyLength: 500 * 1024 * 1024,
    });
  }

  /**
   * Upload a PDF and start async extraction.
   * Returns a session_id to poll for status.
   */
  async uploadPdf(file: File, opts?: {
    sessionId?: string;
    language?: string;
    aiMode?: boolean;
    jobType?: 'pdf_to_epub' | 'pdf_to_html';
  }): Promise<UploadResponse> {
    const form = new FormData();
    form.append('file', file);
    if (opts?.sessionId) form.append('session_id', opts.sessionId);
    if (opts?.language) form.append('language', opts.language);
    if (opts?.aiMode) form.append('ai_mode', 'true');
    if (opts?.jobType) form.append('job_type', opts.jobType);
    const res = await this.client.post<UploadResponse>('/api/upload', form, {
      timeout: 120000,
    });
    return res.data;
  }

  /**
   * Poll processing status for a session.
   */
  async getStatus(sessionId: string): Promise<ProcessingStatus> {
    const res = await this.client.get<ProcessingStatus>(`/api/status/${sessionId}`);
    return res.data;
  }

  /**
   * Generate EPUB from edited sections.
   */
  async generateEpub(data: GenerateEpubRequest): Promise<GenerateEpubResponse> {
    const res = await this.client.post<GenerateEpubResponse>('/api/generate-epub', data, {
      timeout: 300000,
    });
    return res.data;
  }

  /**
   * Generate HTML ZIP from sections. Returns a blob for download.
   */
  async generateHtmlZip(data: GenerateHtmlZipRequest): Promise<{ blob: Blob; s3_url?: string }> {
    const res = await this.client.post('/api/generate-html-zip', data, {
      timeout: 300000,
      responseType: 'blob',
    });
    return { blob: res.data };
  }

  /**
   * Simple HTML ZIP generation that auto-uses extracted content.
   * Used by the PDF → HTML module (auto-convert flow).
   */
  async generateHtmlZipAuto(sessionId: string, title: string, sections: GenerateHtmlZipRequest['sections']): Promise<{ blob: Blob }> {
    const res = await this.client.post('/api/generate-html-zip', {
      title,
      sections,
      session_id: sessionId,
    }, {
      timeout: 300000,
      responseType: 'blob',
    });
    return { blob: res.data };
  }

  /**
   * List all tracked jobs.
   */
  async listJobs(): Promise<TrackedJob[]> {
    const res = await this.client.get<TrackedJob[]>('/api/jobs');
    return res.data;
  }

  /**
   * Get a specific job.
   */
  async getJob(jobId: string): Promise<TrackedJob> {
    const res = await this.client.get<TrackedJob>(`/api/jobs/${jobId}`);
    return res.data;
  }

  /**
   * Cancel processing for a session.
   */
  async cancel(sessionId: string): Promise<void> {
    await this.client.post(`/api/cancel/${sessionId}`);
  }

  /**
   * Get available languages.
   */
  async getLanguages(): Promise<LanguageInfo> {
    const res = await this.client.get<LanguageInfo>('/api/languages');
    return res.data;
  }

  /**
   * Download URL for generated files.
   */
  downloadUrl(filename: string): string {
    return `${PDF2EPUB_BASE}/api/download/${filename}`;
  }

  /**
   * Health check.
   */
  async health(): Promise<{ status: string; yolo_available?: boolean; yolo_message?: string }> {
    const res = await this.client.get<{ status: string; yolo_available?: boolean; yolo_message?: string }>('/health');
    return res.data;
  }

  /**
   * Delete a tracked job.
   */
  async deleteJob(jobId: string): Promise<void> {
    await this.client.delete(`/api/jobs/${jobId}`);
  }
}

export const pdfToEpubApi = new PdfToEpubAPI();

