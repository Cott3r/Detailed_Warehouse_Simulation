import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { renderHook, act } from '@testing-library/react';
import { useSimAutoRefresh, type UseSimAutoRefreshOptions } from '../useSimAutoRefresh';

describe('useSimAutoRefresh', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-01-01T00:00:00.000Z'));
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('fires onRefresh once on initial mount and ignores identical re-renders even with new callback identity', () => {
    const onRefreshA = vi.fn();
    const onRefreshB = vi.fn();

    const { rerender } = renderHook(
      (props: UseSimAutoRefreshOptions) => useSimAutoRefresh(props),
      {
        initialProps: {
          enabled: true,
          scopeKey: 'default_warehouse|state-1|high-bay',
          simTime: 10,
          runStatus: 'PAUSED',
          mode: 'LIVE',
          dataRevision: 0,
          throttleMs: 750,
          onRefresh: onRefreshA,
        },
      },
    );

    expect(onRefreshA).toHaveBeenCalledTimes(1);

    // Re-render with identical simTime/runStatus/scopeKey/dataRevision and new inline callback
    rerender({
      enabled: true,
      scopeKey: 'default_warehouse|state-1|high-bay',
      simTime: 10,
      runStatus: 'PAUSED',
      mode: 'LIVE',
      dataRevision: 0,
      throttleMs: 750,
      onRefresh: onRefreshB,
    });

    act(() => {
      vi.advanceTimersByTime(2000);
    });

    expect(onRefreshA).toHaveBeenCalledTimes(1);
    expect(onRefreshB).not.toHaveBeenCalled();
  });

  it('does not fetch when disabled and fetches once when enabled turns true', () => {
    const onRefresh = vi.fn();

    const { rerender } = renderHook(
      (props: UseSimAutoRefreshOptions) => useSimAutoRefresh(props),
      {
        initialProps: {
          enabled: false,
          scopeKey: 'default_warehouse|state-1',
          simTime: 0,
          runStatus: 'INITIALIZED',
          onRefresh,
        },
      },
    );

    expect(onRefresh).not.toHaveBeenCalled();

    rerender({
      enabled: true,
      scopeKey: 'default_warehouse|state-1',
      simTime: 0,
      runStatus: 'INITIALIZED',
      onRefresh,
    });

    expect(onRefresh).toHaveBeenCalledTimes(1);

    // Re-disable and re-enable
    rerender({
      enabled: false,
      scopeKey: 'default_warehouse|state-1',
      simTime: 0,
      runStatus: 'INITIALIZED',
      onRefresh,
    });
    rerender({
      enabled: true,
      scopeKey: 'default_warehouse|state-1',
      simTime: 0,
      runStatus: 'INITIALIZED',
      onRefresh,
    });

    expect(onRefresh).toHaveBeenCalledTimes(2);
  });

  it('fires immediately when scopeKey changes or dataRevision increments', () => {
    const onRefresh = vi.fn();

    const { rerender } = renderHook(
      (props: UseSimAutoRefreshOptions) => useSimAutoRefresh(props),
      {
        initialProps: {
          enabled: true,
          scopeKey: 'profile-a|state-1|PICKING',
          simTime: 50,
          runStatus: 'PAUSED',
          dataRevision: 1,
          onRefresh,
        },
      },
    );

    expect(onRefresh).toHaveBeenCalledTimes(1);

    // Scope change (e.g., profile/state/zone/filter switch)
    rerender({
      enabled: true,
      scopeKey: 'profile-a|state-2|PICKING',
      simTime: 50,
      runStatus: 'PAUSED',
      dataRevision: 1,
      onRefresh,
    });

    expect(onRefresh).toHaveBeenCalledTimes(2);

    // dataRevision increment (e.g., generateOrders while paused at identical simTime)
    rerender({
      enabled: true,
      scopeKey: 'profile-a|state-2|PICKING',
      simTime: 50,
      runStatus: 'PAUSED',
      dataRevision: 2,
      onRefresh,
    });

    expect(onRefresh).toHaveBeenCalledTimes(3);
  });

  it('throttles rapid RUNNING simTime ticks, emits trailing update, and flushes immediately on PAUSED', () => {
    const onRefresh = vi.fn();

    const { rerender } = renderHook(
      (props: UseSimAutoRefreshOptions) => useSimAutoRefresh(props),
      {
        initialProps: {
          enabled: true,
          scopeKey: 'default_warehouse|state-1',
          simTime: 10,
          runStatus: 'RUNNING',
          mode: 'LIVE',
          dataRevision: 0,
          throttleMs: 750,
          onRefresh,
        },
      },
    );

    expect(onRefresh).toHaveBeenCalledTimes(1);

    // Rapid ticks within 750ms throttle window
    act(() => {
      vi.advanceTimersByTime(100);
    });
    rerender({
      enabled: true,
      scopeKey: 'default_warehouse|state-1',
      simTime: 12,
      runStatus: 'RUNNING',
      mode: 'LIVE',
      dataRevision: 0,
      throttleMs: 750,
      onRefresh,
    });
    expect(onRefresh).toHaveBeenCalledTimes(1);

    act(() => {
      vi.advanceTimersByTime(200);
    });
    rerender({
      enabled: true,
      scopeKey: 'default_warehouse|state-1',
      simTime: 15,
      runStatus: 'RUNNING',
      mode: 'LIVE',
      dataRevision: 0,
      throttleMs: 750,
      onRefresh,
    });
    expect(onRefresh).toHaveBeenCalledTimes(1);

    // Advance remaining 450ms to reach 750ms window -> trailing update fires once
    act(() => {
      vi.advanceTimersByTime(450);
    });
    expect(onRefresh).toHaveBeenCalledTimes(2);

    // Another tick after window elapsed (>= 750ms) triggers immediately
    act(() => {
      vi.advanceTimersByTime(800);
    });
    rerender({
      enabled: true,
      scopeKey: 'default_warehouse|state-1',
      simTime: 22,
      runStatus: 'RUNNING',
      mode: 'LIVE',
      dataRevision: 0,
      throttleMs: 750,
      onRefresh,
    });
    expect(onRefresh).toHaveBeenCalledTimes(3);

    // Rapid tick schedules trailing timer, then user pauses -> immediate flush and no double-fire
    act(() => {
      vi.advanceTimersByTime(150);
    });
    rerender({
      enabled: true,
      scopeKey: 'default_warehouse|state-1',
      simTime: 25,
      runStatus: 'RUNNING',
      mode: 'LIVE',
      dataRevision: 0,
      throttleMs: 750,
      onRefresh,
    });
    expect(onRefresh).toHaveBeenCalledTimes(3);

    act(() => {
      vi.advanceTimersByTime(50);
    });
    rerender({
      enabled: true,
      scopeKey: 'default_warehouse|state-1',
      simTime: 25,
      runStatus: 'PAUSED',
      mode: 'LIVE',
      dataRevision: 0,
      throttleMs: 750,
      onRefresh,
    });
    expect(onRefresh).toHaveBeenCalledTimes(4);

    // Advancing past original trailing window must not fire a duplicate
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(onRefresh).toHaveBeenCalledTimes(4);
  });

  it('fires immediately when simTime changes while PAUSED or in REPLAY, and clears timers on unmount', () => {
    const onRefresh = vi.fn();

    const { rerender, unmount } = renderHook(
      (props: UseSimAutoRefreshOptions) => useSimAutoRefresh(props),
      {
        initialProps: {
          enabled: true,
          scopeKey: 'default_warehouse|state-1',
          simTime: 10,
          runStatus: 'PAUSED',
          mode: 'LIVE',
          throttleMs: 750,
          onRefresh,
        },
      },
    );

    expect(onRefresh).toHaveBeenCalledTimes(1);

    // Step forward while PAUSED
    rerender({
      enabled: true,
      scopeKey: 'default_warehouse|state-1',
      simTime: 20,
      runStatus: 'PAUSED',
      mode: 'LIVE',
      throttleMs: 750,
      onRefresh,
    });
    expect(onRefresh).toHaveBeenCalledTimes(2);

    // Rewind while PAUSED
    rerender({
      enabled: true,
      scopeKey: 'default_warehouse|state-1',
      simTime: 5,
      runStatus: 'PAUSED',
      mode: 'LIVE',
      throttleMs: 750,
      onRefresh,
    });
    expect(onRefresh).toHaveBeenCalledTimes(3);

    // REPLAY scrub even if backend runStatus were RUNNING
    rerender({
      enabled: true,
      scopeKey: 'default_warehouse|state-1',
      simTime: 8,
      runStatus: 'RUNNING',
      mode: 'REPLAY',
      throttleMs: 750,
      onRefresh,
    });
    expect(onRefresh).toHaveBeenCalledTimes(4);

    // Switch back to LIVE RUNNING and schedule a trailing timer, then unmount before it fires
    rerender({
      enabled: true,
      scopeKey: 'default_warehouse|state-1',
      simTime: 9,
      runStatus: 'RUNNING',
      mode: 'LIVE',
      throttleMs: 750,
      onRefresh,
    });
    expect(onRefresh).toHaveBeenCalledTimes(4);

    unmount();

    act(() => {
      vi.advanceTimersByTime(2000);
    });
    expect(onRefresh).toHaveBeenCalledTimes(4);
  });
});
