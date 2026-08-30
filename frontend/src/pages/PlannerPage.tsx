import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams, Link } from 'react-router-dom'
import { useSystemStore } from '../store/systemStore'
import { useGenerateItinerary } from '../hooks/useGenerateItinerary'
import { TripForm } from '../components/itinerary/TripForm'
import { InteractiveGlobe } from '../components/globe/InteractiveGlobe'
import { CartenaEngine } from '../components/CartenaEngine'
import { getItineraries } from '../services/api'
import { getVisitedPlaces } from '../api/travelMemory'
import type { TripRequest, ItinerarySummary } from '../types/itinerary'
import type { VisitedPlace } from '../types/travelMemory'

export function PlannerPage() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const initialDestination = searchParams.get('destination') || ''

  const health = useSystemStore((s) => s.health)
  const healthLoading = useSystemStore((s) => s.healthLoading)
  const { generate } = useGenerateItinerary()

  const [recentItineraries, setRecentItineraries] = useState<ItinerarySummary[]>([])
  const [recentLoading, setRecentLoading] = useState(true)
  const [visitedPlaces, setVisitedPlaces] = useState<VisitedPlace[]>([])

  const engineOffline = !healthLoading && health !== null && health.status === 'offline'

  useEffect(() => {
    getItineraries(4)
      .then(setRecentItineraries)
      .catch(() => setRecentItineraries([]))
      .finally(() => setRecentLoading(false))

    getVisitedPlaces()
      .then(setVisitedPlaces)
      .catch(() => setVisitedPlaces([]))
  }, [])

  const handleGenerate = (request: TripRequest) => {
    generate(request)
    navigate('/itinerary/new')
  }

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column' }}>

      {/* ── HERO: BALANCED SPLIT LAYOUT ─────────────────────────────────────── */}
      <div
        style={{
          position: 'relative',
          width: '100%',
          minHeight: '90vh',
          display: 'flex',
          alignItems: 'center',
          background: 'var(--color-bg)',
          padding: 'var(--space-12) 0 var(--space-24)',
        }}
      >
        <div className="container" style={{ width: '100%' }}>
          <div
            className="grid-12"
            style={{
              alignItems: 'stretch',
              minHeight: '680px',
            }}
          >

            {/* LEFT — CONTENT + 3D ILLUSTRATION */}
            <div
              style={{
                gridColumn: 'span 4',
                display: 'flex',
                flexDirection: 'column',
                position: 'relative',
              }}
            >
              <div className="animate-fade-up" style={{ zIndex: 10, position: 'relative', marginTop: 'var(--space-8)' }}>
                <h1
                  style={{
                    fontSize: 'clamp(2.5rem, 4vw, 3.5rem)',
                    color: 'var(--color-text)',
                    marginBottom: 'var(--space-4)',
                    lineHeight: 1.1,
                  }}
                >
                  Design your <br />
                  <span style={{ color: 'var(--color-primary)' }}>
                    dream escape.
                  </span>
                </h1>

                <p
                  style={{
                    fontSize: 'var(--text-lg)',
                    color: 'var(--color-text-secondary)',
                    marginBottom: 'var(--space-8)',
                    maxWidth: '540px',
                  }}
                >
                  A smart, beautiful travel planner powered by AI.
                  Let's build something unforgettable.
                </p>
              </div>

              <div
                style={{
                  position: 'relative',
                  flex: 1,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  minHeight: '350px',
                  overflow: 'visible',
                  marginTop: 'var(--space-8)'
                }}
              >
                {/* Soft decorative atmosphere */}
                <div
                  style={{
                    position: 'absolute',
                    top: '50%',
                    left: '50%',
                    width: '320px',
                    height: '320px',
                    transform: 'translate(-50%, -50%)',
                    background: 'var(--color-brand-subtle)',
                    borderRadius: '50%',
                    filter: 'blur(70px)',
                    opacity: 0.65,
                    zIndex: 0,
                  }}
                />

                <div
                  style={{
                    position: 'absolute',
                    right: '10%',
                    bottom: '10%',
                    width: '180px',
                    height: '180px',
                    background: 'var(--color-warning-bg)',
                    borderRadius: '50%',
                    filter: 'blur(65px)',
                    opacity: 0.45,
                    zIndex: 0,
                  }}
                />

                <img
                  src="/hero-3d.png"
                  alt="Travel Illustration"
                  className="animate-float-3d"
                  style={{
                    display: 'block',
                    width: 'min(100%, 450px)',
                    height: '450px',
                    objectFit: 'contain',
                    objectPosition: 'center center',
                    position: 'relative',
                    zIndex: 2,
                  }}
                />
              </div>
            </div>

            {/* RIGHT — NEW TRIP */}
            <div
              style={{
                gridColumn: 'span 8',
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'center',
                position: 'relative',
                zIndex: 10,
              }}
            >
              <TripForm
                onGenerate={handleGenerate}
                isGenerating={false}
                onCancel={() => { }}
                engineOffline={engineOffline}
                initialDestination={initialDestination}
              />
            </div>

          </div>
        </div>

        {/* Bottom Wavy SVG Divider */}
        <div className="wave-divider bottom">
          <svg viewBox="0 0 1200 120" preserveAspectRatio="none">
            <path
              d="M0,60 C300,120 900,0 1200,60 V120 H0 Z"
              style={{ fill: 'var(--color-surface-3)' }}
            />
          </svg>
        </div>
      </div>

      {/* ── THE GALLERY: RECENT STORIES ───────────────────────────────────────── */}
      <div style={{ padding: 'var(--space-16) 0 var(--space-24) 0', background: 'var(--color-surface-3)', position: 'relative' }}>
        <div className="container" style={{ position: 'relative', zIndex: 10 }}>

          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: 'var(--space-12)' }}>
            <div>
              <p style={{ fontFamily: 'var(--font-ui)', fontSize: '0.85rem', color: '#3D84B8', letterSpacing: '3px', textTransform: 'uppercase', marginBottom: '4px', fontWeight: 800 }}>Archive</p>
              <h2 style={{ fontSize: 'var(--text-5xl)', margin: 0, color: 'var(--color-text)' }}>Recent Journeys</h2>
            </div>
            <Link to="/history" className="btn btn-secondary btn-sm" style={{ borderRadius: 'var(--radius-pill)' }}>View Library</Link>
          </div>

          {!recentLoading && recentItineraries.length > 0 && (
            <div className="hide-scrollbar" style={{ display: 'flex', gap: 'var(--space-6)', overflowX: 'auto', paddingBottom: 'var(--space-12)', margin: '0 -16px', padding: '0 16px var(--space-12)' }}>
              {recentItineraries.map((itin) => (
                <Link
                  key={itin.id}
                  to={`/itinerary/${itin.id}`}
                  className="card card--interactive"
                  style={{
                    flex: '0 0 320px',
                    height: '220px',
                    display: 'flex',
                    flexDirection: 'column',
                    textDecoration: 'none',
                    background: '#FFFFFF',
                    border: '2px solid rgba(0,0,0,0.05)',
                    borderRadius: '32px',
                    padding: 'var(--space-10)'
                  }}
                >
                  <div style={{ display: 'flex', gap: 'var(--space-2)', marginBottom: 'auto' }}>
                    <span style={{ fontSize: 'var(--text-xs)', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '1.5px', color: 'var(--color-primary)', background: 'var(--color-error-bg)', padding: '6px 12px', borderRadius: '16px' }}>
                      {itin.duration_days} Days
                    </span>
                  </div>
                  <div>
                    <h3 style={{ fontFamily: 'var(--font-editorial)', fontSize: 'var(--text-3xl)', color: 'var(--color-text)', marginBottom: '8px' }}>
                      {itin.destination}
                    </h3>
                    <p style={{ fontFamily: 'var(--font-ui)', fontSize: 'var(--text-sm)', color: 'var(--color-text-secondary)', fontWeight: 500, textTransform: 'uppercase' }}>
                      {itin.budget} Level
                    </p>
                  </div>
                </Link>
              ))}
            </div>
          )}

          {!recentLoading && recentItineraries.length === 0 && (
            <div className="card" style={{ padding: 'var(--space-12)', textAlign: 'center', background: '#FFFFFF' }}>
              <p style={{ fontSize: 'var(--text-xl)', color: 'var(--color-text-secondary)' }}>No journeys yet. Time to plan your first escape!</p>
            </div>
          )}
        </div>

        {/* Bottom Wavy SVG Divider: Recent Journeys → CartenaEngine */}
        <div className="wave-divider bottom" style={{ zIndex: 1 }}>
          <svg viewBox="0 0 1200 120" preserveAspectRatio="none">
            <path d="M0,60 C300,120 900,0 1200,60 V120 H0 Z" style={{ fill: '#F4F0FF' }}></path>
          </svg>
        </div>
      </div>

      {/* ── CARTENA ENGINE SHOWCASE ─────────────────────────────────────────── */}
      <CartenaEngine />

      {/* ── GLOBE / REMEMBER ───────────────────────────────────────────────────── */}
      <div style={{ padding: 'var(--space-16) 0 var(--space-24) 0', position: 'relative', background: '#E0F7FA' }}>
        <div className="container">
          <div className="grid-12" style={{ alignItems: 'center' }}>
            <div style={{ gridColumn: 'span 5' }}>
              <p style={{ fontFamily: 'var(--font-ui)', fontSize: '1rem', color: '#1B4332', letterSpacing: '4px', textTransform: 'uppercase', marginBottom: 'var(--space-2)', fontWeight: 800 }}>Memory</p>
              <h2 style={{ fontSize: 'var(--text-6xl)', marginBottom: 'var(--space-12)', color: '#1B4332', lineHeight: 1.1, fontWeight: 800 }}>
                Your world,<br />illuminated.
              </h2>

              <div style={{ display: 'flex', gap: 'var(--space-12)' }}>
                <div>
                  <div style={{ fontFamily: 'var(--font-editorial)', fontSize: '6rem', color: '#1B4332', lineHeight: 0.9 }}>{new Set(visitedPlaces.map(p => p.country)).size}</div>
                  <div style={{ fontFamily: 'var(--font-ui)', fontSize: '1rem', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '2px', color: '#2D6A4F', marginTop: '12px' }}>Countries</div>
                </div>
                <div>
                  <div style={{ fontFamily: 'var(--font-editorial)', fontSize: '6rem', color: '#1B4332', lineHeight: 0.9 }}>{new Set(visitedPlaces.map(p => p.city).filter(Boolean)).size}</div>
                  <div style={{ fontFamily: 'var(--font-ui)', fontSize: '1rem', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '2px', color: '#2D6A4F', marginTop: '12px' }}>Cities</div>
                </div>
              </div>
            </div>

            <div style={{ gridColumn: 'span 7', height: '650px', background: 'transparent', position: 'relative' }}>
              <InteractiveGlobe places={visitedPlaces} mode="showcase" />
            </div>
          </div>
        </div>
      </div>

    </div>
  )
}
