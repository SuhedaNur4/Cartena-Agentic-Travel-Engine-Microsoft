import { useState } from 'react'
import type { Itinerary } from '../../types/itinerary'
import { DayCard } from './DayCard'
import { MapWidget } from './MapWidget'
import { TransportCard } from './TransportCard'

interface ItineraryViewProps {
  itinerary: Itinerary
  kbMiss?: boolean
  kbChunks?: number
}

export function ItineraryView({ itinerary }: ItineraryViewProps) {
  const [mapEnabled, setMapEnabled] = useState(false)
  const [isFavorite, setIsFavorite] = useState(itinerary.is_favorite)
  const [isToggling, setIsToggling] = useState(false)
  const [toastMsg, setToastMsg] = useState<{type: 'success' | 'error', text: string} | null>(null)

  const handleToggleFavorite = async () => {
    setIsToggling(true)
    setToastMsg(null)
    try {
      const res = await fetch(`/api/v1/itineraries/${itinerary.id}/toggle-favorite`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ is_favorite: !isFavorite })
      })
      if (res.ok) {
        setIsFavorite(!isFavorite)
        setToastMsg({ type: 'success', text: !isFavorite ? 'Added to favorites!' : 'Removed from favorites.' })
        setTimeout(() => setToastMsg(null), 3000)
      } else {
        setToastMsg({ type: 'error', text: 'Failed to update favorite status.' })
        setTimeout(() => setToastMsg(null), 3000)
      }
    } catch (err) {
      console.error(err)
      setToastMsg({ type: 'error', text: 'Network error.' })
      setTimeout(() => setToastMsg(null), 3000)
    } finally {
      setIsToggling(false)
    }
  }

  const handlePrint = () => window.print()

  const dailyRoutes = itinerary.days.map(day => {
    const dayMarkers = []
    if (day.morning.lat && day.morning.lon) dayMarkers.push({ label: `Day ${day.day_number}: ${day.morning.location || 'Morning'}`, lat: day.morning.lat, lon: day.morning.lon })
    if (day.afternoon.lat && day.afternoon.lon) dayMarkers.push({ label: `Day ${day.day_number}: ${day.afternoon.location || 'Afternoon'}`, lat: day.afternoon.lat, lon: day.afternoon.lon })
    if (day.evening.lat && day.evening.lon) dayMarkers.push({ label: `Day ${day.day_number}: ${day.evening.location || 'Evening'}`, lat: day.evening.lat, lon: day.evening.lon })
    return {
      day: day.day_number,
      markers: dayMarkers
    }
  }).filter(r => r.markers.length > 0)

  return (
    <div style={{ padding: 'var(--space-16) 0', background: 'var(--color-bg)', color: 'var(--color-text)', position: 'relative', width: '100%', minHeight: '100vh' }}>
      
      <div className="container" style={{ maxWidth: '900px' }}>
        
        {/* ── TOP NAV & HEADER ─────────────────────────────────────────────────── */}
        <div className="no-print" style={{ display: 'flex', justifyContent: 'flex-end', gap: '12px', position: 'relative', marginBottom: 'var(--space-8)' }}>
          {toastMsg && (
            <div style={{ position: 'absolute', top: '-40px', right: 0, background: toastMsg.type === 'success' ? '#4CAF50' : '#FF5252', color: '#fff', padding: '8px 16px', borderRadius: 'var(--radius-pill)', fontSize: 'var(--text-sm)', fontWeight: 600, animation: 'fade-up-bubbly 0.3s ease', zIndex: 10 }}>
              {toastMsg.text}
            </div>
          )}

          <button 
            onClick={handleToggleFavorite}
            disabled={isToggling}
            className="btn btn-secondary btn-sm"
            style={{ 
              background: isFavorite ? '#FFD93D' : '#FFFFFF', 
              borderColor: isFavorite ? '#FFD93D' : 'rgba(0,0,0,0.1)',
              display: 'flex', alignItems: 'center', gap: '8px'
            }}>
            <span style={{ fontSize: '16px' }}>{isFavorite ? '★' : '☆'}</span> {isFavorite ? 'Saved to Favorites' : 'Add to Favorites'}
          </button>
          <button onClick={handlePrint} className="btn btn-secondary btn-sm">🖨 Print</button>
        </div>

        <div style={{ textAlign: 'center', marginBottom: 'var(--space-16)', background: '#FFFFFF', padding: 'var(--space-8)', borderRadius: 'var(--radius-lg)', border: '2px solid rgba(0,0,0,0.1)', boxShadow: '0 8px 0 rgba(0,0,0,0.05)' }}>
          <div style={{ fontFamily: 'var(--font-ui)', fontWeight: 700, fontSize: '0.875rem', letterSpacing: '2px', textTransform: 'uppercase', color: '#FF6B6B' }}>
            {itinerary.duration_days} Days in
          </div>
          <h2 style={{ fontFamily: 'var(--font-editorial)', fontWeight: 800, fontSize: 'var(--text-6xl)', margin: '8px 0', color: 'var(--color-text)', lineHeight: 1.1 }}>
            {itinerary.destination}
          </h2>
        </div>

        {/* ── TRAVEL LEGS ──────────────────────────────────────────────────────── */}
        {itinerary.travel_legs && itinerary.travel_legs.length > 0 && (
          <div style={{ marginBottom: 'var(--space-16)' }}>
            <h3 style={{ fontFamily: 'var(--font-editorial)', fontSize: 'var(--text-3xl)', marginBottom: 'var(--space-4)', textAlign: 'center' }}>Travel Route</h3>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-2)' }}>
              {itinerary.travel_legs.map((leg, idx) => (
                <TransportCard key={idx} leg={leg} />
              ))}
            </div>
          </div>
        )}

        {/* ── ROADMAP TIMELINE ──────────────────────────────────────────────────── */}
        <div style={{ position: 'relative', padding: 'var(--space-8) 0' }}>
          {/* The central winding path line */}
          <div style={{ position: 'absolute', top: 0, bottom: 0, left: '40px', width: '6px', background: '#FFD93D', borderRadius: '3px', zIndex: 0 }} />

          <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-12)', position: 'relative', zIndex: 1 }}>
            {itinerary.days.map((day, i) => (
              <DayCard key={day.day_number} day={day} index={i} destination={itinerary.destination} itineraryId={itinerary.id} />
            ))}
          </div>
        </div>

        {/* ── ROUTE MAP ───────────────────────────────────────────────────────── */}
        <div className="no-print card" style={{ marginTop: 'var(--space-16)', padding: 0, display: 'grid', gridTemplateColumns: '1fr 1fr', overflow: 'hidden' }}>
          <div style={{ padding: 'var(--space-10)', display: 'flex', flexDirection: 'column', justifyContent: 'center' }}>
            <div style={{ fontFamily: 'var(--font-ui)', fontWeight: 700, fontSize: '0.875rem', letterSpacing: '2px', textTransform: 'uppercase', color: '#FF6B6B', marginBottom: '8px' }}>Route Map</div>
            <h3 style={{ fontSize: 'var(--text-4xl)', marginBottom: '16px' }}>Explore the map</h3>
            <p style={{ fontSize: '1rem', color: 'var(--color-text-secondary)', marginBottom: '24px' }}>
              Turn on the map to see all your activities pinned globally. Works with OpenStreetMap tiles.
            </p>
            <button 
              className={`btn ${mapEnabled ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setMapEnabled(!mapEnabled)}
              style={{ alignSelf: 'flex-start' }}
            >
              {mapEnabled ? 'Disable Map' : 'Enable Map'}
            </button>
          </div>
          
          <div style={{ position: 'relative', minHeight: '400px', background: '#F0F4FF', borderLeft: '2px solid rgba(0,0,0,0.1)' }}>
            {mapEnabled ? (
              <MapWidget destination={itinerary.destination.split(',')[0].trim()} daily_routes={dailyRoutes} travel_legs={itinerary.travel_legs} />
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', height: '100%', padding: 'var(--space-8)', textAlign: 'center', color: '#9CA3AF' }}>
                <div style={{ fontSize: '48px', marginBottom: '16px', opacity: 0.5 }}>🗺️</div>
                <div style={{ fontWeight: 600, color: 'var(--color-text-secondary)' }}>Map is resting.</div>
              </div>
            )}
          </div>
        </div>

      </div>
    </div>
  )
}
