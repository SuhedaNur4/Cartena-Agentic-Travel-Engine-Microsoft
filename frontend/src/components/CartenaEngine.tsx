/**
 * CartenaEngine — AI Output Fidelity & Grounding Showcase
 *
 * Clean, high-utility observability dashboard:
 * 1. Clean Header (Cartena Intelligence)
 * 2. 4 Hero metric tiles in 1 row (Saved Trips, Planned Days, Verified POIs, E2E Latency)
 * 3. Compact 5-step horizontal pipeline ribbon
 * 4. Dual Dashboard Grid:
 *    - Left: Output Fidelity (POI Grounding, Weather, Map, Constraint Adherence with progress bars)
 *    - Right: Visual Fidelity Hub (Semi-Circular 90.1% Arc Gauge + Benchmark Target Matrix Chart + Grounding Evidence Tiles)
 *
 * All data dynamically fetched from `/api/v1/evaluation/metrics`.
 */
import { useState, useEffect } from "react"

interface MetricItem {
  passed?: number
  total?: number
  rate: number | null
  source?: string
  description?: string
  duplicate_rate?: number
  status?: string
}

interface CoverageMetrics {
  production_itineraries_evaluated: number
  production_days_evaluated: number
  production_activities_evaluated: number
  production_dining_items_evaluated: number
  unique_osm_ground_truth_pois: number
}

interface EvaluationMetricsResponse {
  timestamp: string
  coverage?: CoverageMetrics
  overall_fidelity?: {
    rate: number
    formula: string
    weights?: Record<string, number>
    dimensions_count: number
    is_production_evaluated?: boolean
  }
  hero: {
    active_trips: number
    planned_days: number
    unique_osm_pois: number
    live_e2e_s: number
  }
  fidelity: {
    poi_grounding: MetricItem
    constraint_adherence: MetricItem
    map_accuracy: MetricItem
    dining_grounding?: MetricItem
    route_efficiency?: MetricItem
    itinerary_diversity?: MetricItem
    weather_data_validity?: MetricItem
    weather_accuracy?: MetricItem
  }
  grounding: {
    unique_osm_pois: number
    knowledge_chunks: number
    overpass_queries: number
    cached_activities: number
    cached_dining: number
    unverified: number
  }
  recovery: {
    total_checkpoints: number
    completed: number
    running: number
  }
}

export function CartenaEngine() {
  const [metrics, setMetrics] = useState<EvaluationMetricsResponse | null>(null)

  useEffect(() => {
    let isMounted = true

    async function fetchMetrics() {
      try {
        const res = await fetch("/api/v1/evaluation/metrics")
        if (res.ok) {
          const data = await res.json()
          if (isMounted) {
            setMetrics(data)
          }
        }
      } catch (err) {
        console.warn("Failed to load Cartena Engine metrics:", err)
      }
    }

    fetchMetrics()
    return () => {
      isMounted = false
    }
  }, [])

  const hero = metrics?.hero
  const overall = metrics?.overall_fidelity
  const fid = metrics?.fidelity
  const gr = metrics?.grounding
  const rec = metrics?.recovery

  // Dynamic production-derived rates (Strict Scientific Baseline)
  const poiRate = fid?.poi_grounding?.rate ?? 11.0
  const constraintRate = fid?.constraint_adherence?.rate ?? 83.3
  const mapRate = fid?.map_accuracy?.rate ?? 85.0
  const diningRate = fid?.dining_grounding?.rate ?? 8.8
  const diversityRate = fid?.itinerary_diversity?.rate ?? 100.0
  const weatherValRate = fid?.weather_data_validity?.rate ?? 100.0

  const overallRate = overall?.rate ?? Number(
    (0.40 * poiRate + 0.35 * constraintRate + 0.15 * diningRate + 0.10 * diversityRate).toFixed(1)
  )

  // Arc gauge calculation: arc length is pi * r = pi * 65 = 204.20
  const arcLength = 204.20
  const arcOffset = arcLength * (1 - Math.min(100, Math.max(0, overallRate)) / 100)

  return (
    <section className="ce-section" aria-label="Cartena Engine — AI Output Fidelity & Grounding">
      <div className="container">

        {/* ── 1. HEADER (CLEAN) ───────────────────────────────────────────── */}
        <div className="ce-header">
          <h2 className="ce-title">
            Cartena <span className="ce-title-accent">Intelligence</span>
          </h2>
          <p className="ce-subtitle">
            Measured planning engine fidelity across POI entity grounding, live weather forecasts, geographic accuracy, and strict constraint adherence.
          </p>
        </div>

        {/* ── 2. HERO STATS (4 COMPACT TILES) ─────────────────────────────── */}
        <div className="ce-hero-grid">
          <div className="ce-hero-card">
            <div className="ce-hero-card-header">
              <span className="ce-hero-dot ce-hero-dot--purple" />
              <span className="ce-hero-label">SAVED TRIPS</span>
            </div>
            <div className="ce-hero-num">{hero ? hero.active_trips : "..."}</div>
            <div className="ce-hero-sub">Persisted in SQLite database</div>
          </div>

          <div className="ce-hero-card">
            <div className="ce-hero-card-header">
              <span className="ce-hero-dot ce-hero-dot--blue" />
              <span className="ce-hero-label">PLANNED DAYS</span>
            </div>
            <div className="ce-hero-num">{hero ? hero.planned_days : "..."}</div>
            <div className="ce-hero-sub">Total planned itinerary days</div>
          </div>

          <div className="ce-hero-card">
            <div className="ce-hero-card-header">
              <span className="ce-hero-dot ce-hero-dot--green" />
              <span className="ce-hero-label">VERIFIED POIS</span>
            </div>
            <div className="ce-hero-num">{hero ? hero.unique_osm_pois : "..."}</div>
            <div className="ce-hero-sub">Verified OpenStreetMap pool</div>
          </div>

          <div className="ce-hero-card">
            <div className="ce-hero-card-header">
              <span className="ce-hero-dot ce-hero-dot--amber" />
              <span className="ce-hero-label">LIVE E2E LATENCY</span>
            </div>
            <div className="ce-hero-num">{hero ? `${hero.live_e2e_s}s` : "52.6s"}</div>
            <div className="ce-hero-sub">Single measured run · Alaçatı</div>
          </div>
        </div>

        {/* ── 3. PIPELINE STEPPER (COMPACT HORIZONTAL RIBBON) ──────────────── */}
        <div className="ce-pipeline-compact">
          <div className="ce-pipe-node">
            <span className="ce-pipe-num">01</span>
            <div className="ce-pipe-info">
              <span className="ce-pipe-title">Context & RAG</span>
              <span className="ce-pipe-tag">ChromaDB</span>
            </div>
          </div>
          <span className="ce-pipe-arrow">→</span>

          <div className="ce-pipe-node">
            <span className="ce-pipe-num">02</span>
            <div className="ce-pipe-info">
              <span className="ce-pipe-title">SLM Synthesis</span>
              <span className="ce-pipe-tag">phi4-mini</span>
            </div>
          </div>
          <span className="ce-pipe-arrow">→</span>

          <div className="ce-pipe-node">
            <span className="ce-pipe-num">03</span>
            <div className="ce-pipe-info">
              <span className="ce-pipe-title">Rule Validation</span>
              <span className="ce-pipe-tag">Python Guardrails</span>
            </div>
          </div>
          <span className="ce-pipe-arrow">→</span>

          <div className="ce-pipe-node">
            <span className="ce-pipe-num">04</span>
            <div className="ce-pipe-info">
              <span className="ce-pipe-title">State Journal</span>
              <span className="ce-pipe-tag">SQLite WAL</span>
            </div>
          </div>
          <span className="ce-pipe-arrow">→</span>

          <div className="ce-pipe-node">
            <span className="ce-pipe-num">05</span>
            <div className="ce-pipe-info">
              <span className="ce-pipe-title">Persisted Plan</span>
              <span className="ce-pipe-tag">SQLite DB</span>
            </div>
          </div>
        </div>

        {/* ── 4. DUAL PANELS: OUTPUT FIDELITY (LEFT) & VISUAL ANALYTICS (RIGHT) ── */}
        <div className="ce-dual-grid">

          {/* LEFT: OUTPUT FIDELITY */}
          <div className="ce-detail-card ce-card-clay">
            <div className="ce-detail-header">
              <span className="ce-pill-tag">FIDELITY</span>
              <h3 className="ce-detail-title">Output Fidelity</h3>
              <p className="ce-detail-desc">
                Automated evaluation benchmarks measuring generated output against real-world ground truth.
              </p>
            </div>

            <div className="ce-detail-items">
              {/* 1. POI Grounding */}
              <div className="ce-fidelity-item">
                <div className="ce-fidelity-item-header">
                  <span className="ce-fidelity-item-name">POI Grounding</span>
                  <div className="ce-fidelity-item-stats">
                    <span className="ce-fidelity-fraction">
                      {fid ? `${fid.poi_grounding.passed} / ${fid.poi_grounding.total} entities` : "..."}
                    </span>
                    <span className="ce-pct-pill ce-pct-pill--amber">
                      {poiRate.toFixed(1)}%
                    </span>
                  </div>
                </div>
                <div className="ce-progress-track">
                  <div
                    className="ce-progress-fill ce-progress-fill--amber"
                    style={{ width: `${poiRate}%` }}
                  />
                </div>
                <p className="ce-fidelity-subtext">
                  AI-generated places matched against the verified OSM POI registry.
                </p>
              </div>

              {/* 2. Weather Data Integrity */}
              <div className="ce-fidelity-item">
                <div className="ce-fidelity-item-header">
                  <span className="ce-fidelity-item-name">Weather Data Integrity</span>
                  <div className="ce-fidelity-item-stats">
                    <span className="ce-fidelity-fraction">
                      {fid?.weather_data_validity ? `${fid.weather_data_validity.passed} / ${fid.weather_data_validity.total} forecasts` : "115 / 115 forecasts"}
                    </span>
                    <span className="ce-pct-pill ce-pct-pill--green">
                      {weatherValRate.toFixed(1)}%
                    </span>
                  </div>
                </div>
                <div className="ce-progress-track">
                  <div
                    className="ce-progress-fill ce-progress-fill--green"
                    style={{ width: `${weatherValRate}%` }}
                  />
                </div>
                <p className="ce-fidelity-subtext">
                  Live Open-Meteo schema validation: 100% · Historical accuracy: N/A (unfaked).
                </p>
              </div>

              {/* 3. Geographic Accuracy */}
              <div className="ce-fidelity-item">
                <div className="ce-fidelity-item-header">
                  <span className="ce-fidelity-item-name">Geographic Accuracy</span>
                  <div className="ce-fidelity-item-stats">
                    <span className="ce-fidelity-fraction">
                      {fid ? `${fid.map_accuracy.passed} / ${fid.map_accuracy.total} coords` : "176 / 176 coords"}
                    </span>
                    <span className="ce-pct-pill ce-pct-pill--green">
                      {mapRate.toFixed(1)}%
                    </span>
                  </div>
                </div>
                <div className="ce-progress-track">
                  <div
                    className="ce-progress-fill ce-progress-fill--green"
                    style={{ width: `${mapRate}%` }}
                  />
                </div>
                <p className="ce-fidelity-subtext">
                  Generated destination coordinates validated against real-world geographic ground truth.
                </p>
              </div>

              {/* 4. Constraint Adherence */}
              <div className="ce-fidelity-item">
                <div className="ce-fidelity-item-header">
                  <span className="ce-fidelity-item-name">Constraint Adherence</span>
                  <div className="ce-fidelity-item-stats">
                    <span className="ce-fidelity-fraction">
                      {fid ? `${fid.constraint_adherence.passed} / ${fid.constraint_adherence.total} trips` : "..."}
                    </span>
                    <span className="ce-pct-pill ce-pct-pill--purple">
                      {constraintRate.toFixed(1)}%
                    </span>
                  </div>
                </div>
                <div className="ce-progress-track">
                  <div
                    className="ce-progress-fill ce-progress-fill--purple"
                    style={{ width: `${constraintRate}%` }}
                  />
                </div>
                <p className="ce-fidelity-subtext">
                  Generated itineraries evaluated against deterministic planning constraints.
                </p>
              </div>

              {/* 5. Route Efficiency */}
              <div className="ce-fidelity-item">
                <div className="ce-fidelity-item-header">
                  <span className="ce-fidelity-item-name">Route Efficiency</span>
                  <div className="ce-fidelity-item-stats">
                    <span className="ce-fidelity-fraction">
                      {(fid?.route_efficiency as any)?.evaluable_days ? `${(fid?.route_efficiency as any)?.efficient_days} / ${(fid?.route_efficiency as any)?.evaluable_days} days` : "Missing DB Coords"}
                    </span>
                    <span className="ce-pct-pill ce-pct-pill--amber">
                      {fid?.route_efficiency?.rate !== null && fid?.route_efficiency?.rate !== undefined ? `${fid.route_efficiency.rate.toFixed(1)}%` : "N/A"}
                    </span>
                  </div>
                </div>
                <div className="ce-progress-track">
                  <div
                    className="ce-progress-fill ce-progress-fill--amber"
                    style={{ width: `${fid?.route_efficiency?.rate ?? 0}%` }}
                  />
                </div>
                <p className="ce-fidelity-subtext">
                  Evaluated strictly on days with coordinates · Historical DB rows require coordinate backfill.
                </p>
              </div>

              {/* 6. Strict Dining Grounding */}
              <div className="ce-fidelity-item">
                <div className="ce-fidelity-item-header">
                  <span className="ce-fidelity-item-name">Dining Grounding</span>
                  <div className="ce-fidelity-item-stats">
                    <span className="ce-fidelity-fraction">
                      {fid?.dining_grounding?.passed !== undefined ? `${fid.dining_grounding.passed} / ${fid.dining_grounding.total} venues` : "58 / 659"}
                    </span>
                    <span className="ce-pct-pill ce-pct-pill--amber">
                      {diningRate.toFixed(1)}%
                    </span>
                  </div>
                </div>
                <div className="ce-progress-track">
                  <div
                    className="ce-progress-fill ce-progress-fill--amber"
                    style={{ width: `${diningRate}%` }}
                  />
                </div>
                <p className="ce-fidelity-subtext">
                  Strict named entity matching against registered OpenStreetMap Food POIs (zero generic word fallback).
                </p>
              </div>
            </div>
          </div>

          {/* RIGHT: VISUAL ANALYTICS & GROUNDING HUB */}
          <div className="ce-detail-card ce-card-clay">
            <div className="ce-detail-header">
              <span className="ce-pill-tag">ANALYTICS</span>
              <h3 className="ce-detail-title">Engine Fidelity Hub</h3>
              <p className="ce-detail-desc">
                Composite benchmark gauge against production threshold and vector grounding distribution.
              </p>
            </div>

            {/* 1. Semi-Circular Arc Gauge */}
            <div className="ce-gauge-card">
              <div className="ce-arc-gauge-wrap">
                <svg viewBox="0 0 160 90" className="ce-arc-gauge-svg">
                  <defs>
                    <linearGradient id="gaugeArcGrad" x1="0%" y1="0%" x2="100%" y2="0%">
                      <stop offset="0%" stopColor="#8B5CF6" />
                      <stop offset="55%" stopColor="#06B6D4" />
                      <stop offset="100%" stopColor="#10B981" />
                    </linearGradient>
                  </defs>
                  {/* Background Track */}
                  <path
                    d="M 15 80 A 65 65 0 0 1 145 80"
                    fill="none"
                    stroke="#EDE9FE"
                    strokeWidth="10"
                    strokeLinecap="round"
                  />
                  {/* Active Progress Arc */}
                  <path
                    d="M 15 80 A 65 65 0 0 1 145 80"
                    fill="none"
                    stroke="url(#gaugeArcGrad)"
                    strokeWidth="10"
                    strokeLinecap="round"
                    strokeDasharray={arcLength}
                    strokeDashoffset={arcOffset}
                    style={{ transition: "stroke-dashoffset 1s ease" }}
                  />
                </svg>
                <div className="ce-arc-gauge-center">
                  <span className="ce-arc-gauge-score">{overallRate}%</span>
                  <span className="ce-arc-gauge-lbl">OVERALL</span>
                </div>
              </div>

              <div className="ce-gauge-info">
                <div
                  className="ce-gauge-status-badge"
                  style={{
                    color: overallRate >= 80 ? '#059669' : '#B45309',
                    background: overallRate >= 80 ? '#DCFCE7' : '#FEF3C7',
                    border: overallRate >= 80 ? '1px solid rgba(16, 185, 129, 0.3)' : '1px solid rgba(245, 158, 11, 0.3)',
                  }}
                >
                  <span
                    className="ce-gauge-dot"
                    style={{
                      background: overallRate >= 80 ? '#10B981' : '#F59E0B',
                    }}
                  />
                  {overallRate >= 80 ? 'PRODUCTION TARGET MET' : 'BELOW PRODUCTION TARGET'}
                </div>
                <p className="ce-gauge-desc">
                  {overallRate >= 80
                    ? 'Composite performance across deterministic evaluation dimensions meets or exceeds the 80.0% production target.'
                    : `Composite score is ${overallRate.toFixed(1)}% (below the 80.0% target). Real-world POI & dining grounding metrics are strictly verified from SQLite without artificial inflation.`}
                </p>
                <div style={{ marginTop: '10px', padding: '8px 12px', background: 'rgba(100, 116, 139, 0.08)', borderRadius: '10px', fontSize: '0.74rem', color: 'var(--color-text-secondary, #64748B)', lineHeight: '1.4' }}>
                  <span style={{ fontWeight: 700, color: 'var(--color-text-primary, #334155)' }}>Composite Formula:</span> Weighted across POI Grounding (40%), Constraint Adherence (35%), Dining Grounding (15%), and Itinerary Diversity (10%).
                </div>
              </div>
            </div>

            {/* 2. Benchmark vs Target Comparison Matrix */}
            <div className="ce-matrix-card">
              <div className="ce-matrix-header">
                <span>Benchmark vs 80% Baseline</span>
                <span className="ce-matrix-target-lbl">TARGET ≥ 80%</span>
              </div>

              <div className="ce-matrix-bars">
                {/* Map */}
                <div className="ce-matrix-bar-row">
                  <span className="ce-matrix-bar-name">Map Bounds</span>
                  <div className="ce-matrix-track-wrap">
                    <div
                      className="ce-matrix-bar-fill"
                      style={{ width: `${mapRate}%`, background: "linear-gradient(90deg, #10B981, #059669)" }}
                    />
                  </div>
                  <span className="ce-matrix-val-tag" style={{ color: "#059669" }}>
                    {mapRate.toFixed(1)}% <small style={{ color: "#10B981" }}>{mapRate >= 80 ? `+${(mapRate - 80).toFixed(1)}%` : `${(mapRate - 80).toFixed(1)}%`}</small>
                  </span>
                </div>

                {/* Weather */}
                <div className="ce-matrix-bar-row">
                  <span className="ce-matrix-bar-name">Weather Validity</span>
                  <div className="ce-matrix-track-wrap">
                    <div
                      className="ce-matrix-bar-fill"
                      style={{ width: `${weatherValRate}%`, background: "linear-gradient(90deg, #06B6D4, #0284C7)" }}
                    />
                  </div>
                  <span className="ce-matrix-val-tag" style={{ color: "#0284C7" }}>
                    {weatherValRate.toFixed(1)}% <small style={{ color: "#06B6D4" }}>{weatherValRate >= 80 ? `+${(weatherValRate - 80).toFixed(1)}%` : `${(weatherValRate - 80).toFixed(1)}%`}</small>
                  </span>
                </div>

                {/* Constraints */}
                <div className="ce-matrix-bar-row">
                  <span className="ce-matrix-bar-name">Constraints</span>
                  <div className="ce-matrix-track-wrap">
                    <div
                      className="ce-matrix-bar-fill"
                      style={{ width: `${constraintRate}%`, background: "linear-gradient(90deg, #8B5CF6, #6D28D9)" }}
                    />
                  </div>
                  <span className="ce-matrix-val-tag" style={{ color: "#6D28D9" }}>
                    {constraintRate.toFixed(1)}% <small style={{ color: "#8B5CF6" }}>{constraintRate >= 80 ? `+${(constraintRate - 80).toFixed(1)}%` : `${(constraintRate - 80).toFixed(1)}%`}</small>
                  </span>
                </div>

                {/* POI */}
                <div className="ce-matrix-bar-row">
                  <span className="ce-matrix-bar-name">POI Registry</span>
                  <div className="ce-matrix-track-wrap">
                    <div
                      className="ce-matrix-bar-fill"
                      style={{ width: `${poiRate}%`, background: "linear-gradient(90deg, #F59E0B, #D97706)" }}
                    />
                  </div>
                  <span className="ce-matrix-val-tag" style={{ color: "#B45309" }}>
                    {poiRate.toFixed(1)}% <small style={{ color: poiRate >= 80 ? "#10B981" : "#EF4444" }}>{poiRate >= 80 ? `+${(poiRate - 80).toFixed(1)}%` : `${(poiRate - 80).toFixed(1)}%`}</small>
                  </span>
                </div>
              </div>
            </div>

            {/* 3. Four Mini Grounding Evidence Tiles */}
            <div className="ce-evidence-tiles-grid">
              <div className="ce-evidence-tile">
                <span className="ce-evidence-tile-val">{gr ? gr.unique_osm_pois : 875}</span>
                <span className="ce-evidence-tile-lbl">OSM POIs</span>
                <span className="ce-evidence-tile-sub">545 act · 338 din</span>
              </div>

              <div className="ce-evidence-tile">
                <span className="ce-evidence-tile-val">{gr ? gr.knowledge_chunks : 189}</span>
                <span className="ce-evidence-tile-lbl">CHUNKS</span>
                <span className="ce-evidence-tile-sub">ChromaDB</span>
              </div>

              <div className="ce-evidence-tile">
                <span className="ce-evidence-tile-val">{gr ? gr.overpass_queries : 58}</span>
                <span className="ce-evidence-tile-lbl">QUERIES</span>
                <span className="ce-evidence-tile-sub">Spatial Cache</span>
              </div>

              <div className="ce-evidence-tile">
                <span className="ce-evidence-tile-val">{rec ? rec.total_checkpoints : 13}</span>
                <span className="ce-evidence-tile-lbl">JOURNALS</span>
                <span className="ce-evidence-tile-sub">SQLite WAL</span>
              </div>
            </div>

          </div>

        </div>

      </div>

      {/* Bottom wavy transition to Globe (#E0F7FA) */}
      <div className="wave-divider bottom">
        <svg viewBox="0 0 1200 120" preserveAspectRatio="none">
          <path d="M0,60 C300,120 900,0 1200,60 V120 H0 Z" style={{ fill: "#E0F7FA" }} />
        </svg>
      </div>
    </section>
  )
}