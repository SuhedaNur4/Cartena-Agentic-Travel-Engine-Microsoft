export interface VisitedPlace {
  id: string
  country: string
  city: string | null
  latitude: number
  longitude: number
  visited_at: string | null
}

export interface GeocodingResult {
  country: string
  city: string | null
  latitude: number
  longitude: number
}
