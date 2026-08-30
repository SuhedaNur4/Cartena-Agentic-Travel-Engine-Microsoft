/**
 * Cartena API Client Service
 * Handles REST endpoints and Server-Sent Events (SSE) streaming connections.
 */

import type {
  HealthStatus,
  Itinerary,
  ItinerarySummary,
  SSEEvent,
  TripRequest,
  Day,
} from '../types/itinerary'

const BASE = '/api/v1'

/**
 * Health check endpoint
 */
export async function getHealth(): Promise<HealthStatus> {
  const res = await fetch(`${BASE}/health`)
  if (!res.ok) throw new Error(`Health check failed: ${res.status}`)
  return res.json()
}

/**
 * Parses an SSE response stream into an async generator of typed events.
 */
async function* parseSSEStream(
  res: Response,
): AsyncGenerator<SSEEvent> {
  const reader = res.body?.getReader()
  if (!reader) throw new Error('No response body available for stream')

  const decoder = new TextDecoder()
  let buffer = ''

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() ?? ''

      for (const line of lines) {
        const trimmed = line.trim()
        if (!trimmed.startsWith('data:')) continue
        const jsonStr = trimmed.slice(5).trim()
        if (!jsonStr) continue
        try {
          const parsed = JSON.parse(jsonStr) as SSEEvent
          yield parsed
        } catch {
          // Ignore partial or non-JSON heartbeats
        }
      }
    }
  } finally {
    reader.releaseLock()
  }
}

/**
 * Streams full itinerary generation via SSE.
 */
export async function* streamGenerate(
  request: TripRequest,
  signal?: AbortSignal,
): AsyncGenerator<SSEEvent> {
  const res = await fetch(`${BASE}/generate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
    signal,
  })

  if (!res.ok) {
    let errMsg = `Generation failed: ${res.status}`
    try {
      const err = await res.json()
      errMsg = typeof err.detail === 'object' ? JSON.stringify(err.detail) : (err.detail || errMsg)
    } catch {
      const text = await res.text().catch(() => '')
      errMsg = text ? `Error ${res.status}: ${text}` : `Unknown error ${res.status}`
    }
    throw new Error(errMsg)
  }

  yield* parseSSEStream(res)
}

/**
 * Resumes a paused HITL workflow checkpoint via SSE stream.
 */
export async function* streamResumeWorkflow(
  workflowId: string,
  resolutionId: string,
  signal?: AbortSignal,
): AsyncGenerator<SSEEvent> {
  const res = await fetch(`${BASE}/workflows/${workflowId}/resume`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ resolution_id: resolutionId }),
    signal,
  })

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Unknown error' }))
    throw new Error(err.detail || `Resume failed: ${res.status}`)
  }

  yield* parseSSEStream(res)
}

/**
 * Regenerates a single day in an itinerary via SSE stream.
 */
export async function* streamRegenerateDay(
  itineraryId: string,
  dayNumber: number,
  signalOrReason?: AbortSignal | string,
  maybeSignal?: AbortSignal,
): AsyncGenerator<SSEEvent> {
  const signal = signalOrReason instanceof AbortSignal ? signalOrReason : maybeSignal
  const reason = typeof signalOrReason === 'string' ? signalOrReason : 'User requested regeneration'

  const res = await fetch(`${BASE}/itineraries/${itineraryId}/days/${dayNumber}/regenerate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reason }),
    signal,
  })

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Unknown error' }))
    throw new Error(err.detail || `Regeneration failed: ${res.status}`)
  }

  yield* parseSSEStream(res)
}

/**
 * Weather interface returned by backend WeatherAdapter.
 */
export interface DayWeather {
  day_offset: number
  date: string
  temp: number
  temp_min: number
  temp_max: number
  condition: 'sunny' | 'partly_cloudy' | 'cloudy' | 'rain' | 'storm' | 'snow'
  desc: string
  precip: number
  wind: number
  recommendation: string
}

export interface CityWeatherResponse {
  city: string
  lat: number
  lon: number
  days: DayWeather[]
}

/**
 * Fetches live weather forecast from backend Open-Meteo adapter.
 */
export async function getCityWeather(
  city?: string,
  lat?: number,
  lon?: number,
  startDate?: string,
  days = 1,
): Promise<CityWeatherResponse | null> {
  const params = new URLSearchParams()
  if (city) params.set('city', city)
  if (lat !== undefined && lat !== null) params.set('lat', String(lat))
  if (lon !== undefined && lon !== null) params.set('lon', String(lon))
  if (startDate) params.set('start_date', startDate)
  if (days) params.set('days', String(days))

  try {
    const res = await fetch(`${BASE}/weather?${params.toString()}`)
    if (!res.ok) return null
    return await res.json()
  } catch (err) {
    console.warn('Weather fetch failed:', err)
    return null
  }
}

/**
 * Fetches all saved itineraries summary list.
 */
export async function getItineraries(limit = 100): Promise<ItinerarySummary[]> {
  const res = await fetch(`${BASE}/itineraries?limit=${limit}`)
  if (!res.ok) throw new Error(`Failed to fetch itineraries: ${res.status}`)
  return res.json()
}

/**
 * Fetches a single complete itinerary by ID.
 */
export async function getItinerary(id: string): Promise<Itinerary> {
  const res = await fetch(`${BASE}/itineraries/${id}`)
  if (!res.ok) throw new Error(`Itinerary not found: ${id}`)
  return res.json()
}

/**
 * Toggles the favorite status of an itinerary.
 */
export async function toggleFavorite(
  itineraryId: string,
  isFavorite: boolean,
): Promise<void> {
  const res = await fetch(`${BASE}/itineraries/${itineraryId}/toggle-favorite`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ is_favorite: isFavorite }),
  })
  if (!res.ok) throw new Error(`Failed to update favorite status: ${res.status}`)
}

/**
 * Marks an itinerary as a completed trip (user actually went).
 */
export async function markCompleted(
  itineraryId: string,
  isCompleted: boolean,
): Promise<void> {
  const res = await fetch(`${BASE}/itineraries/${itineraryId}/mark-completed`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ is_completed: isCompleted }),
  })
  if (!res.ok) throw new Error(`Failed to mark itinerary completion: ${res.status}`)
}

/**
 * Soft deletes an itinerary.
 */
export async function deleteItinerary(itineraryId: string): Promise<void> {
  const res = await fetch(`${BASE}/itineraries/${itineraryId}`, {
    method: 'DELETE',
  })
  if (!res.ok) throw new Error(`Failed to delete itinerary: ${res.status}`)
}

/**
 * Exports an itinerary as JSON or Markdown file download.
 */
export async function exportItinerary(
  id: string,
  fmt: 'json' | 'md',
): Promise<void> {
  const res = await fetch(`${BASE}/itineraries/${id}/export?fmt=${fmt}`)
  if (!res.ok) throw new Error(`Export failed: ${res.status}`)

  const blob = await res.blob()
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = res.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1]
    ?? `itinerary.${fmt}`
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

/**
 * Updates a specific day's content in an itinerary.
 */
export async function updateDay(
  itineraryId: string,
  dayNumber: number,
  dayData: Day,
): Promise<void> {
  const res = await fetch(`${BASE}/itineraries/${itineraryId}/days/${dayNumber}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(dayData),
  })
  if (!res.ok) throw new Error(`Failed to update day ${dayNumber}: ${res.status}`)
}

/**
 * Opens an itinerary in standalone printable HTML format in a new tab.
 */
export function openItineraryHTML(id: string): void {
  window.open(`${BASE}/itineraries/${id}/export?fmt=html`, '_blank', 'noopener,noreferrer')
}
