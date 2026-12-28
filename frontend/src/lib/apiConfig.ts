/**
 * Isolated backend connection configuration for Phase A.
 *
 * No API requests or EventSource subscriptions are issued in Phase A because
 * backend endpoints and `backend/openapi.json` are pending Kiro implementation.
 */

const RAW_API_BASE_URL = import.meta.env.VITE_API_BASE_URL;

export const API_CONFIG = {
  baseUrl:
    typeof RAW_API_BASE_URL === 'string' && RAW_API_BASE_URL.trim().length > 0
      ? RAW_API_BASE_URL.trim().replace(/\/+$/, '')
      : 'http://localhost:8000',
  integrationStatus: 'PENDING_BACKEND' as const,
  documentedSsePattern: '/api/events/{session_id}',
  documentedA2aDiscovery: '/.well-known/agent.json',
} as const;
