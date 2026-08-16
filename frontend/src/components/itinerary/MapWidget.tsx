import { useEffect, useState } from 'react'
import { MapContainer, TileLayer, Marker, Popup, Polyline } from 'react-leaflet'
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
  markers?: { label: string, lat: number, lon: number }[]
  daily_routes?: { day: number, markers: { label: string, lat: number, lon: number }[] }[]
  travel_legs?: TravelLeg[]
}

export function MapWidget({ destination, markers = [], daily_routes = [], travel_legs }: MapWidgetProps) {
  const [coords, setCoords] = useState<[number, number] | null>(null)
  const [routeCoords, setRouteCoords] = useState<[number, number][]>([])
  const [cityMarkers, setCityMarkers] = useState<{name: string, pos: [number, number]}[]>([])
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
            setError('Konum bulunamadı.')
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
          setError('Konum bulunamadı.')
        }
      }
    }

    loadMapData()

    return () => {
      active = false
    }
  }, [destination])

  if (error) {
    return (
      <div style={{ width: '100%', height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', background: '#F5ECD2', color: '#8c7e6c', fontFamily: '"DM Sans", sans-serif', fontSize: '15px' }}>
        {error}
      </div>
    )
  }

  if (!coords) {
    return (
      <div style={{ width: '100%', height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', background: '#F5ECD2', color: '#8c7e6c', fontFamily: '"DM Sans", sans-serif', fontSize: '15px' }}>
        Loading map...
      </div>
    )
  }

  return (
    <MapContainer 
      center={coords} 
      zoom={12} 
      scrollWheelZoom={false} 
      style={{ width: '100%', height: '100%', borderRadius: '12px', zIndex: 1 }}
    >
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OSM</a>'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      
      {routeCoords.length > 1 && (
        <Polyline positions={routeCoords} color="#FF6B6B" weight={4} dashArray="10, 10" />
      )}

      {cityMarkers.length > 0 ? (
        cityMarkers.map((cm, i) => (
          <Marker key={`city-${i}`} position={cm.pos}>
            <Popup>
              <span style={{ fontFamily: '"DM Sans", sans-serif', fontWeight: 600 }}>{cm.name} (Merkez)</span>
            </Popup>
          </Marker>
        ))
      ) : (
        <Marker position={coords}>
          <Popup>
            <span style={{ fontFamily: '"DM Sans", sans-serif', fontWeight: 600 }}>{destination} (Merkez)</span>
          </Popup>
        </Marker>
      )}

      {/* Daily Routes (Polylines + Markers) */}
      {daily_routes.map((route, idx) => {
        const positions = route.markers.map(m => [m.lat, m.lon] as [number, number])
        const color = ['#4CAF50', '#2196F3', '#9C27B0', '#FF9800', '#F44336'][idx % 5]
        return (
          <div key={`route-${route.day}`}>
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
          </div>
        )
      })}

      {/* Fallback markers if daily_routes is not provided */}
      {daily_routes.length === 0 && markers.map((m, i) => (
        <Marker key={`fallback-m-${i}`} position={[m.lat, m.lon]}>
          <Popup>
            <span style={{ fontFamily: '"DM Sans", sans-serif', fontWeight: 600 }}>{m.label}</span>
          </Popup>
        </Marker>
      ))}
    </MapContainer>
  )
}
