import type { TravelLeg } from '../../types/itinerary'

interface TransportCardProps {
  leg: TravelLeg
  legNumber?: number
}

export function TransportCard({ leg, legNumber }: TransportCardProps) {
  const getTransportDetails = (mode: string) => {
    const m = mode.toLowerCase()
    if (m === 'flight' || m === 'plane') {
      return { icon: '✈️', label: 'Flight', desc: 'Direct / Connecting Air Travel', color: '#38BDF8', bg: 'rgba(56, 189, 248, 0.1)' }
    }
    if (m === 'train') {
      return { icon: '🚆', label: 'High-speed Train', desc: 'Rail Express Transit', color: '#34D399', bg: 'rgba(52, 211, 153, 0.1)' }
    }
    if (m === 'bus') {
      return { icon: '🚌', label: 'Express Bus', desc: 'Highway / Regional Coach', color: '#FBBF24', bg: 'rgba(251, 191, 36, 0.1)' }
    }
    if (m === 'car' || m === 'drive') {
      return { icon: '🚗', label: 'Car / Road Trip', desc: 'Scenic Drive / Rental', color: '#F472B6', bg: 'rgba(244, 114, 182, 0.1)' }
    }
    if (m === 'boat' || m === 'ferry') {
      return { icon: '⛴️', label: 'Ferry / Boat', desc: 'Maritime Crossing', color: '#818CF8', bg: 'rgba(129, 140, 248, 0.1)' }
    }
    return { icon: '✨', label: 'Inter-city Transit', desc: 'Optimal Route Connection', color: '#14B8A6', bg: 'rgba(20, 184, 166, 0.1)' }
  }

  const info = getTransportDetails(leg.transport_mode)

  return (
    <div
      style={{
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        margin: '28px 0',
        position: 'relative',
        width: '100%',
      }}
    >
      {/* Dashed Connector Line */}
      <div
        style={{
          position: 'absolute',
          top: '-28px',
          bottom: '-28px',
          width: '2px',
          borderLeft: '2px dashed var(--color-surface-3, #E2E8F0)',
          zIndex: 0,
        }}
      />

      {/* Transport Card */}
      <div
        style={{
          background: 'var(--color-surface-1, #FFFFFF)',
          border: '1.5px solid var(--color-surface-3, #E2E8F0)',
          borderRadius: '20px',
          padding: '16px 24px',
          display: 'flex',
          alignItems: 'center',
          gap: '18px',
          boxShadow: '0 8px 24px rgba(0, 0, 0, 0.04)',
          position: 'relative',
          zIndex: 1,
          maxWidth: '520px',
          width: '100%',
          transition: 'all 0.2s ease',
        }}
      >
        <div
          style={{
            fontSize: '1.6rem',
            background: info.bg,
            width: '52px',
            height: '52px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            borderRadius: '16px',
            flexShrink: 0,
          }}
        >
          {info.icon}
        </div>

        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '2px' }}>
            <span
              style={{
                fontSize: '0.72rem',
                textTransform: 'uppercase',
                letterSpacing: '1px',
                color: 'var(--color-text-muted, #94A3B8)',
                fontWeight: 800,
              }}
            >
              {legNumber ? `Transit Leg ${legNumber}` : 'Route Transition'}
            </span>
            <span
              style={{
                fontSize: '0.72rem',
                fontWeight: 700,
                color: info.color,
                background: info.bg,
                padding: '2px 8px',
                borderRadius: '6px',
              }}
            >
              {info.label}
            </span>
          </div>

          <div
            style={{
              fontWeight: 800,
              fontSize: '1.05rem',
              color: 'var(--color-text, #0F172A)',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
            }}
          >
            <span>{leg.from_destination}</span>
            <span style={{ color: 'var(--color-primary, #0D9488)', fontSize: '0.9rem' }}>➔</span>
            <span>{leg.to_destination}</span>
          </div>

          <div
            style={{
              fontSize: '0.8rem',
              color: 'var(--color-text-secondary, #64748B)',
              marginTop: '3px',
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
            }}
          >
            <span>{info.desc}</span>
            {leg.departure_airport && leg.arrival_airport && (
              <span style={{ fontWeight: 600, color: 'var(--color-text, #0F172A)' }}>
                • ({leg.departure_airport} ➔ {leg.arrival_airport})
              </span>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
