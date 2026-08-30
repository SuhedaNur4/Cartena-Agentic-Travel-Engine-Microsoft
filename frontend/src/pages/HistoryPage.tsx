import { useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useItineraryHistory } from '../hooks/useItineraryHistory'
import { Skeleton } from '../components/ui/Skeleton'
import { EmptyState } from '../components/ui/EmptyState'

const BUDGET_LABELS: Record<string, string> = {
  low: 'Budget', medium: 'Mid-range', high: 'Luxury', luxury: 'Ultra',
}

export function HistoryPage() {
  const { history, historyLoading } = useItineraryHistory()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const [showFavoritesOnly, setShowFavoritesOnly] = useState(false)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  
  const handleDelete = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation()
    try {
      const res = await fetch(`/api/v1/itineraries/${id}`, { method: 'DELETE' })
      if (res.ok) {
        setDeletingId(null)
        window.location.reload() // Or use refresh() from useItineraryHistory if it was exposed
      }
    } catch (err) {
      console.error(err)
    }
  }

  const cityFilter = searchParams.get('city')

  const filteredHistory = history
    .filter(h => !showFavoritesOnly || h.is_favorite)
    .filter(h => !cityFilter || h.destination.toLowerCase() === cityFilter.toLowerCase())

  return (
    <div style={{ background: 'var(--color-bg)', minHeight: '100vh', padding: 'var(--space-12) 0' }}>
      <div className="container">

        <div style={{ marginBottom: 'var(--space-10)', display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', background: '#FFFFFF', padding: 'var(--space-8) var(--space-10)', borderRadius: '32px', border: '2px solid rgba(0,0,0,0.05)', boxShadow: '0 8px 0 rgba(0,0,0,0.05)' }}>
          <div>
            <h1 style={{ fontSize: 'var(--text-5xl)', color: '#2B2D42', margin: 0, fontWeight: 800 }}>Archive</h1>
            <p style={{ marginTop: 'var(--space-1)', fontSize: 'var(--text-lg)', color: 'var(--color-text-secondary)', fontWeight: 600 }}>
              {historyLoading
                ? 'Loading history…'
                : `${history.length} trip${history.length !== 1 ? 's' : ''} saved · Showing up to 100 saved trips`}
            </p>
          </div>
            <button
              onClick={() => setShowFavoritesOnly(!showFavoritesOnly)}
              className="btn btn-secondary"
              style={{
                background: showFavoritesOnly ? '#FFD93D' : '#F0F4FF',
                borderColor: showFavoritesOnly ? '#FFD93D' : 'rgba(0,0,0,0.05)',
                color: '#2B2D42',
                borderRadius: '24px',
                padding: '12px 24px'
              }}
            >
              <span>{showFavoritesOnly ? '★' : '☆'}</span> {showFavoritesOnly ? 'Favorites Only' : 'Show All'}
            </button>
          </div>
          
          {cityFilter && (
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginTop: 'var(--space-3)' }}>
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>Filtre:</span>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', background: 'var(--color-primary-subtle)', color: '#93c5fd', border: '1px solid rgba(59,130,246,0.3)', padding: '2px 10px', borderRadius: 'var(--radius-pill)', fontSize: 'var(--text-xs)', fontWeight: 500 }}>
                {cityFilter.charAt(0).toUpperCase() + cityFilter.slice(1)}
                <button onClick={() => setSearchParams({})} style={{ background: 'none', border: 'none', color: 'inherit', cursor: 'pointer', padding: 0, lineHeight: 1, fontSize: '14px', marginLeft: '2px' }}>&#215;</button>
              </span>
            </div>
          )}

        {historyLoading && (
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))',
              gap: 'var(--space-4)',
            }}
          >
            {Array.from({ length: 6 }).map((_, i) => (
              <Skeleton key={i} height={120} borderRadius="var(--radius-md)" />
            ))}
          </div>
        )}

        {!historyLoading && filteredHistory.length === 0 && (
          <EmptyState
            title="No trips yet"
            description="You haven't generated any itineraries on this device. Start by planning your first trip."
            icon={
              <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
                <path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/>
              </svg>
            }
            action={
              <button className="btn btn-primary" onClick={() => navigate('/')}>
                Plan your first trip
              </button>
            }
          />
        )}

        {!historyLoading && filteredHistory.length > 0 && (
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))',
              gap: 'var(--space-4)',
            }}
          >
            {filteredHistory.map((item, i) => (
              <div
                key={item.id}
                className="card card--interactive"
                style={{
                  animation: `fade-up-bubbly 0.4s ease both`,
                  animationDelay: `${i * 50}ms`,
                  background: '#FFFFFF',
                  borderRadius: '32px',
                  padding: 'var(--space-10)',
                  border: '2px solid rgba(0,0,0,0.05)'
                }}
                onClick={() => navigate(`/itinerary/${item.id}`)}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') navigate(`/itinerary/${item.id}`)
                }}
              >
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'flex-start',
                    marginBottom: 'var(--space-2)',
                  }}
                >
                  <h3 style={{ color: 'var(--color-text)', fontWeight: 600, lineHeight: 1.3 }}>
                    {item.is_favorite && <span style={{ color: '#FBB728', marginRight: '6px' }}>★</span>}
                    {item.destination}
                  </h3>
                  <svg
                    width="14"
                    height="14"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="var(--color-text-muted)"
                    strokeWidth="1.75"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    style={{ flexShrink: 0, marginTop: 2 }}
                  >
                    <path d="M9 18l6-6-6-6" />
                  </svg>
                </div>

                <div
                  style={{
                    fontSize: 'var(--text-xs)',
                    color: 'var(--color-text-secondary)',
                    display: 'flex',
                    gap: 'var(--space-3)',
                    flexWrap: 'wrap',
                    marginBottom: 'var(--space-3)',
                  }}
                >
                  <span>{item.duration_days} {item.duration_days === 1 ? 'day' : 'days'}</span>
                  <span style={{ color: 'var(--color-border)' }}>·</span>
                  <span>{BUDGET_LABELS[item.budget]}</span>
                </div>

                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span>
                    {new Date(item.created_at).toLocaleDateString(undefined, {
                      year: 'numeric',
                      month: 'short',
                      day: 'numeric',
                    })}
                  </span>
                  
                  {deletingId === item.id ? (
                    <div style={{ display: 'flex', gap: '8px' }} onClick={e => e.stopPropagation()}>
                      <button onClick={(e) => handleDelete(e, item.id)} style={{ background: '#FF5252', color: '#fff', border: 'none', padding: '4px 8px', borderRadius: '4px', cursor: 'pointer', fontSize: '12px' }}>Confirm</button>
                      <button onClick={(e) => { e.stopPropagation(); setDeletingId(null); }} style={{ background: '#E0E5EC', color: '#000', border: 'none', padding: '4px 8px', borderRadius: '4px', cursor: 'pointer', fontSize: '12px' }}>Cancel</button>
                    </div>
                  ) : (
                    <button
                      onClick={(e) => {
                        e.stopPropagation()
                        setDeletingId(item.id)
                      }}
                      style={{ background: 'transparent', border: 'none', cursor: 'pointer', color: '#FF6B6B', display: 'flex', alignItems: 'center', padding: '4px' }}
                      title="Delete Itinerary"
                    >
                      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                        <polyline points="3 6 5 6 21 6"></polyline><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path><line x1="10" y1="11" x2="10" y2="17"></line><line x1="14" y1="11" x2="14" y2="17"></line>
                      </svg>
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
