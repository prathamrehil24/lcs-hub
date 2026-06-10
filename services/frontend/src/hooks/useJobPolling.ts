import { useState, useEffect, useRef, useCallback } from 'react';
import { conversionAPI } from '../services/api';
import { toUIJob } from '../types/api';
import type { UIJob, ModuleType } from '../types/api';

// Poll fast while a job is actively converting
const POLL_RUNNING = 1200;
// Poll slower while jobs are waiting in queue (to catch auto-start)
const POLL_QUEUED  = 3000;
// No polling when everything is done/failed/stopped — saves server load

export function useJobPolling(module?: ModuleType) {
  const [jobs, setJobs] = useState<UIJob[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const mountedRef  = useRef(true);
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const jobsRef     = useRef<UIJob[]>([]);

  const fetchJobs = useCallback(async () => {
    try {
      const data = await conversionAPI.listJobs(module);
      if (!mountedRef.current) return;
      const mapped = data.map(toUIJob);
      setJobs(mapped);
      jobsRef.current = mapped;
      setError(null);
    } catch (err) {
      if (!mountedRef.current) return;
      setError(err instanceof Error ? err.message : 'Failed to load jobs');
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, [module]);

  /**
   * Schedule the next poll based on current job states:
   *  - running job present  → 1.2 s  (fast: per-stage updates visible)
   *  - only queued jobs     → 3 s    (slow: waiting for auto-start)
   *  - nothing active       → no poll (stop — saves bandwidth and server load)
   */
  const reschedule = useCallback(() => {
    if (!mountedRef.current) return;
    if (intervalRef.current) clearInterval(intervalRef.current);

    const hasRunning = jobsRef.current.some(j => j.status === 'running');
    const hasQueued  = jobsRef.current.some(j => j.status === 'queued');

    const delay = hasRunning ? POLL_RUNNING : hasQueued ? POLL_QUEUED : 0;
    if (delay === 0) return;   // nothing active — stop polling

    intervalRef.current = setInterval(async () => {
      await fetchJobs();
      reschedule();
    }, delay);
  }, [fetchJobs]);

  useEffect(() => {
    mountedRef.current = true;
    fetchJobs().then(reschedule);
    return () => {
      mountedRef.current = false;
      if (intervalRef.current) clearInterval(intervalRef.current);
    };
  }, [fetchJobs, reschedule]);

  const updateJobLocally = useCallback((jobId: string, patch: Partial<UIJob>) => {
    setJobs(prev => prev.map(j => j.id === jobId ? { ...j, ...patch } : j));
  }, []);

  // refetch does a fresh fetch AND re-evaluates polling cadence
  const refetch = useCallback(async () => {
    await fetchJobs();
    reschedule();
  }, [fetchJobs, reschedule]);

  return { jobs, setJobs, loading, error, refetch, updateJobLocally };
}
