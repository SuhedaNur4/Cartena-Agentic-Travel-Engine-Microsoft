import type { VisitedPlace, GeocodingResult } from '../types/travelMemory'

const API_BASE_URL = 'http://127.0.0.1:8000/api/v1'

export const getVisitedPlaces = async (): Promise<VisitedPlace[]> => {
  const res = await fetch(`${API_BASE_URL}/travel-memory`)
  if (!res.ok) throw new Error('Failed to fetch travel memory')
  return res.json()
}

export const addVisitedPlace = async (place: Omit<VisitedPlace, 'id' | 'visited_at'>): Promise<VisitedPlace> => {
  const res = await fetch(`${API_BASE_URL}/travel-memory`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(place)
  })
  
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new Error(data.detail || 'Failed to add place')
  }
  return res.json()
}

export const removeVisitedPlace = async (id: string): Promise<void> => {
  const res = await fetch(`${API_BASE_URL}/travel-memory/${id}`, { method: 'DELETE' })
  if (!res.ok) throw new Error('Failed to remove place')
}

export const searchLocation = async (query: string): Promise<GeocodingResult[]> => {
  const res = await fetch(`${API_BASE_URL}/travel-memory/search?q=${encodeURIComponent(query)}`)
  if (!res.ok) return []
  const data = await res.json()
  return data.results || []
}
