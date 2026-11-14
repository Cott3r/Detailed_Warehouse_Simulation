/**
 * Digital Twin WebSocket Service.
 *
 * Establishes real-time throttled streaming (~30 Hz) with the FastAPI backend at:
 * /ws/simulation/{profile_id}
 *
 * Implements:
 * - Frame discrimination: snapshot payload vs { type: 'error', message: string }
 * - Automatic exponential backoff reconnection: 1s, 2s, 5s (capped at 5s)
 * - Safe manual disconnection
 * - Client command transmission (start, pause, resume, step, set_speed, scrub)
 */

import type {
  WarehouseSnapshotPayload,
  WSClientCommand,
  WSErrorFrame,
} from '../types/warehouse';

export interface SimWebSocketCallbacks {
  onSnapshot: (snapshot: WarehouseSnapshotPayload) => void;
  onError?: (error: WSErrorFrame) => void;
  onOpen?: () => void;
  onClose?: (event: CloseEvent) => void;
  onReconnecting?: (attempt: number, delayMs: number) => void;
}

const BACKOFF_DELAYS_MS = [1000, 2000, 5000] as const;

export const resolveWsUrl = (profileId: string, stateId?: string): string => {
  let url: string;
  const envWsBase =
    typeof import.meta !== 'undefined' ? import.meta.env?.VITE_WS_BASE_URL : undefined;

  if (envWsBase) {
    const cleaned = envWsBase.replace(/\/+$/, '');
    if (cleaned.endsWith('/simulation')) {
      url = `${cleaned}/${encodeURIComponent(profileId)}`;
    } else if (cleaned.endsWith('/ws')) {
      url = `${cleaned}/simulation/${encodeURIComponent(profileId)}`;
    } else {
      url = `${cleaned}/ws/simulation/${encodeURIComponent(profileId)}`;
    }
  } else if (typeof window !== 'undefined' && window.location) {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    url = `${protocol}//${window.location.host}/ws/simulation/${encodeURIComponent(profileId)}`;
  } else {
    url = `ws://localhost:8000/ws/simulation/${encodeURIComponent(profileId)}`;
  }

  if (stateId) {
    const separator = url.includes('?') ? '&' : '?';
    url += `${separator}state_id=${encodeURIComponent(stateId)}`;
  }

  return url;
};

export class SimWebSocketClient {
  private profileId: string;
  private stateId?: string;
  private callbacks: SimWebSocketCallbacks;
  private ws: WebSocket | null = null;
  private reconnectAttempt = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private isIntentionalClose = false;

  constructor(
    profileId: string,
    callbacksOrStateId: SimWebSocketCallbacks | string | undefined,
    maybeCallbacks?: SimWebSocketCallbacks,
  ) {
    this.profileId = profileId;
    if (typeof callbacksOrStateId === 'object' && callbacksOrStateId !== null) {
      this.callbacks = callbacksOrStateId;
      this.stateId = undefined;
    } else {
      this.stateId = callbacksOrStateId;
      this.callbacks = maybeCallbacks || { onSnapshot: () => {} };
    }

    this.connect();
  }

  public connect(): void {
    if (typeof WebSocket === 'undefined') {
      console.warn('[SimWebSocketClient] WebSocket API is not available in current environment.');
      return;
    }

    this.isIntentionalClose = false;
    const url = resolveWsUrl(this.profileId, this.stateId);

    try {
      this.ws = new WebSocket(url);
    } catch (err) {
      console.error('[SimWebSocketClient] Error creating WebSocket:', err);
      this.scheduleReconnect();
      return;
    }

    this.ws.onopen = () => {
      this.reconnectAttempt = 0;
      if (this.reconnectTimer !== null) {
        clearTimeout(this.reconnectTimer);
        this.reconnectTimer = null;
      }
      this.callbacks.onOpen?.();
    };

    this.ws.onmessage = (event: MessageEvent) => {
      try {
        const raw = typeof event.data === 'string' ? event.data : event.data.toString();
        const data = JSON.parse(raw);

        if (data && typeof data === 'object' && 'type' in data && data.type === 'error') {
          this.callbacks.onError?.(data as WSErrorFrame);
        } else {
          this.callbacks.onSnapshot(data as WarehouseSnapshotPayload);
        }
      } catch (err) {
        console.error('[SimWebSocketClient] Error parsing message payload:', err);
      }
    };

    this.ws.onclose = (event: CloseEvent) => {
      this.callbacks.onClose?.(event);
      if (!this.isIntentionalClose) {
        this.scheduleReconnect();
      }
    };

    this.ws.onerror = (_event: Event) => {
      // Browsers fire onerror right before onclose when connection fails.
      // We trigger reconnect if not intentional.
      if (!this.isIntentionalClose) {
        this.scheduleReconnect();
      }
    };
  }

  private scheduleReconnect(): void {
    if (this.isIntentionalClose || this.reconnectTimer !== null) {
      return;
    }

    const delayIndex = Math.min(this.reconnectAttempt, BACKOFF_DELAYS_MS.length - 1);
    const delayMs = BACKOFF_DELAYS_MS[delayIndex];

    this.reconnectAttempt += 1;
    this.callbacks.onReconnecting?.(this.reconnectAttempt, delayMs);

    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.connect();
    }, delayMs);
  }

  public send(command: WSClientCommand): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(command));
    } else {
      console.warn('[SimWebSocketClient] Cannot send command; socket is not OPEN.', command);
    }
  }

  public disconnect(): void {
    this.isIntentionalClose = true;
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.ws) {
      // Detach listeners before closing to prevent spurious onclose retry triggers
      this.ws.onopen = null;
      this.ws.onclose = null;
      this.ws.onerror = null;
      this.ws.onmessage = null;
      try {
        this.ws.close();
      } catch {
        // Ignore close errors
      }
      this.ws = null;
    }
  }

  public getSocket(): WebSocket | null {
    return this.ws;
  }

  public getReconnectAttempt(): number {
    return this.reconnectAttempt;
  }

  public isConnected(): boolean {
    return Boolean(this.ws && this.ws.readyState === WebSocket.OPEN);
  }
}
