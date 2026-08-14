import { useEffect } from 'react'
import { useParams, Link, useNavigate } from 'react-router-dom'
import { useItinerary } from '../hooks/useItinerary'
import { useItineraryStore } from '../store/itineraryStore'
import { ItineraryView } from '../components/itinerary/ItineraryView'
import { Skeleton } from '../components/ui/Skeleton'
import { Alert } from '../components/ui/Alert'
import ReactMarkdown from 'react-markdown'

export function ItineraryPage() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()

  const { itinerary, loading, error } = useItinerary(id === 'new' ? undefined : id)

  const isGenerating = useItineraryStore((s) => s.isGenerating)
  const streamedText = useItineraryStore((s) => s.streamedText)
  const currentStage = useItineraryStore((s) => s.currentStage)
  const generatedId = useItineraryStore((s) => s.generatedId)
  const generateError = useItineraryStore((s) => s.error)
  const storeKbMiss = useItineraryStore((s) => s.kbMiss)
  const qualityWarnings = useItineraryStore((s) => s.qualityWarnings)

  useEffect(() => {
    if (id === 'new' && generatedId && !isGenerating) {
      navigate(`/itinerary/${generatedId}`, { replace: true })
    }
  }, [id, generatedId, isGenerating, navigate])

  const kbMiss = id === 'new' ? storeKbMiss : (itinerary?.kb_miss ?? false)
  const isLoading = id === 'new' ? isGenerating : loading
  const pageError = id === 'new' ? generateError : error

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', background: 'var(--color-bg)' }}>
      
      <div style={{ position: 'relative', background: 'var(--color-surface-4)', borderBottom: '1px solid var(--color-border)', display: 'flex', alignItems: 'center' }}>
        <div className="container" style={{ padding: 'var(--space-12) 0', width: '100%', position: 'relative', zIndex: 10 }}>
          <div style={{ display: 'inline-flex', alignItems: 'center', marginBottom: 'var(--space-4)' }}>
            <Link to="/">
              <img src="/cartenalogo.png" alt="Cartena" style={{ width: '40px', height: '40px', borderRadius: '50%', objectFit: 'cover' }} />
            </Link>
          </div>
          <h1 style={{ fontFamily: 'var(--font-editorial)', fontSize: 'var(--text-5xl)', lineHeight: 1.1, color: 'var(--color-text)', margin: '0 0 var(--space-4)' }}>
            {id === 'new' ? 'Crafting your journey...' : (itinerary?.destination || 'Loading...')}
          </h1>
          <p style={{ fontFamily: 'var(--font-ui)', fontSize: 'var(--text-lg)', color: 'var(--color-text-secondary)', maxWidth: '440px', margin: '0 0 var(--space-8)' }}>
            {id === 'new'
              ? 'Please wait — Cartena is curating a personalized itinerary based on your preferences.'
              : 'Your curated day-by-day itinerary.'}
          </p>
          <div style={{ display: 'flex', gap: '14px', alignItems: 'center' }}>
            <Link to="/" className="btn btn-secondary">
              Back to Planner
            </Link>
          </div>
        </div>
      </div>

      <div style={{ padding: 'var(--space-12) 0', background: 'var(--color-bg)', flex: 1, display: 'flex', justifyContent: 'center' }}>
        <div className="container" style={{ width: '100%' }}>
          
          <div style={{ marginBottom: 'var(--space-8)' }}>
            <Link
              to="/history"
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 'var(--space-2)',
                fontSize: 'var(--text-sm)',
                color: 'var(--color-text-muted)',
                textDecoration: 'none',
                letterSpacing: '-0.01em',
                transition: 'color var(--transition-fast)',
              }}
              onMouseEnter={(e) => (e.currentTarget.style.color = 'var(--color-text-secondary)')}
              onMouseLeave={(e) => (e.currentTarget.style.color = 'var(--color-text-muted)')}
            >
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M15 18l-6-6 6-6" />
              </svg>
              All itineraries
            </Link>
          </div>

          {pageError && !isLoading && (
            <div style={{ maxWidth: 600 }}>
              <Alert
                type="error"
                title="Route Issue Detected"
                message={<div style={{ whiteSpace: 'pre-wrap', lineHeight: 1.5 }}>{pageError}</div>}
              />
              <div style={{ marginTop: 'var(--space-4)' }}>
                <Link to="/" className="btn btn-primary">Adjust Route</Link>
              </div>
            </div>
          )}

          {id === 'new' && isGenerating && (
            <div style={{ background: 'var(--color-surface)', padding: '32px', borderRadius: 'var(--radius-lg)', color: 'var(--color-text)', border: '1px solid var(--color-border)', boxShadow: '0 20px 40px -10px rgba(0,0,0,0.5)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '24px', paddingBottom: '16px', borderBottom: '1px dashed var(--color-border)' }}>
                <span className="spinner" style={{ borderColor: 'var(--color-primary)', borderRightColor: 'transparent', width: '20px', height: '20px' }} />
                <span style={{ fontFamily: '"DM Sans", sans-serif', fontWeight: 600, color: 'var(--color-primary)' }}>{currentStage || 'Generating plan...'}</span>
              </div>
              <div style={{ fontFamily: '"DM Sans", sans-serif', lineHeight: 1.6, opacity: 0.8, whiteSpace: 'pre-wrap' }}>
                <ReactMarkdown>{streamedText || '...'}</ReactMarkdown>
              </div>
            </div>
          )}

          {id !== 'new' && isLoading && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
              <Skeleton height={140} borderRadius="var(--radius-md)" />
              <Skeleton height={200} borderRadius="var(--radius-md)" />
              <Skeleton height={200} borderRadius="var(--radius-md)" />
            </div>
          )}

          {id !== 'new' && itinerary && !isLoading && (
            <>
              {qualityWarnings && qualityWarnings.length > 0 && (
                <div style={{ marginBottom: '40px', padding: '24px', background: 'rgba(240, 107, 4, 0.05)', border: '1px solid rgba(240, 107, 4, 0.2)', borderRadius: 'var(--radius-lg)' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '16px', color: '#F06B04', fontWeight: 600, fontFamily: '"DM Sans", sans-serif' }}>
                    <span style={{ fontSize: '20px' }}>🛡️</span>
                    System Audit (AI Warnings)
                  </div>
                  <ul style={{ margin: 0, paddingLeft: '24px', color: 'var(--color-text-secondary)', fontFamily: '"DM Sans", sans-serif', fontSize: '15px', lineHeight: 1.6 }}>
                    {qualityWarnings.map((warning, idx) => (
                      <li key={idx} style={{ marginBottom: '8px' }}>{warning}</li>
                    ))}
                  </ul>
                </div>
              )}
              
              <h2 style={{ fontFamily: '"Yeseva One", serif', fontWeight: 400, fontSize: '40px', margin: '0 0 40px', color: 'var(--color-text)' }}>
                Day-by-Day Itinerary
              </h2>
              <ItineraryView
                itinerary={itinerary}
                kbMiss={kbMiss}
              />
            </>
          )}

        </div>
      </div>
    </div>
  )
}

