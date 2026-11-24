import React, { useEffect } from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import { Loader2, AlertCircle } from 'lucide-react';
import { ControlHeader } from './components/ControlHeader';
import { WarehouseMap } from './components/WarehouseMap';
import { EntityInspector } from './components/EntityInspector';
import { OrderGeneratorModal } from './components/OrderGeneratorModal';
import { ExportRepackingModal } from './components/ExportRepackingModal';
import { ReplayTimeline } from './components/ReplayTimeline';
import { ZoneDetailPage } from './pages/ZoneDetailPage';
import { OrderTimelinePage } from './pages/OrderTimelinePage';
import { StatisticsPage } from './pages/StatisticsPage';
import {
  ZONE_ROUTES,
  ORDER_TIMELINE_PATH,
  STATISTICS_PATH,
} from './constants/routes';
import { useSimStore } from './store/useSimStore';

export const App: React.FC = () => {
  const {
    snapshot,
    lastError,
    activeProfileId,
    selectedEntityId,
    mode,
    isReplayTimelineOpen,
    fetchProfiles,
    loadProfile,
  } = useSimStore();

  const showReplayTimeline =
    snapshot !== null && (isReplayTimelineOpen || mode === 'REPLAY');

  useEffect(() => {
    let isMounted = true;

    const bootApp = async () => {
      try {
        await fetchProfiles();
        const state = useSimStore.getState();
        if (!state.activeProfileId && isMounted) {
          const targetProfile =
            state.profiles.find((p) => p.profile_name === 'default_warehouse')
              ?.profile_name ??
              state.profiles[0]?.profile_name ??
              'default_warehouse';

          await loadProfile(targetProfile);
        }
      } catch {
        // Errors surfaced via store lastError
      }
    };

    void bootApp();

    return () => {
      isMounted = false;
    };
  }, [fetchProfiles, loadProfile]);

  return (
    <div className="flex flex-col h-screen w-screen bg-slate-950 text-slate-100 overflow-hidden select-none">
      {/* Top Application Control Bar */}
      <ControlHeader />

      {/* Main Workspace Frame */}
      <div className="flex-1 flex overflow-hidden relative">
        {/* Center / Canvas Viewport Framing */}
        <main
          id="canvas-framing"
          data-testid="canvas-framing"
          className="flex-1 relative flex flex-col bg-[#090D16] overflow-hidden border-r border-slate-800/80"
        >
          {snapshot === null && !lastError ? (
            /* Clean Industrial Loading Spinner */
            <div
              data-testid="loading-spinner"
              className="flex-1 flex flex-col items-center justify-center gap-3 p-8"
            >
              <div className="relative flex items-center justify-center">
                <Loader2 className="w-10 h-10 text-sky-400 animate-spin" />
                <div className="absolute w-14 h-14 rounded-full border border-sky-500/20 animate-ping" />
              </div>
              <div className="flex flex-col items-center gap-1">
                <span className="text-sm font-semibold tracking-wide text-slate-200">
                  Connecting to SCP Engine...
                </span>
                <span className="text-xs text-slate-400 font-mono">
                  Loading profile and initializing digital twin telemetry
                </span>
              </div>
            </div>
          ) : snapshot === null && lastError ? (
            /* Error Fallback Viewport */
            <div
              data-testid="engine-error"
              className="flex-1 flex flex-col items-center justify-center gap-3 p-8 text-center"
            >
              <AlertCircle className="w-10 h-10 text-rose-400" />
              <div className="flex flex-col items-center gap-1">
                <span className="text-sm font-semibold text-rose-300">
                  Failed to connect to simulation engine
                </span>
                <span className="text-xs text-slate-400 font-mono max-w-md">
                  {lastError}
                </span>
              </div>
              <button
                onClick={() => void loadProfile(activeProfileId || 'default_warehouse')}
                className="mt-2 px-3 py-1.5 bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs rounded text-slate-200 transition font-mono"
              >
                Retry Connection
              </button>
            </div>
          ) : (
            /* Routed Digital Twin Viewports */
            <Routes>
              <Route path="/" element={<WarehouseMap />} />
              {ZONE_ROUTES.map((zone) => (
                <Route
                  key={zone.slug}
                  path={zone.path}
                  element={<ZoneDetailPage zoneSlug={zone.slug} />}
                />
              ))}
              <Route path={ORDER_TIMELINE_PATH} element={<OrderTimelinePage />} />
              <Route path={STATISTICS_PATH} element={<StatisticsPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          )}
        </main>

        {/* Phase 4 Right Slot: Entity Inspector Drawer */}
        <aside
          id="entity-inspector-slot"
          data-testid="entity-inspector-slot"
          className={`${selectedEntityId ? 'w-96' : 'w-0'} overflow-hidden transition-all duration-200 bg-slate-900 border-l border-slate-800 shrink-0`}
          aria-label="Entity Inspector Panel"
        >
          <EntityInspector />
        </aside>
      </div>

      {showReplayTimeline && (
        <footer
          id="replay-timeline-slot"
          data-testid="replay-timeline-slot"
          className="shrink-0 z-20"
        >
          <ReplayTimeline />
        </footer>
      )}

      {/* Order Generator Modal */}
      <OrderGeneratorModal />

      {/* Section 5.1 Repacking Optimization YAML Export Modal */}
      <ExportRepackingModal />
    </div>
  );
};

export default App;
