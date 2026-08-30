import { useState } from 'react'
import type { Itinerary } from '../../types/itinerary'
import { DayCard } from './DayCard'
import { TransportCard } from './TransportCard'
import { PrintableView } from './PrintableView'
import {
  toggleFavorite as apiToggleFavorite,
  markCompleted as apiMarkCompleted,
} from '../../services/api'

interface ItineraryViewProps {
  itinerary: Itinerary
  kbMiss?: boolean
  kbChunks?: number
}

export function ItineraryView({ itinerary }: ItineraryViewProps) {
  const [isFavorite, setIsFavorite] = useState(itinerary.is_favorite)
  const [isCompleted, setIsCompleted] = useState(itinerary.is_completed_trip || false)
  const [isToggling, setIsToggling] = useState(false)
  const [toastMsg, setToastMsg] = useState<{ type: 'success' | 'error'; text: string } | null>(null)

  const showToast = (text: string, type: 'success' | 'error' = 'success') => {
    setToastMsg({ text, type })
    setTimeout(() => setToastMsg(null), 3000)
  }

  const handleToggleFavorite = async () => {
    setIsToggling(true)
    try {
      await apiToggleFavorite(itinerary.id, !isFavorite)
      setIsFavorite(!isFavorite)
      showToast(!isFavorite ? '⭐ Added to Saved Trips!' : 'Removed from Saved Trips.')
    } catch {
      showToast('Failed to update favorite status.', 'error')
    } finally {
      setIsToggling(false)
    }
  }

  const handleToggleCompleted = async () => {
    setIsToggling(true)
    try {
      await apiMarkCompleted(itinerary.id, !isCompleted)
      setIsCompleted(!isCompleted)
      showToast(!isCompleted ? '🎉 Marked as Completed Trip!' : 'Unmarked completed status.')
    } catch {
      showToast('Failed to update trip completion.', 'error')
    } finally {
      setIsToggling(false)
    }
  }

  const handlePrint = () => window.print()

  return (
    <>
      {/* ── PRINT VIEW ─────────────────────────────────────────────────────── */}
      <PrintableView itinerary={itinerary} />

      {/* ── WEB VIEW ───────────────────────────────────────────────────────── */}
      <div
        className="no-print"
        style={{
          padding: '40px 0 80px',
          background: 'var(--color-bg, #FAF8F5)',
          color: 'var(--color-text, #0F172A)',
          minHeight: '100vh',
          width: '100%',
        }}
      >
        <div style={{ maxWidth: '1440px', margin: '0 auto', padding: '0 24px' }}>
          {/* Toast Notification */}
          {toastMsg && (
            <div
              style={{
                position: 'fixed',
                top: '24px',
                right: '24px',
                background: toastMsg.type === 'success' ? '#15803D' : '#DC2626',
                color: '#FFFFFF',
                padding: '10px 20px',
                borderRadius: '999px',
                fontSize: '0.9rem',
                fontWeight: 700,
                boxShadow: '0 8px 24px rgba(0,0,0,0.15)',
                zIndex: 9999,
                animation: 'fade-up 0.2s ease',
              }}
            >
              {toastMsg.text}
            </div>
          )}

          {/* ── TOP ACTION BAR ───────────────────────────────────────────────── */}
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              flexWrap: 'wrap',
              gap: '12px',
              marginBottom: '32px',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
              <span
                style={{
                  background: 'var(--color-primary, #0D9488)',
                  color: '#FFFFFF',
                  padding: '4px 12px',
                  borderRadius: '999px',
                  fontSize: '0.78rem',
                  fontWeight: 800,
                  letterSpacing: '0.5px',
                  textTransform: 'uppercase',
                }}
              >
                {itinerary.budget.toUpperCase()} BUDGET
              </span>

              {itinerary.start_date && (
                <span
                  style={{
                    background: 'var(--color-surface-2, #FFFFFF)',
                    border: '1px solid var(--color-surface-3, #E2E8F0)',
                    padding: '4px 12px',
                    borderRadius: '999px',
                    fontSize: '0.78rem',
                    fontWeight: 700,
                    color: 'var(--color-text-secondary, #64748B)',
                  }}
                >
                  📅 {new Date(itinerary.start_date).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })}
                </span>
              )}
            </div>

            {/* Action Buttons */}
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <button
                type="button"
                onClick={handleToggleFavorite}
                disabled={isToggling}
                className="btn btn-secondary btn-sm"
                style={{
                  background: isFavorite ? '#FFD93D' : '#FFFFFF',
                  borderColor: isFavorite ? '#FFD93D' : 'rgba(0,0,0,0.1)',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '8px',
                  fontWeight: 700,
                }}
              >
                <span style={{ fontSize: '16px' }}>{isFavorite ? '★' : '☆'}</span>{' '}
                {isFavorite ? 'Saved to Favorites' : 'Add to Favorites'}
              </button>

              <button
                type="button"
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
                  transform: isToggling ? 'scale(0.95)' : 'scale(1)',
                }}
              >
                <span
                  style={{
                    fontSize: '18px',
                    filter: isCompleted ? 'drop-shadow(0px 2px 2px rgba(0,0,0,0.2))' : 'none',
                    transition: 'transform 0.5s cubic-bezier(0.34, 1.56, 0.64, 1)',
                    transform: isCompleted ? 'rotate(360deg) scale(1.2)' : 'rotate(0deg) scale(1)',
                  }}
                >
                  {isCompleted ? '🌍' : '🗺️'}
                </span>
                {isCompleted ? 'Trip Completed!' : 'Mark as Completed'}
              </button>

              <button
                type="button"
                onClick={handlePrint}
                className="btn btn-secondary btn-sm"
                style={{ display: 'flex', alignItems: 'center', gap: '6px', fontWeight: 700 }}
              >
                🖨 Print
              </button>
            </div>
          </div>

          {/* ── HERO BANNER ──────────────────────────────────────────────────── */}
          <div
            style={{
              textAlign: 'center',
              marginBottom: '48px',
              background: '#FFFFFF',
              padding: 'clamp(28px, 4vw, 48px)',
              borderRadius: '32px',
              border: '1px solid var(--color-surface-3, #E2E8F0)',
              boxShadow: '0 12px 40px rgba(0,0,0,0.04)',
            }}
          >
            <div
              style={{
                fontSize: '0.9rem',
                fontWeight: 800,
                letterSpacing: '2px',
                textTransform: 'uppercase',
                color: 'var(--color-primary, #0D9488)',
                marginBottom: '8px',
              }}
            >
              {itinerary.duration_days} Days Tailored Journey
            </div>
            <h1
              style={{
                fontSize: 'clamp(2.4rem, 6vw, 4.2rem)',
                fontWeight: 800,
                margin: '0 0 16px',
                color: '#0F172A',
                letterSpacing: '-1.5px',
                lineHeight: 1.1,
              }}
            >
              {itinerary.destination}
            </h1>

            {itinerary.interests && itinerary.interests.length > 0 && (
              <div style={{ display: 'flex', justifyContent: 'center', gap: '8px', flexWrap: 'wrap' }}>
                {itinerary.interests.map((interest) => (
                  <span
                    key={interest}
                    style={{
                      background: 'var(--color-surface-2, #F1F5F9)',
                      padding: '4px 12px',
                      borderRadius: '999px',
                      fontSize: '0.82rem',
                      fontWeight: 600,
                      color: '#475569',
                      textTransform: 'capitalize',
                    }}
                  >
                    {interest}
                  </span>
                ))}
              </div>
            )}
          </div>

          {/* ── INTER-CITY TRAVEL LEGS (IF MULTI-CITY) ───────────────────────── */}
          {itinerary.travel_legs && itinerary.travel_legs.length > 0 && (
            <div style={{ marginBottom: '36px' }}>
              <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
                {itinerary.travel_legs.map((leg, i) => (
                  <TransportCard key={`${leg.from_destination}-${leg.to_destination}-${i}`} leg={leg} legNumber={i + 1} />
                ))}
              </div>
            </div>
          )}

          {/* ── TIMELINE ROADMAP ─────────────────────────────────────────────── */}
          <div style={{ position: 'relative', padding: '16px 0' }}>
            {/* The vertical winding path line */}
            <div
              style={{
                position: 'absolute',
                top: 0,
                bottom: 0,
                left: '33px',
                width: '4px',
                background: 'linear-gradient(to bottom, var(--color-primary, #0D9488) 0%, #F59E0B 100%)',
                borderRadius: '4px',
                zIndex: 0,
              }}
            />

            <div style={{ display: 'flex', flexDirection: 'column', position: 'relative', zIndex: 1 }}>
              {itinerary.days.map((day, i) => (
                <DayCard
                  key={day.day_number}
                  day={day}
                  index={i}
                  destination={itinerary.destination}
                  itineraryId={itinerary.id}
                  itineraryStartDate={itinerary.start_date}
                />
              ))}
            </div>
          </div>
        </div>
      </div>
    </>
  )
}
