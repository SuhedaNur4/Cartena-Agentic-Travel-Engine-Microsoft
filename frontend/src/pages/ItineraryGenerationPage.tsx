import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useGenerateItinerary } from '../hooks/useGenerateItinerary'
import { Alert } from '../components/ui/Alert'
import { TravelLoadingScene } from '../components/TravelLoadingScene'

const PIPELINE_STAGES = [
  { id: 'geo', label: 'Geographic Grounding', icon: '📍', match: ['resolv', 'geograph', 'coordinat'] },
  { id: 'poi', label: 'POI Discovery & Pool', icon: '🔎', match: ['poi', 'overpass', 'discover', 'venue'] },
  { id: 'rag', label: 'Destination Knowledge', icon: '📚', match: ['knowledge', 'retriev', 'rag', 'context'] },
  { id: 'plan', label: 'Route Planning', icon: '🧠', match: ['plan', 'graph', 'allocat', 'sequenc'] },
  { id: 'author', label: 'Authoring Itinerary', icon: '✍️', match: ['author', 'generat', 'writ', 'draft'] },
  { id: 'validate', label: 'Authoritative Validation', icon: '🛡️', match: ['validat', 'repair', 'verif', 'check'] },
]

export function ItineraryGenerationPage() {
  const navigate = useNavigate()
  const {
    isGenerating,
    isResuming,
    currentStage,
    streamedText,
    generatedId,
    checkpoint,
    warnings,
    error,
    resumeWorkflow,
    cancel,
  } = useGenerateItinerary()

  const [selectedResolutionId, setSelectedResolutionId] = useState<string>('')
  const [showStreamLogs, setShowStreamLogs] = useState<boolean>(false)

  // Redirect home if accessed directly with no generation in progress
  useEffect(() => {
    if (!isGenerating && !generatedId && !error && !checkpoint) {
      navigate('/', { replace: true })
    }
  }, [isGenerating, generatedId, error, checkpoint, navigate])

  // Redirect to created itinerary on complete
  useEffect(() => {
    if (generatedId) {
      navigate(`/itinerary/${generatedId}`, { replace: true })
    }
  }, [generatedId, navigate])

  // Select first option by default when checkpoint arrives
  useEffect(() => {
    if (checkpoint && checkpoint.options.length > 0 && !selectedResolutionId) {
      setSelectedResolutionId(checkpoint.options[0].id)
    }
  }, [checkpoint, selectedResolutionId])

  // Detect active stage index
  const activeStageIndex = (() => {
    if (!currentStage) return 0
    const stageLower = currentStage.toLowerCase()
    const idx = PIPELINE_STAGES.findIndex((s) =>
      s.match.some((m) => stageLower.includes(m))
    )
    return idx >= 0 ? idx : 3
  })()

  const handleConfirmResolution = async () => {
    if (!checkpoint || !selectedResolutionId) return
    await resumeWorkflow(checkpoint.workflowId, selectedResolutionId)
  }

  return (
    <>
      <style>{`
        @keyframes igBgShift {
          0%   { background-position: 0% 50%; }
          50%  { background-position: 100% 50%; }
          100% { background-position: 0% 50%; }
        }

        .ig-root {
          position: fixed;
          inset: 0;
          z-index: 200;
          display: flex;
          flex-direction: column;
          align-items: center;
          justify-content: center;
          padding: clamp(24px, 4vw, 48px);
          background: linear-gradient(
            135deg,
            #FFF8EC 0%,
            #F0FDF4 30%,
            #F5F3FF 60%,
            #FFF3E0 100%
          );
          background-size: 300% 300%;
          animation: igBgShift 20s ease infinite;
          overflow-y: auto;
        }

        .ig-blob {
          position: absolute;
          border-radius: 50%;
          filter: blur(90px);
          pointer-events: none;
        }
        .ig-blob-1 {
          width: 500px; height: 400px;
          background: rgba(255, 214, 120, 0.25);
          top: -100px; left: -80px;
        }
        .ig-blob-2 {
          width: 450px; height: 400px;
          background: rgba(168, 216, 234, 0.22);
          bottom: -80px; right: -60px;
        }

        .ig-cancel-btn {
          position: fixed;
          top: 24px;
          right: 28px;
          background: rgba(255,255,255,0.82);
          backdrop-filter: blur(16px);
          -webkit-backdrop-filter: blur(16px);
          border: 1px solid rgba(255,255,255,0.9);
          border-radius: 999px;
          padding: 10px 24px;
          font-size: 0.9rem;
          font-weight: 700;
          color: #475569;
          cursor: pointer;
          transition: all 0.2s ease;
          box-shadow: 0 4px 16px rgba(0,0,0,0.06);
          z-index: 300;
        }
        .ig-cancel-btn:hover {
          background: #FFFFFF;
          color: #0F172A;
          transform: translateY(-1px);
          box-shadow: 0 8px 24px rgba(0,0,0,0.1);
        }

        .ig-card {
          position: relative;
          z-index: 1;
          width: 100%;
          max-width: 680px;
          background: rgba(255, 255, 255, 0.82);
          backdrop-filter: blur(28px);
          -webkit-backdrop-filter: blur(28px);
          border-radius: 36px;
          border: 1px solid rgba(255, 255, 255, 0.95);
          box-shadow: 0 24px 64px rgba(0,0,0,0.08);
          padding: clamp(24px, 4vw, 40px);
          display: flex;
          flex-direction: column;
          align-items: center;
        }

        .ig-stage-pill {
          display: inline-flex;
          align-items: center;
          gap: 10px;
          background: rgba(255,255,255,0.9);
          backdrop-filter: blur(12px);
          border: 1px solid rgba(0,0,0,0.06);
          border-radius: 999px;
          padding: 8px 22px;
          box-shadow: 0 6px 20px rgba(0,0,0,0.04);
          margin-top: 14px;
        }

        .ig-stage-dot {
          width: 9px;
          height: 9px;
          border-radius: 50%;
          background: var(--color-primary, #0D9488);
          animation: igDotPulse 1.4s ease-in-out infinite;
        }
        @keyframes igDotPulse {
          0%,100% { opacity: 1; transform: scale(1); }
          50%     { opacity: 0.4; transform: scale(0.75); }
        }

        /* ── HITL Checkpoint Modal ────────────────────────────── */
        .hitl-container {
          width: 100%;
          background: #FFFFFF;
          border-radius: 28px;
          border: 1.5px solid var(--color-primary, #0D9488);
          box-shadow: 0 16px 48px rgba(13, 148, 136, 0.15);
          padding: 28px;
          margin-top: 20px;
          animation: fade-up 0.3s ease;
        }
      `}</style>

      <div className="ig-root">
        <div className="ig-blob ig-blob-1" />
        <div className="ig-blob ig-blob-2" />

        {/* Cancel Button */}
        {(isGenerating || checkpoint) && (
          <button
            className="ig-cancel-btn"
            type="button"
            onClick={() => {
              cancel()
              navigate('/')
            }}
          >
            Cancel Trip Generation
          </button>
        )}

        {/* Error State */}
        {error && (
          <div style={{ position: 'relative', zIndex: 1, width: '100%', maxWidth: '560px' }}>
            <Alert
              type="error"
              title="Generation Interrupted"
              message={error}
              action={
                <button
                  className="btn btn-primary"
                  onClick={() => navigate('/')}
                  style={{ borderRadius: '12px', padding: '10px 24px', fontWeight: 700 }}
                >
                  Return to Planner
                </button>
              }
            />
          </div>
        )}

        {/* HITL Checkpoint Interactivity Mode */}
        {checkpoint && !error && (
          <div className="ig-card" style={{ maxWidth: '640px' }}>
            <div style={{ textAlign: 'center', marginBottom: '20px' }}>
              <div
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '8px',
                  background: 'rgba(245, 158, 11, 0.12)',
                  color: '#B45309',
                  padding: '6px 16px',
                  borderRadius: '999px',
                  fontSize: '0.82rem',
                  fontWeight: 800,
                  marginBottom: '12px',
                }}
              >
                <span>⚡ Human-in-the-Loop Decision</span>
              </div>
              <h2 style={{ fontSize: '1.6rem', fontWeight: 800, color: '#0F172A', marginBottom: '8px' }}>
                Your Input Needed to Optimize Trip
              </h2>
              <p style={{ fontSize: '0.95rem', color: '#475569', lineHeight: 1.5 }}>
                {checkpoint.issue.message}
              </p>
              {checkpoint.issue.suggestion && (
                <p style={{ fontSize: '0.85rem', color: '#64748B', marginTop: '6px', fontStyle: 'italic' }}>
                  💡 Recommendation: {checkpoint.issue.suggestion}
                </p>
              )}
            </div>

            {/* Resolution Options */}
            <div style={{ width: '100%', display: 'flex', flexDirection: 'column', gap: '10px', marginBottom: '24px' }}>
              {checkpoint.options.map((opt) => {
                const isSelected = selectedResolutionId === opt.id
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setSelectedResolutionId(opt.id)}
                    style={{
                      display: 'flex',
                      alignItems: 'flex-start',
                      gap: '14px',
                      padding: '14px 18px',
                      borderRadius: '16px',
                      border: '2px solid',
                      borderColor: isSelected ? 'var(--color-primary, #0D9488)' : 'rgba(0,0,0,0.08)',
                      background: isSelected ? 'rgba(13, 148, 136, 0.05)' : '#FFFFFF',
                      cursor: 'pointer',
                      textAlign: 'left',
                      transition: 'all 0.15s ease',
                      boxShadow: isSelected ? '0 4px 16px rgba(13, 148, 136, 0.12)' : 'none',
                    }}
                  >
                    <div
                      style={{
                        width: '20px',
                        height: '20px',
                        borderRadius: '50%',
                        border: '2px solid',
                        borderColor: isSelected ? 'var(--color-primary, #0D9488)' : '#94A3B8',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        marginTop: '2px',
                        flexShrink: 0,
                      }}
                    >
                      {isSelected && (
                        <div
                          style={{
                            width: '10px',
                            height: '10px',
                            borderRadius: '50%',
                            background: 'var(--color-primary, #0D9488)',
                          }}
                        />
                      )}
                    </div>
                    <div style={{ flex: 1 }}>
                      <span style={{ display: 'block', fontWeight: 700, fontSize: '0.95rem', color: '#0F172A' }}>
                        {opt.label}
                      </span>
                      {opt.description && (
                        <span style={{ display: 'block', fontSize: '0.82rem', color: '#64748B', marginTop: '2px' }}>
                          {opt.description}
                        </span>
                      )}
                    </div>
                  </button>
                )
              })}
            </div>

            {/* Resume Button */}
            <button
              type="button"
              onClick={handleConfirmResolution}
              disabled={isResuming || !selectedResolutionId}
              className="btn btn-primary btn-lg"
              style={{
                width: '100%',
                borderRadius: '16px',
                fontWeight: 800,
                fontSize: '1rem',
                boxShadow: '0 8px 24px rgba(13, 148, 136, 0.25)',
              }}
            >
              {isResuming ? 'Applying Decision & Resuming...' : '✓ Confirm & Continue Generation'}
            </button>
          </div>
        )}

        {/* Regular Generation & Streaming State */}
        {!checkpoint && !error && (isGenerating || isResuming) && (
          <div className="ig-card">
            {/* 3D Visual Scene */}
            <div style={{ width: '100%', flexShrink: 0 }}>
              <TravelLoadingScene />
            </div>

            {/* Title & Stage */}
            <div style={{ textAlign: 'center', marginTop: '16px', width: '100%' }}>
              <h1
                style={{
                  fontSize: 'clamp(1.8rem, 4vw, 2.5rem)',
                  fontWeight: 800,
                  color: '#1E293B',
                  letterSpacing: '-0.8px',
                  marginBottom: '8px',
                }}
              >
                Crafting Your Journey
              </h1>

              <p style={{ fontSize: '0.95rem', color: '#64748B', margin: '0 auto 16px', maxWidth: '440px' }}>
                Cartena AI is grounding locations, researching verified spots, and architecting your daily route.
              </p>

              {/* Real-time Stage Pill */}
              {currentStage && (
                <div className="ig-stage-pill">
                  <div className="ig-stage-dot" />
                  <span style={{ fontSize: '0.9rem', fontWeight: 700, color: '#334155' }}>
                    {currentStage}
                  </span>
                </div>
              )}

              {/* Pipeline Progress Indicator */}
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'center',
                  gap: '6px',
                  marginTop: '20px',
                  padding: '0 8px',
                  flexWrap: 'wrap',
                }}
              >
                {PIPELINE_STAGES.map((s, idx) => {
                  const isCompleted = idx < activeStageIndex
                  const isCurrent = idx === activeStageIndex
                  return (
                    <div
                      key={s.id}
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: '5px',
                        padding: '4px 10px',
                        borderRadius: '999px',
                        fontSize: '0.72rem',
                        fontWeight: 700,
                        background: isCurrent
                          ? 'var(--color-primary, #0D9488)'
                          : isCompleted
                          ? 'rgba(13, 148, 136, 0.12)'
                          : 'rgba(0,0,0,0.04)',
                        color: isCurrent
                          ? '#FFFFFF'
                          : isCompleted
                          ? 'var(--color-primary, #0D9488)'
                          : '#94A3B8',
                        transition: 'all 0.3s ease',
                      }}
                    >
                      <span>{s.icon}</span>
                      <span>{s.label}</span>
                    </div>
                  )
                })}
              </div>

              {/* Soft Warnings Banner */}
              {warnings.length > 0 && (
                <div
                  style={{
                    marginTop: '16px',
                    padding: '8px 14px',
                    borderRadius: '12px',
                    background: 'rgba(245, 158, 11, 0.1)',
                    border: '1px solid rgba(245, 158, 11, 0.25)',
                    fontSize: '0.8rem',
                    color: '#92400E',
                    textAlign: 'left',
                  }}
                >
                  <span style={{ fontWeight: 700 }}>💡 Notice: </span>
                  {warnings[warnings.length - 1]}
                </div>
              )}

              {/* Streaming Tokens / Live Output Toggle */}
              {streamedText && (
                <div style={{ marginTop: '20px', width: '100%', textAlign: 'left' }}>
                  <button
                    type="button"
                    onClick={() => setShowStreamLogs(!showStreamLogs)}
                    style={{
                      background: 'transparent',
                      border: 'none',
                      color: '#64748B',
                      fontSize: '0.8rem',
                      fontWeight: 600,
                      cursor: 'pointer',
                      display: 'flex',
                      alignItems: 'center',
                      gap: '4px',
                      margin: '0 auto',
                    }}
                  >
                    <span>{showStreamLogs ? '▲ Hide Live Stream Output' : '▼ View Live AI Generation Stream'}</span>
                  </button>

                  {showStreamLogs && (
                    <div
                      style={{
                        marginTop: '10px',
                        background: '#0F172A',
                        color: '#38BDF8',
                        padding: '12px 16px',
                        borderRadius: '16px',
                        fontSize: '0.78rem',
                        fontFamily: 'monospace',
                        maxHeight: '140px',
                        overflowY: 'auto',
                        whiteSpace: 'pre-wrap',
                        boxShadow: 'inset 0 2px 8px rgba(0,0,0,0.5)',
                      }}
                    >
                      {streamedText.slice(-600)}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </>
  )
}
