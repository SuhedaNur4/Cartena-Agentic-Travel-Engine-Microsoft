import { useState, useEffect } from 'react'
import type { Day } from '../../types/itinerary'
import { DayEditor } from './DayEditor'
import { useUpdateDay } from '../../hooks/useUpdateDay'
import { useRegenerateDay } from '../../hooks/useRegenerateDay'

const TIME_SLOTS: { key: 'morning' | 'afternoon' | 'evening'; label: string }[] = [
  { key: 'morning',   label: 'Morning' },
  { key: 'afternoon', label: 'Afternoon' },
  { key: 'evening',   label: 'Evening' },
]

interface DayCardProps {
  day: Day
  index: number
  destination?: string
  itineraryId: string
}

function mapsUrl(location: string, destination?: string): string {
  const query = destination ? `${location}, ${destination}` : location
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(query)}`
}

function calcDistanceKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const R = 6371
  const dLat = (lat2 - lat1) * Math.PI / 180
  const dLon = (lon2 - lon1) * Math.PI / 180
  const a = Math.sin(dLat/2) * Math.sin(dLat/2) +
            Math.cos(lat1 * Math.PI / 180) * Math.cos(lat2 * Math.PI / 180) *
            Math.sin(dLon/2) * Math.sin(dLon/2)
  const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1-a))
  return R * c
}

function estimateTransit(distKm: number): { mode: string, icon: string, text: string } {
  if (distKm < 2.5) {
    const mins = Math.ceil((distKm / 5) * 60)
    return { mode: 'walk', icon: '🚶', text: `${mins} min walk` }
  } else {
    const mins = Math.ceil((distKm / 25) * 60)
    return { mode: 'transit', icon: '🚇', text: `${mins} min transit` }
  }
}

export function DayCard({ day: initialDay, destination, itineraryId }: DayCardProps) {
  const [day, setDay] = useState(initialDay)
  const [isEditing, setIsEditing] = useState(false)
  
  const { update, isUpdating, error: updateError } = useUpdateDay()
  const { regenerate, abort, isRegenerating, currentStage, error: regenError, regeneratedDay } = useRegenerateDay()

  useEffect(() => {
    return () => abort()
  }, [abort])

  useEffect(() => {
    if (regeneratedDay) {
      setDay(regeneratedDay)
    }
  }, [regeneratedDay])

  const handleSave = async (updatedDay: Day) => {
    try {
      await update(itineraryId, day.day_number, updatedDay)
      setDay(updatedDay)
      setIsEditing(false)
    } catch (e) {
      //
    }
  }

  const handleRegenerate = () => {
    regenerate(itineraryId, day.day_number)
  }

  return (
    <div style={{ display: 'flex', position: 'relative', width: '100%', paddingLeft: '80px' }}>
      
      {/* ── THE ROADMAP DOT ─────────────────────────────────────────────────── */}
      <div style={{ 
        position: 'absolute', 
        left: '27px', 
        top: '40px', 
        width: '32px', 
        height: '32px', 
        borderRadius: '50%', 
        background: '#FFFFFF', 
        border: '6px solid #FFD93D', 
        zIndex: 2,
        boxShadow: '0 4px 0 rgba(0,0,0,0.05)'
      }} />

      <div className="card" style={{ display: 'flex', flexDirection: 'column', position: 'relative', width: '100%', background: '#FFFFFF' }}>
        
        {/* Editorial Day Header */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-6)', marginBottom: 'var(--space-8)', paddingBottom: 'var(--space-6)', borderBottom: '2px dashed rgba(0,0,0,0.05)' }}>
          <div style={{ fontFamily: 'var(--font-editorial)', fontSize: '3.5rem', color: '#FF6B6B', fontWeight: 800, lineHeight: 0.8 }}>
            {String(day.day_number).padStart(2, '0')}
          </div>
          <div style={{ flex: 1 }}>
            <div style={{ fontFamily: 'var(--font-ui)', fontWeight: 700, fontSize: '0.875rem', color: 'var(--color-text-secondary)', letterSpacing: '2px', textTransform: 'uppercase', marginBottom: '4px' }}>
              Day {day.day_number}
            </div>
            <div style={{ fontFamily: 'var(--font-editorial)', fontSize: 'var(--text-3xl)', color: 'var(--color-text)', fontWeight: 700, letterSpacing: '-0.5px' }}>
              {day.title || 'Exploring'}
            </div>
          </div>
          
          <div className="no-print" style={{ display: 'flex', gap: '8px', alignSelf: 'center' }}>
            {!isEditing && !isRegenerating && (
              <>
                <button className="btn btn-secondary btn-sm" onClick={() => setIsEditing(true)}>Edit</button>
                <button className="btn btn-secondary btn-sm" onClick={handleRegenerate}>Regenerate</button>
              </>
            )}
            {isRegenerating && (
              <button className="btn btn-ghost btn-sm" style={{ color: 'var(--color-error)' }} onClick={abort}>Cancel</button>
            )}
          </div>
        </div>
        
        {regenError && (
          <div role="alert" style={{ padding: '12px', background: 'var(--color-error-bg)', color: 'var(--color-error)', fontSize: '14px', borderRadius: 'var(--radius-sm)', marginBottom: 'var(--space-4)', fontWeight: 600 }}>
            Regeneration error: {regenError}
          </div>
        )}

        {isRegenerating ? (
          <div style={{ padding: '40px 20px', textAlign: 'center' }}>
            <div className="spinner" style={{ margin: '0 auto', borderTopColor: 'var(--color-brand)' }} />
            <div style={{ marginTop: '16px', fontFamily: 'var(--font-ui)', fontSize: '16px', color: 'var(--color-text)', fontWeight: 600 }}>
              Curating new experience...
            </div>
            <div style={{ marginTop: '4px', fontFamily: 'var(--font-ui)', fontSize: '14px', color: 'var(--color-brand)', fontWeight: 700 }}>
              {currentStage}
            </div>
          </div>
        ) : isEditing ? (
          <div style={{ padding: '0 20px 20px' }}>
            <DayEditor 
              day={day} 
              onSave={handleSave} 
              onCancel={() => setIsEditing(false)} 
              isSaving={isUpdating} 
              error={updateError}
            />
          </div>
        ) : (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 'var(--space-8)' }}>
            
            {TIME_SLOTS.map(({ key, label }, idx) => {
              const slot = day[key]
              if (!slot?.description) return null
              
              let transitBadge = null
              if (idx < TIME_SLOTS.length - 1) {
                const nextKey = TIME_SLOTS[idx + 1].key
                const nextSlot = day[nextKey]
                if (slot.lat && slot.lon && nextSlot?.lat && nextSlot?.lon) {
                  const dist = calcDistanceKm(slot.lat, slot.lon, nextSlot.lat, nextSlot.lon)
                  if (dist > 0.1) {
                    const est = estimateTransit(dist)
                    transitBadge = (
                      <div style={{ 
                        position: 'absolute', right: '-16px', top: '50%', transform: 'translateY(-50%)', zIndex: 10,
                        background: 'var(--color-surface)', border: '1px solid var(--color-border)', 
                        borderRadius: 'var(--radius-pill)', padding: '4px 10px', fontSize: '12px',
                        fontWeight: 600, color: 'var(--color-text-secondary)', boxShadow: '0 2px 4px rgba(0,0,0,0.05)',
                        display: 'flex', alignItems: 'center', gap: '4px'
                      }}>
                        {est.icon} {est.text}
                      </div>
                    )
                  }
                }
              }

              return (
                <div key={key} className="day-card" style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)', background: 'var(--color-bg)', padding: 'var(--space-6)', borderRadius: 'var(--radius-md)', position: 'relative' }}>
                  {transitBadge}
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <div style={{ width: '12px', height: '12px', borderRadius: '50%', background: 'var(--color-brand)' }} />
                    <div style={{ fontFamily: 'var(--font-ui)', fontWeight: 700, fontSize: '0.875rem', color: 'var(--color-text-secondary)', textTransform: 'uppercase', letterSpacing: '1px' }}>
                      {label}
                    </div>
                  </div>
                  
                  <div style={{ fontFamily: 'var(--font-ui)', fontSize: '1rem', lineHeight: 1.6, color: 'var(--color-text)', fontWeight: 500 }}>
                    {slot.description}
                  </div>
                  
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', marginTop: 'auto', paddingTop: '16px' }}>
                    {slot.location && (
                      <a href={mapsUrl(slot.location, destination)} target="_blank" rel="noopener noreferrer" className="tag" style={{ background: '#FFFFFF', padding: '6px 16px', fontSize: '13px' }}>
                        <span style={{ color: 'var(--color-primary)' }}>📍</span> {slot.location}
                      </a>
                    )}
                    {slot.duration_estimate && (
                      <span className="tag" style={{ background: '#FFFFFF', padding: '6px 16px', fontSize: '13px' }}>
                        <span style={{ color: '#4CAF50' }}>⏱</span> {slot.duration_estimate}
                      </span>
                    )}
                    {slot.cost_estimate && (
                      <span className="tag" style={{ background: '#FFFFFF', padding: '6px 16px', fontSize: '13px' }}>
                        <span style={{ color: '#FFD93D' }}>💰</span> {slot.cost_estimate}
                      </span>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        )}

        {!isEditing && !isRegenerating && day.local_transport && (
          <div style={{ marginTop: 'var(--space-8)', padding: 'var(--space-5)', background: '#F8F9FA', borderRadius: 'var(--radius-md)', border: '1px solid #E9ECEF' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '8px' }}>
              <div style={{ fontFamily: 'var(--font-ui)', fontWeight: 700, fontSize: '0.875rem', color: 'var(--color-text)', letterSpacing: '2px', textTransform: 'uppercase' }}>
                🚇 Local Transport
              </div>
              <div style={{ background: '#E8F5E9', color: '#2E7D32', padding: '2px 8px', borderRadius: '4px', fontSize: '10px', fontWeight: 800, letterSpacing: '1px' }}>
                VERIFIED
              </div>
            </div>
            <div style={{ fontFamily: 'var(--font-ui)', fontSize: '0.95rem', lineHeight: 1.5, color: 'var(--color-text-secondary)', fontWeight: 500 }}>
              {day.local_transport}
            </div>
          </div>
        )}

        {!isEditing && !isRegenerating && (day.meals.breakfast || day.meals.lunch || day.meals.dinner) && (
          <div style={{ marginTop: 'var(--space-8)', paddingTop: 'var(--space-6)', borderTop: '2px dashed rgba(0,0,0,0.05)' }}>
            <div style={{ fontFamily: 'var(--font-ui)', fontWeight: 700, fontSize: '0.875rem', color: 'var(--color-text)', letterSpacing: '2px', textTransform: 'uppercase', marginBottom: 'var(--space-4)' }}>
              🍽️ Dining Recommendations
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 'var(--space-6)' }}>
              {(['breakfast', 'lunch', 'dinner'] as const).map((meal) => {
                const text = day.meals[meal]
                if (!text) return null
                return (
                  <div key={meal}>
                    <div style={{ fontFamily: 'var(--font-ui)', fontWeight: 700, fontSize: '0.75rem', color: 'var(--color-text-secondary)', textTransform: 'capitalize', marginBottom: '4px', letterSpacing: '1px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                      {meal}
                      <span style={{ background: '#FFF3E0', color: '#E65100', padding: '2px 6px', borderRadius: '4px', fontSize: '9px', fontWeight: 800 }}>AI SUGGESTION</span>
                    </div>
                    {day.meals[`${meal}_venue` as keyof typeof day.meals] && (
                      <div style={{ fontFamily: 'var(--font-ui)', fontWeight: 700, fontSize: '0.9rem', color: 'var(--color-brand)', marginBottom: '2px' }}>
                        {day.meals[`${meal}_venue` as keyof typeof day.meals]}
                      </div>
                    )}
                    <div style={{ fontFamily: 'var(--font-ui)', fontSize: '0.95rem', lineHeight: 1.5, color: 'var(--color-text)', fontWeight: 500 }}>
                      {text}
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
