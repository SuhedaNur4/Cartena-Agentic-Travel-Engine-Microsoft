import React from 'react'
import type { TravelLeg } from '../../types/itinerary'

interface TransportCardProps {
  leg: TravelLeg
}

export function TransportCard({ leg }: TransportCardProps) {
  const getIcon = (mode: string) => {
    const m = mode.toLowerCase()
    if (m === 'flight' || m === 'plane') return '✈️'
    if (m === 'train') return '🚆'
    if (m === 'bus') return '🚌'
    if (m === 'car' || m === 'drive') return '🚗'
    if (m === 'boat' || m === 'ferry') return '⛴️'
    return '🗺️'
  }

  const icon = getIcon(leg.transport_mode)

  return (
    <div style={{
      display: 'flex',
      flexDirection: 'column',
      alignItems: 'center',
      margin: 'var(--space-8) 0',
      position: 'relative'
    }}>
      {/* Dashed connector line */}
      <div style={{
        position: 'absolute',
        top: '-24px',
        bottom: '-24px',
        width: '2px',
        borderLeft: '2px dashed var(--color-border)',
        zIndex: 0
      }} />

      {/* The card itself */}
      <div style={{
        background: 'var(--color-surface)',
        border: '1px solid var(--color-border)',
        borderRadius: 'var(--radius-lg)',
        padding: 'var(--space-4) var(--space-6)',
        display: 'flex',
        alignItems: 'center',
        gap: 'var(--space-4)',
        boxShadow: '0 4px 6px -1px rgba(0, 0, 0, 0.05), 0 2px 4px -1px rgba(0, 0, 0, 0.03)',
        position: 'relative',
        zIndex: 1,
        minWidth: '320px'
      }}>
        <div style={{
          fontSize: 'var(--text-3xl)',
          background: 'var(--color-surface-2)',
          width: '48px',
          height: '48px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          borderRadius: '50%'
        }}>
          {icon}
        </div>
        
        <div style={{ flex: 1 }}>
          <div style={{ fontSize: 'var(--text-xs)', textTransform: 'uppercase', letterSpacing: '0.05em', color: 'var(--color-text-muted)', fontWeight: 600, marginBottom: '2px' }}>
            Travel Transition
          </div>
          <div style={{ fontWeight: 600, color: 'var(--color-text)', display: 'flex', alignItems: 'center', gap: '8px' }}>
            {leg.from_destination} 
            <span style={{ color: 'var(--color-text-muted)' }}>→</span> 
            {leg.to_destination}
          </div>
          <div style={{ fontSize: 'var(--text-sm)', color: 'var(--color-text-secondary)', marginTop: '2px' }}>
            <span style={{ textTransform: 'capitalize' }}>{leg.transport_mode}</span>
            {leg.departure_airport && leg.arrival_airport && (
              <span> • {leg.departure_airport} to {leg.arrival_airport}</span>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
