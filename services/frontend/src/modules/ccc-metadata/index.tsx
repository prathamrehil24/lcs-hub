/**
 * CCC Metadata Module
 *
 * The ICC XML v1 → v2 conversion pipeline.
 * This module wraps the existing conversion pages and scopes them to
 * the `icc_xml` module type.
 */
import { useState, useEffect, useCallback } from 'react';
import { JobDrawer } from '../../components/JobDrawer';
import { Landing } from '../../pages/Landing';
import { Upload } from '../../pages/Upload';
import { JobsList } from '../../pages/JobsList';
import { Activity } from '../../pages/Activity';
import { Settings } from '../../pages/Settings';
import { conversionAPI } from '../../services/api';
import { useJobPolling } from '../../hooks/useJobPolling';
import type { UIJob, AppSettings } from '../../types/api';

export type CccRoute = 'landing' | 'upload' | 'list' | 'activity' | 'settings';

interface CccMetadataModuleProps {
  route: CccRoute;
  onRouteChange: (r: CccRoute) => void;
  onToast: (msg: string, kind?: string) => void;
}

export function CccMetadataModule({ route, onRouteChange, onToast }: CccMetadataModuleProps) {
  const { jobs, setJobs, refetch, updateJobLocally } = useJobPolling('icc_xml');
  const [openId, setOpenId] = useState<string | null>(null);
  const [settings, setSettings] = useState<AppSettings>({
    defaultModel: 'gpt-5-mini',
    validation: 'strict',
    priority: 'normal',
    autoRetry: true,
    emailOnFail: true,
    emailOnComplete: false,
    retentionDays: 30,
  });

  // Esc to close drawer
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpenId(null); };
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, []);

  function handleJobCreated(jobId: string, fileName: string, fileSize: number, sourceType: string) {
    onToast(`Job ${jobId.slice(0, 14)}… queued`, 'success');
    onRouteChange('list');
    const placeholder: UIJob = {
      id: jobId,
      fileName,
      fileSize,
      sourceType,
      status: 'queued',
      progress: 0,
      currentStageIndex: 0,
      stageProgress: 0,
      inputTokens: 0,
      outputTokens: 0,
      model: { name: 'GPT-5 Mini', provider: 'OpenAI' },
      createdAt: Date.now(),
      durationsMs: { parse: null, normalize: null, classify: null, transform: null, enrich: null, validate: null },
      stages: [],
      cost_usd: 0,
    };
    setJobs(prev => [placeholder, ...prev]);
    setTimeout(() => refetch(), 1500);
  }

  const handleStop = useCallback(async (id: string) => {
    try {
      updateJobLocally(id, { status: 'paused' });
      await conversionAPI.cancelJob(id);
      onToast('Job stopped', 'success');
      setTimeout(() => refetch(), 1500);
    } catch {
      onToast('Stop failed', 'error');
      setTimeout(() => refetch(), 1000);
    }
  }, [updateJobLocally, refetch, onToast]);

  const handleDelete = useCallback(async (id: string) => {
    try {
      await conversionAPI.deleteJob(id);
      setJobs(prev => prev.filter(j => j.id !== id));
      if (openId === id) setOpenId(null);
      onToast('Job deleted', 'success');
    } catch {
      onToast('Delete failed', 'error');
    }
  }, [openId, setJobs, onToast]);

  const handleRetry = useCallback(async (id: string) => {
    try {
      await conversionAPI.retryJob(id);
      onToast('Job restarted', 'success');
      setTimeout(() => refetch(), 800);
    } catch {
      onToast('Could not restart job', 'error');
    }
  }, [refetch, onToast]);

  const handleDownload = useCallback(async (job: UIJob) => {
    try {
      const blob = await conversionAPI.downloadFile(job.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = job.fileName.replace(/\.(xml|json)$/i, '') + '.icc-v2.xml';
      a.click();
      URL.revokeObjectURL(url);
      onToast('Downloaded ICC v2 XML', 'success');
    } catch {
      onToast('Download failed', 'error');
    }
  }, [onToast]);

  function handleOpenJob(id: string) {
    setOpenId(id);
    if (route !== 'list') onRouteChange('list');
  }

  function handleViewExistingJob(id: string) {
    setOpenId(id);
    onRouteChange('list');
    onToast('Showing previously converted job', 'success');
  }

  const openJob = jobs.find(j => j.id === openId) ?? null;

  return (
    <>
      {route === 'landing' && (
        <Landing
          onPickStart={() => onRouteChange('upload')}
          onPickList={() => onRouteChange('list')}
          onPickActivity={() => onRouteChange('activity')}
          onPickSettings={() => onRouteChange('settings')}
          jobCount={jobs.length}
        />
      )}
      {route === 'upload' && (
        <Upload
          onJobCreated={handleJobCreated}
          onViewExistingJob={handleViewExistingJob}
          onBack={() => onRouteChange('landing')}
        />
      )}
      {route === 'list' && (
        <JobsList
          jobs={jobs}
          onOpen={handleOpenJob}
          onStop={handleStop}
          onDelete={handleDelete}
          onRetry={handleRetry}
          onDownload={handleDownload}
          onNewConversion={() => onRouteChange('upload')}
          onBack={() => onRouteChange('landing')}
        />
      )}
      {route === 'activity' && (
        <Activity
          jobs={jobs}
          onOpenJob={handleOpenJob}
          onGoList={() => onRouteChange('list')}
        />
      )}
      {route === 'settings' && (
        <Settings
          settings={settings}
          onChange={setSettings}
          onBack={() => onRouteChange('landing')}
        />
      )}

      {/* Slide-over job detail */}
      {openJob && (
              <JobDrawer
          job={openJob}
          isAdmin={false}
          onClose={() => setOpenId(null)}
          onStop={handleStop}
          onDelete={handleDelete}
          onRetry={handleRetry}
          onDownload={handleDownload}
        />
      )}
    </>
  );
}
