import axios, { type AxiosInstance } from 'axios';
import type {
  JobStatusResponse,
  ConvertResponse,
  ActivityStats,
  ActivityEvent,
  HealthResponse,
  ValidationResult,
  DeletedJobsPage,
  LoginResponse,
  AuthUser,
  UserCreateRequest,
  UserUpdateRequest,
  UserStats,
  UserBreakdown,
  DailyTrend,
  JobFileResponse,
  ModuleType,
} from '../types/api';

const TOKEN_KEY = 'lcs_auth_token';

// Use Vite dev-proxy at /api in dev; override with VITE_API_URL env in prod
const API_BASE = import.meta.env.VITE_API_URL
  ? `${import.meta.env.VITE_API_URL}/api`
  : '/api';

class ConversionAPI {
  private client: AxiosInstance;

  constructor(baseURL: string = API_BASE) {
    this.client = axios.create({
      baseURL,
      timeout: 30000,
      maxContentLength: 200 * 1024 * 1024,
      maxBodyLength: 200 * 1024 * 1024,
    });

    // Attach token to every request
    this.client.interceptors.request.use((config) => {
      const token = localStorage.getItem(TOKEN_KEY);
      if (token) config.headers['Authorization'] = `Bearer ${token}`;
      return config;
    });

    // On 401, clear token and reload to login screen
    this.client.interceptors.response.use(
      (r) => r,
      (err) => {
        if (err.response?.status === 401) {
          localStorage.removeItem(TOKEN_KEY);
          localStorage.removeItem('lcs_auth_user');
          window.location.reload();
        }
        return Promise.reject(err);
      }
    );
  }

  // ---- Auth ----

  async login(username: string, password: string): Promise<LoginResponse> {
    const form = new URLSearchParams();
    form.append('username', username);
    form.append('password', password);
    const response = await this.client.post<LoginResponse>('/auth/login', form, {
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    });
    return response.data;
  }

  async getMe(): Promise<AuthUser> {
    const response = await this.client.get<AuthUser>('/auth/me');
    return response.data;
  }

  async listUsers(): Promise<AuthUser[]> {
    const response = await this.client.get<AuthUser[]>('/auth/users');
    return response.data;
  }

  async createUser(data: UserCreateRequest): Promise<AuthUser> {
    const response = await this.client.post<AuthUser>('/auth/users', data);
    return response.data;
  }

  async updateUser(userId: number, data: UserUpdateRequest): Promise<AuthUser> {
    const response = await this.client.patch<AuthUser>(`/auth/users/${userId}`, data);
    return response.data;
  }

  async deleteUser(userId: number): Promise<void> {
    await this.client.delete(`/auth/users/${userId}`);
  }

  async getUserStats(userId: number): Promise<UserStats> {
    const response = await this.client.get<UserStats>(`/auth/users/${userId}/stats`);
    return response.data;
  }

  async getUserModules(userId: number): Promise<ModuleType[]> {
    const response = await this.client.get<ModuleType[]>(`/auth/users/${userId}/modules`);
    return response.data;
  }

  async setUserModules(userId: number, modules: ModuleType[]): Promise<ModuleType[]> {
    const response = await this.client.put<ModuleType[]>(`/auth/users/${userId}/modules`, { modules });
    return response.data;
  }

  async grantModule(userId: number, module: ModuleType): Promise<void> {
    await this.client.post(`/auth/users/${userId}/modules/${module}`);
  }

  async revokeModule(userId: number, module: ModuleType): Promise<void> {
    await this.client.delete(`/auth/users/${userId}/modules/${module}`);
  }

  // ---- Conversion ----

  async convertFile(file: File, forceNew = false): Promise<ConvertResponse> {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('enable_validation', 'true');
    formData.append('use_cache', 'true');
    formData.append('force_new', forceNew ? 'true' : 'false');
    const response = await this.client.post<ConvertResponse>('/convert', formData);
    return response.data;
  }

  async convertUrl(url: string, forceNew = false, storageState?: Record<string, any>): Promise<ConvertResponse> {
    const response = await this.client.post<ConvertResponse>('/convert-url', {
      url,
      force_new: forceNew,
      storage_state: storageState,
    });
    return response.data;
  }

  async listJobs(module?: ModuleType): Promise<JobStatusResponse[]> {
    const params: Record<string, string> = {};
    if (module) params.module = module;
    const response = await this.client.get<JobStatusResponse[]>('/jobs', { params });
    return response.data;
  }

  async getJobStatus(jobId: string): Promise<JobStatusResponse> {
    const response = await this.client.get<JobStatusResponse>(`/status/${jobId}`);
    return response.data;
  }

  async retryJob(jobId: string): Promise<ConvertResponse> {
    const response = await this.client.post<ConvertResponse>(`/retry/${jobId}`);
    return response.data;
  }

  async cancelJob(jobId: string): Promise<void> {
    await this.client.post(`/cancel/${jobId}`);
  }

  async downloadFile(jobId: string): Promise<Blob> {
    const response = await this.client.get(`/download/${jobId}`, { responseType: 'blob' });
    return response.data;
  }

  async deleteJob(jobId: string): Promise<void> {
    await this.client.delete(`/jobs/${jobId}`);
  }

  async getJobFiles(jobId: string): Promise<JobFileResponse[]> {
    const response = await this.client.get<JobFileResponse[]>(`/jobs/${jobId}/files`);
    return response.data;
  }

  async getMyFiles(fileType?: string, limit = 100): Promise<JobFileResponse[]> {
    const params: Record<string, string | number> = { limit };
    if (fileType) params.file_type = fileType;
    const response = await this.client.get<JobFileResponse[]>('/files/my-files', { params });
    return response.data;
  }

  async downloadFileById(fileId: number): Promise<void> {
    // The backend returns a 307 redirect to a presigned S3 URL (or serves the file directly)
    const response = await this.client.get(`/files/${fileId}/download`, { responseType: 'blob' });
    const blob = response.data as Blob;
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'download';
    document.body.appendChild(a);
    a.click();
    window.URL.revokeObjectURL(url);
    document.body.removeChild(a);
  }

  async getUserBreakdown(): Promise<UserBreakdown[]> {
    const response = await this.client.get<UserBreakdown[]>('/activity/user-breakdown');
    return response.data;
  }

  async getDailyTrends(days = 30): Promise<DailyTrend[]> {
    const response = await this.client.get<DailyTrend[]>('/activity/trends', { params: { days } });
    return response.data;
  }

  async getActivityStats(): Promise<ActivityStats> {
    const response = await this.client.get<ActivityStats>('/activity/stats');
    return response.data;
  }

  async getActivityEvents(limit = 100, jobId?: string): Promise<ActivityEvent[]> {
    const params: Record<string, string | number> = { limit };
    if (jobId) params.job_id = jobId;
    const response = await this.client.get<ActivityEvent[]>('/activity/events', { params });
    return response.data;
  }

  async getLogs(lines = 50, jobId?: string): Promise<string> {
    const params: Record<string, string | number> = { lines };
    if (jobId) params.job_id = jobId;
    const response = await this.client.get('/logs', { params, responseType: 'text' });
    return response.data as unknown as string;
  }

  async validateXML(xmlContent: string): Promise<ValidationResult> {
    const response = await this.client.post<ValidationResult>('/validate', { xml_content: xmlContent });
    return response.data;
  }

  async getDeletedJobs(limit = 20, offset = 0): Promise<DeletedJobsPage> {
    const response = await this.client.get<DeletedJobsPage>('/activity/deleted-jobs', { params: { limit, offset } });
    return response.data;
  }

  async healthCheck(): Promise<HealthResponse> {
    const response = await this.client.get<HealthResponse>('/health');
    return response.data;
  }
}

export const conversionAPI = new ConversionAPI();
export default conversionAPI;
