import { useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useGenerateItinerary } from '../hooks/useGenerateItinerary'
import { Alert } from '../components/ui/Alert'
import { TravelLoadingScene } from '../components/TravelLoadingScene'

export function ItineraryGenerationPage() {
  const navigate = useNavigate()
  const { isGenerating, currentStage, generatedId, error, cancel } = useGenerateItinerary()

  useEffect(() => {
    if (!isGenerating && !generatedId && !error) {
      navigate('/', { replace: true })
    }
  }, [])

  useEffect(() => {
    if (generatedId) {
      navigate(`/itinerary/${generatedId}`, { replace: true })
    }
  }, [generatedId, navigate])

  return (
    <>
      <style>{`
        /* ── Full-viewport overlay (covers navbar) ────────── */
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
          padding: 48px 24px 56px;
          gap: 0;
          background: linear-gradient(
            135deg,
            #FFF8EC 0%,
            #F8F4FF 30%,
            #EDF8EC 60%,
            #FFF3E0 100%
          );
          background-size: 300% 300%;
          animation: igBgShift 18s ease infinite;
        }

        /* Decorative background blobs */
        .ig-blob {
          position: absolute;
          border-radius: 50%;
          filter: blur(80px);
          pointer-events: none;
        }
        .ig-blob-1 {
          width: 500px; height: 400px;
          background: rgba(255, 214, 120, 0.22);
          top: -100px; left: -80px;
          animation: igBlob1 16s ease-in-out infinite;
        }
        .ig-blob-2 {
          width: 400px; height: 360px;
          background: rgba(168, 216, 234, 0.20);
          bottom: -80px; right: -60px;
          animation: igBlob2 20s ease-in-out infinite;
        }
        .ig-blob-3 {
          width: 300px; height: 280px;
          background: rgba(200, 223, 160, 0.18);
          top: 40%; left: 60%;
          animation: igBlob3 13s ease-in-out infinite;
        }

        @keyframes igBlob1 {
          0%,100% { transform: translate(0,0) scale(1); }
          50% { transform: translate(30px, 20px) scale(1.05); }
        }
        @keyframes igBlob2 {
          0%,100% { transform: translate(0,0) scale(1); }
          50% { transform: translate(-25px, -18px) scale(1.04); }
        }
        @keyframes igBlob3 {
          0%,100% { transform: translate(0,0) scale(1); }
          50% { transform: translate(15px, -20px) scale(1.06); }
        }

        /* ── Cancel button ───────────────────────────────────── */
        .ig-cancel-btn {
          position: fixed;
          top: 20px;
          right: 24px;
          background: rgba(255,255,255,0.78);
          backdrop-filter: blur(12px);
          -webkit-backdrop-filter: blur(12px);
          border: 1.5px solid rgba(255,255,255,0.85);
          border-radius: 24px;
          padding: 8px 22px;
          font-family: var(--font-ui);
          font-size: 0.875rem;
          font-weight: 700;
          color: #64748B;
          cursor: pointer;
          transition: all 0.25s ease;
          box-shadow: 0 4px 16px rgba(0,0,0,0.07);
          z-index: 300;
        }
        .ig-cancel-btn:hover {
          background: rgba(255,255,255,0.95);
          color: #334155;
          box-shadow: 0 6px 20px rgba(0,0,0,0.1);
          transform: translateY(-1px);
        }

        /* ── Card wrapper ────────────────────────────────────── */
        .ig-card {
          position: relative;
          z-index: 1;
          width: 100%;
          max-width: 600px;
          background: rgba(255, 255, 255, 0.7);
          backdrop-filter: blur(24px);
          -webkit-backdrop-filter: blur(24px);
          border-radius: 40px;
          border: 1px solid rgba(255, 255, 255, 0.8);
          box-shadow: 0 24px 60px rgba(0,0,0,0.08);
          padding: 32px;
          display: flex;
          flex-direction: column;
          align-items: center;
        }

        /* ── Scene wrapper ───────────────────────────────────── */
        .ig-scene {
          width: 100%;
          flex-shrink: 0;
        }

        /* ── Text block ──────────────────────────────────────── */
        .ig-text {
          text-align: center;
          margin-top: 16px;
        }

        @keyframes igTitleIn {
          from { opacity: 0; transform: translateY(16px); }
          to   { opacity: 1; transform: translateY(0); }
        }

        .ig-title {
          font-family: var(--font-editorial);
          font-size: clamp(2rem, 5vw, 3.4rem);
          font-weight: 800;
          color: #2B2D42;
          letter-spacing: -1.5px;
          line-height: 1.1;
          margin: 0 0 12px;
          animation: igTitleIn 0.8s ease 0.4s both;
        }

        .ig-subtitle {
          font-family: var(--font-ui);
          font-size: clamp(0.9rem, 2vw, 1.05rem);
          color: #6B7280;
          font-weight: 500;
          margin: 0;
          animation: igTitleIn 0.8s ease 0.7s both;
          opacity: 0;
        }

        /* ── Stage pill ──────────────────────────────────────── */
        @keyframes igStagePop {
          0%   { opacity: 0; transform: scale(0.85) translateY(6px); }
          60%  { transform: scale(1.04) translateY(-2px); }
          100% { opacity: 1; transform: scale(1) translateY(0); }
        }

        .ig-stage-pill {
          display: inline-flex;
          align-items: center;
          gap: 8px;
          margin-top: 20px;
          background: rgba(255,255,255,0.75);
          backdrop-filter: blur(14px);
          border: 1.5px solid rgba(255,255,255,0.85);
          border-radius: 24px;
          padding: 8px 20px;
          box-shadow:
            0 6px 24px rgba(0,0,0,0.07),
            inset 0 1px 0 rgba(255,255,255,0.9);
          animation: igStagePop 0.55s cubic-bezier(0.34,1.56,0.64,1) 1s both;
        }

        .ig-stage-dot {
          width: 8px;
          height: 8px;
          border-radius: 50%;
          background: #FF9B6B;
          animation: igDotPulse 1.4s ease-in-out infinite;
          flex-shrink: 0;
        }
        @keyframes igDotPulse {
          0%,100% { opacity: 1; transform: scale(1); }
          50%     { opacity: 0.5; transform: scale(0.75); }
        }

        .ig-stage-text {
          font-family: var(--font-ui);
          font-size: 0.875rem;
          font-weight: 600;
          color: #475569;
          letter-spacing: 0.2px;
        }

        /* ── Error state ─────────────────────────────────────── */
        .ig-error-wrap {
          position: relative;
          z-index: 1;
          width: 100%;
          max-width: 540px;
        }

        @media (max-width: 640px) {
          .ig-root { padding: 32px 16px 48px; }
          .ig-cancel-btn { top: 16px; right: 16px; }
        }
      `}</style>

      <div className="ig-root">
        {/* Background blobs */}
        <div className="ig-blob ig-blob-1" />
        <div className="ig-blob ig-blob-2" />
        <div className="ig-blob ig-blob-3" />

        {/* Cancel */}
        {isGenerating && (
          <button
            className="ig-cancel-btn"
            type="button"
            onClick={() => { cancel(); navigate('/') }}
          >
            Cancel
          </button>
        )}

        {/* Error state */}
        {error && (
          <div className="ig-error-wrap">
            <Alert
              type="error"
              title="Generation Failed"
              message={error}
              action={
                <button
                  className="btn btn-primary"
                  onClick={() => navigate('/')}
                  style={{ borderRadius: '12px', padding: '8px 24px' }}
                >
                  Back to planner
                </button>
              }
            />
          </div>
        )}

        {/* Main loading scene */}
        {isGenerating && !error && (
          <div className="ig-card">
            <div className="ig-scene">
              <TravelLoadingScene />
            </div>

            <div className="ig-text">
              <h1 className="ig-title">Curating your trip</h1>
              <p className="ig-subtitle">
                Cartena AI is building a highly tailored itinerary based on your preferences.
              </p>

              {currentStage && (
                <div className="ig-stage-pill">
                  <div className="ig-stage-dot" />
                  <span className="ig-stage-text">{currentStage}</span>
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </>
  )
}
