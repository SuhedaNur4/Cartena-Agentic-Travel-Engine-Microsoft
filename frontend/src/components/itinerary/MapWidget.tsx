import { useEffect, useState } from 'react'
import { MapContainer, TileLayer, Marker, Popup, Polyline, FeatureGroup } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import L from 'leaflet'

delete (L.Icon.Default.prototype as any)._getIconUrl
L.Icon.Default.mergeOptions({
  iconRetinaUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-icon-2x.png',
  iconUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-icon.png',
  shadowUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-shadow.png',
})

import type { TravelLeg } from '../../types/itinerary'

interface MapWidgetProps {
  destination: string
  markers?: { label: string, query?: string, lat?: number, lon?: number }[]
  daily_routes?: { day: number, markers: { label: string, query?: string, lat?: number, lon?: number }[] }[]
  travel_legs?: TravelLeg[]
}

export function MapWidget({ destination, markers = [], daily_routes = [], travel_legs }: MapWidgetProps) {
  const [coords, setCoords] = useState<[number, number] | null>(null)
  const [routeCoords, setRouteCoords] = useState<[number, number][]>([])
  const [cityMarkers, setCityMarkers] = useState<{name: string, pos: [number, number]}[]>([])
  const [resolvedDailyRoutes, setResolvedDailyRoutes] = useState<{ day: number, markers: { label: string, lat: number, lon: number }[] }[]>([])
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true

    const fetchCoordsForCity = async (city: string): Promise<[number, number] | null> => {
      try {
        const query = encodeURIComponent(city)
        const res = await fetch(`https://nominatim.openstreetmap.org/search?format=json&q=${query}&limit=1`, {
          headers: {
            'Accept-Language': 'en-US,en;q=0.9',
            'User-Agent': 'Cartena/1.0 (contact@cartena.app)'
          }
        })
        if (!res.ok) return null
        const data = await res.json()
        if (data && data.length > 0) {
          return [parseFloat(data[0].lat), parseFloat(data[0].lon)]
        }
      } catch {
        return null
      }
      return null
    }

    const loadMapData = async () => {
      // 1. If travel_legs exists, fetch coords for all cities in the sequence
      if (travel_legs && travel_legs.length > 0) {
        const cities: string[] = []
        travel_legs.forEach(leg => {
          if (!cities.includes(leg.from_destination)) cities.push(leg.from_destination)
          if (!cities.includes(leg.to_destination)) cities.push(leg.to_destination)
        })

        const resolvedCoords: [number, number][] = []
        const cMarkers: {name: string, pos: [number, number]}[] = []

        for (const city of cities) {
          const c = await fetchCoordsForCity(city)
          if (c) {
            resolvedCoords.push(c)
            cMarkers.push({ name: city, pos: c })
          }
          // small delay to respect nominatim limit
          await new Promise(resolve => setTimeout(resolve, 500))
        }

        if (active) {
          if (resolvedCoords.length > 0) {
            setRouteCoords(resolvedCoords)
            setCityMarkers(cMarkers)
            setCoords(resolvedCoords[0]) // center on first city
          } else {
            setError('Location not found.')
          }
        }
        return
      }

      // 2. Default: just fetch the single destination
      const c = await fetchCoordsForCity(destination)
      if (active) {
        if (c) {
          setCoords(c)
        } else {
          setCoords([20, 0])
          setError('Map rate limited. Showing world view.')
        }
      }

      // 3. Geocode POIs for daily_routes
      if (daily_routes && daily_routes.length > 0) {
        const newRoutes = []
        let routeLats = 0
        let routeLons = 0
        let routePtsCount = 0

        for (const route of daily_routes) {
          const newMarkers = []
          for (const m of route.markers) {
            if (m.lat && m.lon) {
              newMarkers.push({ label: m.label, lat: m.lat, lon: m.lon })
              routeLats += m.lat
              routeLons += m.lon
              routePtsCount++
            } else if (m.query) {
              // Rate limit protection: delay before geocoding
              await new Promise(resolve => setTimeout(resolve, 800))
              const pc = await fetchCoordsForCity(`${m.query}, ${destination}`)
              if (pc) {
                newMarkers.push({ label: m.label, lat: pc[0], lon: pc[1] })
                routeLats += pc[0]
                routeLons += pc[1]
                routePtsCount++
              }
            }
          }
          newRoutes.push({ day: route.day, markers: newMarkers })
        }
        if (active) {
            setResolvedDailyRoutes(newRoutes)
            // Center map on the average of all POIs instead of just the city center
            if (routePtsCount > 0 && !travel_legs) {
                setCoords([routeLats / routePtsCount, routeLons / routePtsCount])
            }
        }
      } else {
        if (active) setResolvedDailyRoutes([])
      }
    }

    loadMapData()

    return () => {
      active = false
    }
  }, [destination])

  if (!coords) {
    return (
      <div style={{ width: '100%', height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', background: '#F5ECD2', color: '#8c7e6c', fontFamily: '"DM Sans", sans-serif', fontSize: '15px' }}>
        Loading map...
      </div>
    )
  }

  return (
    <div style={{ position: 'relative', width: '100%', height: '100%' }}>
      {/* Tourist map icon — top-left decorative badge */}
      <div className="no-print" style={{
        position: 'absolute', top: '10px', left: '10px', zIndex: 1000,
        background: 'rgba(255,255,255,0.95)',
        backdropFilter: 'blur(8px)',
        borderRadius: '16px',
        padding: '6px 12px 6px 8px',
        display: 'flex', alignItems: 'center', gap: '8px',
        boxShadow: '0 4px 16px rgba(0,0,0,0.15)',
        border: '1px solid rgba(255,255,255,0.8)',
      }}>
        <div style={{ width: '32px', height: '32px', borderRadius: '10px', overflow: 'hidden', boxShadow: '0 2px 8px rgba(0,0,0,0.1)' }}>
          <img src="/clay_map.jpg" alt="Map icon" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
        </div>
        <span style={{ fontFamily: 'var(--font-ui)', fontSize: '0.75rem', fontWeight: 800, color: '#37474F', letterSpacing: '0.5px', textTransform: 'uppercase' }}>Map</span>
      </div>
      <MapContainer 
        center={coords} 
        zoom={error ? 2 : 12} 
        scrollWheelZoom={true} 
        style={{ width: '100%', height: '100%', borderRadius: '24px', zIndex: 1 }}
      >
        <TileLayer
          attribution='&copy; <a href="https://www.esri.com/">Esri</a>'
          url="https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}"
        />
      
      {routeCoords.length > 1 && (
        <Polyline positions={routeCoords} color="#FF6B6B" weight={4} dashArray="10, 10" />
      )}

      {cityMarkers.length > 0 ? (
        cityMarkers.map((cm, i) => (
          <Marker key={`city-${i}`} position={cm.pos}>
            <Popup>
              <span style={{ fontFamily: '"DM Sans", sans-serif', fontWeight: 600 }}>{cm.name} (Center)</span>
            </Popup>
          </Marker>
        ))
      ) : (
        <Marker position={coords}>
          <Popup>
            <span style={{ fontFamily: '"DM Sans", sans-serif', fontWeight: 600 }}>{destination} (Center)</span>
          </Popup>
        </Marker>
      )}

      {/* Daily Routes (Polylines + Markers) */}
      {resolvedDailyRoutes.map((route, idx) => {
        const positions = route.markers.map(m => [m.lat, m.lon] as [number, number])
        const color = ['#4CAF50', '#2196F3', '#9C27B0', '#FF9800', '#F44336'][idx % 5]
        return (
          <FeatureGroup key={`route-${route.day}`}>
            {positions.length > 1 && (
              <Polyline positions={positions} color={color} weight={3} opacity={0.7} />
            )}
            {route.markers.map((m, i) => (
              <Marker key={`day-${route.day}-m-${i}`} position={[m.lat, m.lon]}>
                <Popup>
                  <span style={{ fontFamily: '"DM Sans", sans-serif', fontWeight: 600, color }}>{m.label}</span>
                </Popup>
              </Marker>
            ))}
          </FeatureGroup>
        )
      })}

      {/* Fallback markers if daily_routes is not provided */}
      {daily_routes.length === 0 && markers.filter(m => m.lat && m.lon).map((m, i) => (
        <Marker key={`fallback-m-${i}`} position={[m.lat as number, m.lon as number]}>
          <Popup>
            <span style={{ fontFamily: '"DM Sans", sans-serif', fontWeight: 600 }}>{m.label}</span>
          </Popup>
        </Marker>
      ))}
    </MapContainer>
      <div style={{ position: 'absolute', bottom: '16px', right: '16px', zIndex: 1000 }}>
        {(() => {
          let mapLink = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(destination)}`
          
          if (resolvedDailyRoutes.length > 0) {
            const pts = resolvedDailyRoutes.flatMap(r => r.markers)
            if (pts.length > 0) {
              // Create a directions URL
              const origin = pts[0]
              const dest = pts[pts.length - 1]
              const waypoints = pts.slice(1, -1).map(p => `${p.lat},${p.lon}`).join('|')
              mapLink = `https://www.google.com/maps/dir/?api=1&origin=${origin.lat},${origin.lon}&destination=${dest.lat},${dest.lon}${waypoints ? `&waypoints=${waypoints}` : ''}&travelmode=walking`
            }
          }

          return (
            <a 
              href={mapLink} 
              target="_blank" 
              rel="noopener noreferrer"
              className="btn btn-primary"
              style={{ padding: '8px 16px', fontSize: '13px', borderRadius: '12px', boxShadow: '0 4px 6px rgba(0,0,0,0.1)' }}
            >
              🗺️ Open in Google Maps
            </a>
          )
        })()}
      </div>
    </div>
  )
}
