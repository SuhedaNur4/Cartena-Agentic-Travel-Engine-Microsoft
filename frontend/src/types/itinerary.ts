/**
 * Domain types for Cartena Travel Engine frontend.
 * Fully synchronized with backend domain models and API DTOs.
 */

export type BudgetLevel = 'backpacker' | 'low' | 'medium' | 'high' | 'luxury' | 'ultra_luxury'

export type Interest =
  | 'culture'
  | 'food'
  | 'adventure'
  | 'relaxation'
  | 'shopping'
  | 'nature'
  | 'nightlife'
  | 'history'
  | 'architecture'
  | 'art'

export interface TravelLeg {
  from_destination: string
  from_country: string
  to_destination: string
  to_country: string
  transport_mode: string
  departure_airport?: string
  arrival_airport?: string
}

export interface TripContext {
  origin_city: string
  origin_country: string
  return_city?: string
  return_country?: string
  departure_date?: string
  return_date?: string
  departure_airport?: string
  return_airport?: string
  travel_legs?: TravelLeg[]
}

export interface TripRequest {
  destination?: string
  destinations?: string[]
  duration_days: number
  budget: BudgetLevel
  interests: Interest[]
  notes?: string
  title?: string
  start_date?: string
  trip_context?: TripContext
  use_travel_history?: boolean
  allocation_mode?: 'AI' | 'USER' | string
  allocations?: Record<string, number>
}

export interface ActivityBlock {
  description: string
  location: string
  why_recommended?: string
  duration_estimate?: string
  cost_estimate?: string
  reservation_needed?: boolean
  transport_suggestion?: string
  is_verified?: boolean
  venue_id?: string
  lat?: number
  lon?: number
  address?: string
}

export interface MealSuggestion {
  breakfast: string
  lunch: string
  dinner: string
  breakfast_venue?: string
  lunch_venue?: string
  dinner_venue?: string
  breakfast_verified?: boolean
  lunch_verified?: boolean
  dinner_verified?: boolean
  breakfast_lat?: number
  breakfast_lon?: number
  lunch_lat?: number
  lunch_lon?: number
  dinner_lat?: number
  dinner_lon?: number
}

export interface Day {
  day_number: number
  title: string
  city?: string
  local_transport?: string
  morning: ActivityBlock
  afternoon: ActivityBlock
  evening: ActivityBlock
  meals: MealSuggestion
  budget_estimate: BudgetLevel
  tips: string[]
}

export interface Itinerary {
  id: string
  destination: string
  duration_days: number
  budget: BudgetLevel
  start_date?: string
  interests: Interest[]
  notes: string
  model_used: string
  created_at: string
  is_complete: boolean
  kb_miss: boolean
  is_favorite: boolean
  is_completed_trip: boolean
  travel_legs?: TravelLeg[]
  days: Day[]
  day_count: number
}

export interface ItinerarySummary {
  id: string
  destination: string
  duration_days: number
  budget: BudgetLevel
  model_used: string
  created_at: string
  day_count: number
  is_favorite: boolean
  is_completed_trip: boolean
}

export interface HealthStatus {
  status: 'healthy' | 'degraded' | 'offline'
  llm: 'online' | 'offline'
  embedding: 'online' | 'offline'
  chroma: 'ready' | 'not_ready'
  kb_document_count: number
  llm_model: string
  embedding_model: string
}

export interface HITLCheckpointOption {
  id: string
  label: string
  description?: string
}

export interface HITLCheckpoint {
  workflowId: string
  issue: {
    code: string
    message: string
    suggestion?: string
  }
  options: HITLCheckpointOption[]
  requestId?: string
}

export type SSEEvent =
  | { type: 'stage'; name: string; city?: string; request_id?: string }
  | { type: 'context'; kb_chunks: number; kb_miss: boolean; request_id?: string }
  | { type: 'chunk'; text?: string; content?: string; request_id?: string }
  | { type: 'quality_report'; constraint_score?: number; quality_score?: number; warnings?: string[]; request_id?: string }
  | { type: 'warning'; message: string; request_id?: string }
  | {
      type: 'checkpoint'
      workflow_id: string
      issue: { code: string; message: string; suggestion?: string }
      options: Array<{ id: string; label: string; description?: string }>
      request_id?: string
    }
  | {
      type: 'done'
      id?: string
      kb_miss?: boolean
      day_count?: number
      is_complete?: boolean
      day?: Day
      quality?: { constraint_score?: number; quality_score?: number; violations?: any[] }
      request_id?: string
    }
  | {
      type: 'error'
      error_type?: string
      message: string
      stage?: string
      request_id?: string
    }
