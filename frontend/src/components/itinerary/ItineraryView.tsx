import { useState } from 'react'
import type { Itinerary } from '../../types/itinerary'
import { DayCard } from './DayCard'
import { PrintableView } from './PrintableView'

interface ItineraryViewProps {
  itinerary: Itinerary
  kbMiss?: boolean
  kbChunks?: number
}

export function ItineraryView({ itinerary }: ItineraryViewProps) {
  const [isFavorite, setIsFavorite] = useState(itinerary.is_favorite)
  const [isCompleted, setIsCompleted] = useState(itinerary.is_completed_trip || false)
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

  const handleToggleCompleted = async () => {
    setIsToggling(true)
    setToastMsg(null)
    try {
      const res = await fetch(`/api/v1/itineraries/${itinerary.id}/mark-completed`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ is_completed: !isCompleted })
      })
      if (res.ok) {
        setIsCompleted(!isCompleted)
        setToastMsg({ type: 'success', text: !isCompleted ? 'Marked as completed trip!' : 'Unmarked completed trip.' })
        setTimeout(() => setToastMsg(null), 3000)
      } else {
        setToastMsg({ type: 'error', text: 'Failed to update completed status.' })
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



  return (
    <>
      {/* ── PRINT VIEW ─────────────────────────────────────────────────────────── */}
      <PrintableView itinerary={itinerary} />

      {/* ── WEB VIEW ───────────────────────────────────────────────────────────── */}
      <div className="no-print" style={{ padding: 'var(--space-16) 0', background: 'var(--color-bg)', color: 'var(--color-text)', position: 'relative', width: '100%', minHeight: '100vh' }}>
        
        <div style={{ maxWidth: '1600px', margin: '0 auto', padding: '0 2rem' }}>
        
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
          
          <button 
            onClick={handleToggleCompleted}
            disabled={isToggling}
            style={{ 
              background: isCompleted ? '#4CAF50' : '#E0E5EC',
              color: isCompleted ? '#FFF' : '#4A5568',
              border: 'none',
              borderRadius: 'var(--radius-pill)',
              padding: '8px 16px',
              fontSize: '14px',
              fontWeight: 700,
              display: 'flex', 
              alignItems: 'center', 
              gap: '8px',
              cursor: 'pointer',
              boxShadow: isCompleted 
                ? 'inset 4px 4px 8px rgba(0,0,0,0.2), inset -4px -4px 8px rgba(255,255,255,0.4), 0 4px 10px rgba(76, 175, 80, 0.4)' 
                : '6px 6px 12px rgba(163,177,198,0.6), -6px -6px 12px rgba(255,255,255,0.8)',
              transition: 'all 0.3s ease',
              transform: isToggling ? 'scale(0.95)' : 'scale(1)'
            }}>
            <span style={{ 
              fontSize: '18px', 
              filter: isCompleted ? 'drop-shadow(0px 2px 2px rgba(0,0,0,0.2))' : 'none',
              transition: 'transform 0.5s cubic-bezier(0.34, 1.56, 0.64, 1)',
              transform: isCompleted ? 'rotate(360deg) scale(1.2)' : 'rotate(0deg) scale(1)'
            }}>
              {isCompleted ? '🌍' : '🗺️'}
            </span> 
            {isCompleted ? 'Trip Completed!' : 'Mark as Completed'}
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

        {/* ── ROADMAP TIMELINE ──────────────────────────────────────────────────── */}
        <div style={{ position: 'relative', padding: 'var(--space-8) 0' }}>
          {/* The central winding path line */}
          <div style={{ position: 'absolute', top: 0, bottom: 0, left: '40px', width: '6px', background: '#FFD93D', borderRadius: '3px', zIndex: 0 }} />

          <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-12)', position: 'relative', zIndex: 1 }}>
            {itinerary.days.map((day, i) => (
              <DayCard key={day.day_number} day={day} index={i} destination={itinerary.destination} itineraryId={itinerary.id} itineraryStartDate={itinerary.start_date} />
            ))}
          </div>
          </div>
        </div>
      </div>
    </>
  )
}
