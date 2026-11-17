import { useEffect, useRef } from 'react';
import type { SimMode, SimulationRunStatus } from '../types/warehouse';

export interface UseSimAutoRefreshOptions {
  enabled: boolean;
  scopeKey: string;
  simTime: number | null | undefined;
  runStatus: SimulationRunStatus | null | undefined;
  mode?: SimMode | null;
  dataRevision?: number;
  throttleMs?: number;
  onRefresh: () => void | Promise<unknown>;
}

interface RefreshSnapshotState {
  scopeKey: string;
  dataRevision: number;
  simTime: number | null | undefined;
  runStatus: SimulationRunStatus | null | undefined;
}

/**
 * Coordinates throttled live refresh during RUNNING simulation ticks while
 * triggering immediate refreshes on initial mount, scope/state/revision changes,
 * PAUSED/COMPLETED transitions, manual steps, rewinds, and REPLAY scrubs.
 */
export function useSimAutoRefresh({
  enabled,
  scopeKey,
  simTime,
  runStatus,
  mode = null,
  dataRevision = 0,
  throttleMs = 750,
  onRefresh,
}: UseSimAutoRefreshOptions): void {
  const onRefreshRef = useRef(onRefresh);
  onRefreshRef.current = onRefresh;

  const lastFetchedRef = useRef<RefreshSnapshotState | null>(null);
  const lastFetchMsRef = useRef<number>(0);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const latestStateRef = useRef<RefreshSnapshotState>({
    scopeKey,
    dataRevision,
    simTime,
    runStatus,
  });
  latestStateRef.current = {
    scopeKey,
    dataRevision,
    simTime,
    runStatus,
  };

  const clearPendingTimer = () => {
    if (timerRef.current !== null) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  };

  // Dedicated unmount cleanup so dependency updates do not cancel active trailing timers.
  useEffect(() => {
    return () => {
      clearPendingTimer();
    };
  }, []);

  useEffect(() => {
    if (!enabled) {
      clearPendingTimer();
      lastFetchedRef.current = null;
      return;
    }

    const triggerImmediateRefresh = () => {
      clearPendingTimer();
      lastFetchedRef.current = {
        scopeKey,
        dataRevision,
        simTime,
        runStatus,
      };
      lastFetchMsRef.current = Date.now();
      void onRefreshRef.current();
    };

    const prev = lastFetchedRef.current;

    if (!prev || prev.scopeKey !== scopeKey || prev.dataRevision !== dataRevision) {
      triggerImmediateRefresh();
      return;
    }

    if (simTime === prev.simTime && runStatus === prev.runStatus) {
      return;
    }

    if (runStatus !== 'RUNNING' || mode === 'REPLAY') {
      triggerImmediateRefresh();
      return;
    }

    if (simTime !== prev.simTime) {
      const effectiveThrottle = Math.max(0, throttleMs);
      const elapsed = Date.now() - lastFetchMsRef.current;

      if (elapsed >= effectiveThrottle) {
        triggerImmediateRefresh();
        return;
      }

      if (timerRef.current === null) {
        const delayMs = Math.max(0, effectiveThrottle - elapsed);
        timerRef.current = setTimeout(() => {
          timerRef.current = null;
          lastFetchedRef.current = { ...latestStateRef.current };
          lastFetchMsRef.current = Date.now();
          void onRefreshRef.current();
        }, delayMs);
      }
      return;
    }

    // Track transition into RUNNING at identical simTime without a redundant fetch.
    lastFetchedRef.current = {
      scopeKey,
      dataRevision,
      simTime,
      runStatus,
    };
  }, [enabled, scopeKey, simTime, runStatus, mode, dataRevision, throttleMs]);
}

export default useSimAutoRefresh;
