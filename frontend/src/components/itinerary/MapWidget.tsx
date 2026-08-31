import { useEffect, useState } from 'react'
import { MapContainer, TileLayer, Marker, Popup, Polyline, FeatureGroup, useMap } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import L from 'leaflet'
import type { TravelLeg } from '../../types/itinerary'

// Fix standard Leaflet default icon URLs
delete (L.Icon.Default.prototype as any)._getIconUrl
L.Icon.Default.mergeOptions({
  iconRetinaUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-icon-2x.png',
  iconUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-icon.png',
  shadowUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-shadow.png',
})

// Instant fallback coordinates for major world travel destinations
const CITY_FALLBACK_COORDS: Record<string, [number, number]> = {
  // Japan & Asia
  tokyo: [35.6762, 139.6503],
  kyoto: [35.0116, 135.7681],
  osaka: [34.6937, 135.5023],
  bangkok: [13.7563, 100.5018],
  bali: [-8.4095, 115.1889],
  singapore: [1.3521, 103.8198],
  seoul: [37.5665, 126.9780],
  dubai: [25.2048, 55.2708],

  // Turkey & Mediterranean
  alacati: [38.2811, 26.3742],
  alaçatı: [38.2811, 26.3742],
  cesme: [38.3236, 26.3044],
  çeşme: [38.3236, 26.3044],
  kas: [36.2003, 29.6377],
  kaş: [36.2003, 29.6377],
  kemer: [36.6025, 30.5606],
  antalya: [36.8969, 30.7133],
  fethiye: [36.6217, 29.1164],
  bodrum: [37.0344, 27.4305],
  marmaris: [36.8550, 28.2742],
  bursa: [40.1885, 29.0610],
  izmir: [38.4237, 27.1428],
  istanbul: [41.0082, 28.9784],
  eskişehir: [39.7767, 30.5206],
  eskisehir: [39.7767, 30.5206],
  cappadocia: [38.6431, 34.8289],
  kapadokya: [38.6431, 34.8289],
  goreme: [38.6431, 34.8289],
  göreme: [38.6431, 34.8289],
  nevsehir: [38.6244, 34.7144],
  nevşehir: [38.6244, 34.7144],
  alanya: [36.5438, 31.9998],
  side: [36.7667, 31.3917],
  ankara: [39.9334, 32.8597],
  canakkale: [40.1553, 26.4142],
  çanakkale: [40.1553, 26.4142],
  trabzon: [41.0027, 39.7168],
  mardin: [37.3129, 40.7350],
  gaziantep: [37.0662, 37.3833],
  sanliurfa: [37.1674, 38.7955],
  şanlıurfa: [37.1674, 38.7955],

  // Europe
  paris: [48.8566, 2.3522],
  rome: [41.9028, 12.4964],
  london: [51.5074, -0.1278],
  munich: [48.1351, 11.5820],
  prague: [50.0755, 14.4378],
  belgrade: [44.7866, 20.4489],
  barcelona: [41.3851, 2.1734],
  berlin: [52.5200, 13.4050],
  amsterdam: [52.3676, 4.9041],
  vienna: [48.2082, 16.3738],
  lyon: [45.7640, 4.8357],
  athens: [37.9838, 23.7275],
  santorini: [36.3932, 25.4615],
  lisbon: [38.7223, -9.1393],
  madrid: [40.4168, -3.7038],
  venice: [45.4408, 12.3155],
  florence: [43.7696, 11.2558],
  milan: [45.4642, 9.1900],
  dubrovnik: [42.6507, 18.0944],
  budapest: [47.4979, 19.0402],
  edinburgh: [55.9533, -3.1883],
  glasgow: [55.8642, -4.2518],
  dublin: [53.3498, -6.2603],
  manchester: [53.4808, -2.2426],
  seville: [37.3891, -5.9845],
  valencia: [39.4699, -0.3763],
  porto: [41.1579, -8.6291],
  zurich: [47.3769, 8.5417],
  geneva: [46.2044, 6.1432],
  stockholm: [59.3293, 18.0686],
  oslo: [59.9139, 10.7522],
  copenhagen: [55.6761, 12.5683],
  helsinki: [60.1699, 24.9384],
  warsaw: [52.2297, 21.0122],
  krakow: [50.0647, 19.9450],

  // Americas & Africa
  'new york': [40.7128, -74.0060],
  'san francisco': [37.7749, -122.4194],
  'los angeles': [34.0522, -118.2437],
  chicago: [41.8781, -87.6298],
  miami: [25.7617, -80.1918],
  cairo: [30.0444, 31.2357],
  'cape town': [-33.9249, 18.4241],
  nairobi: [-1.2921, 36.8219],
  marrakech: [31.6295, -7.9811],
  sydney: [-33.8688, 151.2093],
}

function getInitialCityCoords(city: string): [number, number] | null {
  const norm = city.toLowerCase().split(',')[0].trim()
  return CITY_FALLBACK_COORDS[norm] || null
}

function createNumberedPin(num: number, color: string) {
  return L.divIcon({
    className: 'custom-pin-marker',
    html: `
      <div style="
        background: ${color};
        color: #FFFFFF;
        width: 28px;
        height: 28px;
        border-radius: 50%;
        display: flex;
        align-items: center;
        justify-content: center;
        font-weight: 800;
        font-size: 13px;
        box-shadow: 0 3px 8px rgba(0,0,0,0.3);
        border: 2px solid #FFFFFF;
      ">
        ${num}
      </div>
    `,
    iconSize: [28, 28],
    iconAnchor: [14, 14],
    popupAnchor: [0, -14],
  })
}

function MapAutoRecenter({ coords, bounds }: { coords: [number, number]; bounds?: [number, number][] }) {
  const map = useMap()
  useEffect(() => {
    map.invalidateSize()
    if (bounds && bounds.length > 1) {
      try {
        map.fitBounds(bounds, { padding: [40, 40], maxZoom: 15 })
      } catch {
        map.setView(coords, 13)
      }
    } else if (bounds && bounds.length === 1) {
      map.setView(bounds[0], 14)
    } else if (coords && typeof coords[0] === 'number' && typeof coords[1] === 'number' && !isNaN(coords[0]) && !isNaN(coords[1])) {
      map.setView(coords, 13)
    }
  }, [coords, bounds, map])
  return null
}

interface MapWidgetProps {
  destination: string
  markers?: { label: string; query?: string; lat?: number; lon?: number }[]
  daily_routes?: { day: number; markers: { label: string; query?: string; lat?: number; lon?: number }[] }[]
  travel_legs?: TravelLeg[]
}

export function MapWidget({ destination, markers = [], daily_routes = [], travel_legs }: MapWidgetProps) {
  const primaryCity = destination.split(',')[0].trim()
  const isValidCoord = (lat?: number, lon?: number) => typeof lat === 'number' && typeof lon === 'number' && !isNaN(lat) && !isNaN(lon)
  
  // Find first marker with valid lat/lon if available
  const firstMarkerWithCoords = daily_routes.flatMap(r => r.markers).find(m => isValidCoord(m.lat, m.lon)) || markers.find(m => isValidCoord(m.lat, m.lon))
  const cityFallback = getInitialCityCoords(primaryCity)
  const initialCoord = (firstMarkerWithCoords && isValidCoord(firstMarkerWithCoords.lat, firstMarkerWithCoords.lon))
    ? [firstMarkerWithCoords.lat!, firstMarkerWithCoords.lon!] as [number, number]
    : (cityFallback || [55.9533, -3.1883])

  const [coords, setCoords] = useState<[number, number]>(initialCoord)
  const [routeCoords, setRouteCoords] = useState<[number, number][]>([])
  const [cityMarkers, setCityMarkers] = useState<{ name: string; pos: [number, number] }[]>([])
  const [resolvedDailyRoutes, setResolvedDailyRoutes] = useState<{ day: number; markers: { label: string; lat: number; lon: number }[] }[]>([])

  useEffect(() => {
    let active = true

    const fetchCoordsForCity = async (city: string): Promise<[number, number] | null> => {
      const offline = getInitialCityCoords(city)
      if (offline) return offline

      try {
        const query = encodeURIComponent(city)
        const res = await fetch(`https://nominatim.openstreetmap.org/search?format=json&q=${query}&limit=1`, {
          headers: {
            'Accept-Language': 'en-US,en;q=0.9',
            'User-Agent': 'Cartena/1.0 (contact@cartena.app)',
          },
        })
        if (!res.ok) return offline
        const data = await res.json()
        if (data && data.length > 0) {
          return [parseFloat(data[0].lat), parseFloat(data[0].lon)]
        }
      } catch {
        // network error
      }
      return offline
    }

    const loadMapData = async () => {
      // 1. Multi-city routes with travel legs
      if (travel_legs && travel_legs.length > 0) {
        const uniqueCities = Array.from(
          new Set([
            ...travel_legs.map((l) => l.from_destination),
            ...travel_legs.map((l) => l.to_destination),
          ])
        )

        const resolvedCities: { name: string; pos: [number, number] }[] = []
        for (const city of uniqueCities) {
          const c = await fetchCoordsForCity(city)
          if (c) resolvedCities.push({ name: city, pos: c })
        }

        if (active && resolvedCities.length > 0) {
          setCityMarkers(resolvedCities)
          setRouteCoords(resolvedCities.map((c) => c.pos))
          setCoords(resolvedCities[0].pos)
        }
        return
      }

      // 2. Daily routes with activity & dining markers
      if (daily_routes && daily_routes.length > 0) {
        const baseCoord = (await fetchCoordsForCity(primaryCity)) || getInitialCityCoords(primaryCity)
        let routeLats = 0
        let routeLons = 0
        let routePtsCount = 0
        const newRoutes = []

        for (const route of daily_routes) {
          const newMarkers = []
          for (let mIdx = 0; mIdx < route.markers.length; mIdx++) {
            const m = route.markers[mIdx]
            if (isValidCoord(m.lat, m.lon)) {
              newMarkers.push({ label: m.label, lat: m.lat!, lon: m.lon! })
              routeLats += m.lat!
              routeLons += m.lon!
              routePtsCount++
            } else if (m.query) {
              let pc: [number, number] | null = null
              try {
                pc = await fetchCoordsForCity(`${m.query}, ${primaryCity}`)
              } catch {
                pc = null
              }

              if (pc && isValidCoord(pc[0], pc[1])) {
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
          if (routePtsCount > 0 && !travel_legs) {
            setCoords([routeLats / routePtsCount, routeLons / routePtsCount])
          } else if (baseCoord) {
            setCoords(baseCoord)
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
  }, [destination, daily_routes, markers, travel_legs])

  const colors = ['#F59E0B', '#3B82F6', '#8B5CF6'] // Morning (Amber), Afternoon (Blue), Evening (Purple)

  return (
    <div style={{ position: 'relative', width: '100%', height: '100%' }}>
      {/* Tourist map icon — top-left decorative badge */}
      <div
        className="no-print"
        style={{
          position: 'absolute',
          top: '10px',
          left: '10px',
          zIndex: 1000,
          background: 'rgba(255,255,255,0.95)',
          backdropFilter: 'blur(8px)',
          borderRadius: '16px',
          padding: '6px 12px 6px 8px',
          display: 'flex',
          alignItems: 'center',
          gap: '8px',
          boxShadow: '0 4px 16px rgba(0,0,0,0.15)',
          border: '1px solid rgba(255,255,255,0.8)',
        }}
      >
        <div style={{ width: '32px', height: '32px', borderRadius: '10px', overflow: 'hidden', boxShadow: '0 2px 8px rgba(0,0,0,0.1)' }}>
          <img src="/clay_map.jpg" alt="Map icon" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
        </div>
        <span style={{ fontFamily: 'var(--font-ui)', fontSize: '0.75rem', fontWeight: 800, color: '#37474F', letterSpacing: '0.5px', textTransform: 'uppercase' }}>
          Map
        </span>
      </div>

      <MapContainer
        center={coords}
        zoom={13}
        scrollWheelZoom={true}
        style={{ width: '100%', height: '100%', borderRadius: '24px', zIndex: 1 }}
      >
        <MapAutoRecenter
          coords={coords}
          bounds={
            resolvedDailyRoutes.length > 0
              ? resolvedDailyRoutes.flatMap((r) => r.markers.map((m) => [m.lat, m.lon] as [number, number]))
              : undefined
          }
        />

        <TileLayer
          attribution='&copy; <a href="https://www.esri.com/">Esri</a>'
          url="https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}"
        />

        {routeCoords.length > 1 && (
          <Polyline positions={routeCoords} color="#FF6B6B" weight={4} dashArray="10, 10" />
        )}

        {cityMarkers.length > 0 &&
          cityMarkers.map((cm, i) => (
            <Marker key={`city-${i}`} position={cm.pos}>
              <Popup>
                <span style={{ fontFamily: '"DM Sans", sans-serif', fontWeight: 600 }}>{cm.name}</span>
              </Popup>
            </Marker>
          ))}

        {/* Daily Routes (Polylines + Numbered Markers) */}
        {resolvedDailyRoutes.map((route) => {
          const positions = route.markers.map((m) => [m.lat, m.lon] as [number, number])
          return (
            <FeatureGroup key={`route-${route.day}`}>
              {positions.length > 1 && (
                <Polyline positions={positions} color="#0D9488" weight={4} opacity={0.8} dashArray="6, 6" />
              )}
              {route.markers.map((m, i) => (
                <Marker
                  key={`day-${route.day}-m-${i}`}
                  position={[m.lat, m.lon]}
                  icon={createNumberedPin(i + 1, colors[i % colors.length])}
                >
                  <Popup>
                    <div style={{ fontFamily: '"DM Sans", sans-serif', padding: '4px' }}>
                      <span style={{ fontWeight: 800, color: colors[i % colors.length], fontSize: '0.85rem' }}>
                        {m.label.startsWith('Breakfast:')
                          ? '🥐 Breakfast'
                          : m.label.startsWith('Lunch:')
                          ? '🍱 Lunch'
                          : m.label.startsWith('Dinner:')
                          ? '🍷 Dinner'
                          : m.label.startsWith('Morning:')
                          ? '🌅 Morning'
                          : m.label.startsWith('Afternoon:')
                          ? '☀️ Afternoon'
                          : m.label.startsWith('Evening:')
                          ? '🌙 Evening'
                          : `📍 Stop ${i + 1}`}
                      </span>
                      <div style={{ fontWeight: 600, fontSize: '0.9rem', color: '#0F172A', marginTop: '2px' }}>
                        {m.label.replace(/^(?:Morning|Afternoon|Evening|Breakfast|Lunch|Dinner):\s*/, '')}
                      </div>
                    </div>
                  </Popup>
                </Marker>
              ))}
            </FeatureGroup>
          )
        })}

        {/* Fallback markers if daily_routes is not provided */}
        {daily_routes.length === 0 &&
          markers.filter((m) => m.lat && m.lon).map((m, i) => (
            <Marker key={`fallback-m-${i}`} position={[m.lat as number, m.lon as number]}>
              <Popup>
                <span style={{ fontFamily: '"DM Sans", sans-serif', fontWeight: 600 }}>{m.label}</span>
              </Popup>
            </Marker>
          ))}
      </MapContainer>

      {/* Direct Google Maps Direction Link */}
      <div style={{ position: 'absolute', bottom: '16px', right: '16px', zIndex: 1000 }}>
        {(() => {
          let mapLink = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(primaryCity)}`

          if (resolvedDailyRoutes.length > 0) {
            const pts = resolvedDailyRoutes.flatMap((r) => r.markers)
            if (pts.length > 0) {
              const origin = pts[0]
              const dest = pts[pts.length - 1]
              const waypoints = pts.slice(1, -1).map((p) => `${p.lat},${p.lon}`).join('|')
              mapLink = `https://www.google.com/maps/dir/?api=1&origin=${origin.lat},${origin.lon}&destination=${dest.lat},${dest.lon}${waypoints ? `&waypoints=${waypoints}` : ''}&travelmode=walking`
            }
          }

          return (
            <a
              href={mapLink}
              target="_blank"
              rel="noopener noreferrer"
              className="btn btn-primary"
              style={{
                padding: '8px 16px',
                fontSize: '13px',
                borderRadius: '12px',
                boxShadow: '0 4px 6px rgba(0,0,0,0.1)',
                display: 'inline-flex',
                alignItems: 'center',
                gap: '6px',
              }}
            >
              <span>🗺️</span> Open in Google Maps
            </a>
          )
        })()}
      </div>
    </div>
  )
}
