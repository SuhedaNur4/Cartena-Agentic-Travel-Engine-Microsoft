import { useRef, useEffect, useState, useCallback } from 'react'
import Globe from 'react-globe.gl'
import type { GlobeMethods } from 'react-globe.gl'
import type { VisitedPlace } from '../../types/travelMemory'

interface InteractiveGlobeProps {
  places: VisitedPlace[]
  onPlaceClick?: (place: VisitedPlace) => void
  mode?: 'interactive' | 'showcase'
}

/**
 * InteractiveGlobe — stylized dark travel globe for Cartena.
 *
 * Design intent:
 *   - Dark night-Earth texture: cities glow, continents are dim and readable.
 *   - Soft blue atmosphere halo.
 *   - Warm orange dots = visited places, always the focal point.
 *   - Labels (city names) visible in interactive mode only.
 *
 * mode="interactive": full controls, labels, click to select a place.
 * mode="showcase"   : auto-rotate, no zoom/pan, no labels.
 */
export function InteractiveGlobe({ places, onPlaceClick, mode = 'interactive' }: InteractiveGlobeProps) {
  const globeRef = useRef<GlobeMethods | undefined>(undefined)
  const [dimensions, setDimensions] = useState({ width: 600, height: 600 })
  const containerRef = useRef<HTMLDivElement>(null)
  const [countries, setCountries] = useState<{ features: any[] }>({ features: [] })

  useEffect(() => {
    fetch('https://unpkg.com/globe.gl/example/datasets/ne_110m_admin_0_countries.geojson')
      .then(res => res.json())
      .then(data => setCountries(data))
      .catch(err => console.error("Could not load globe data", err))
  }, [])

  // Fill the parent container using ResizeObserver
  const updateDimensions = useCallback(() => {
    if (containerRef.current) {
      const { offsetWidth, offsetHeight } = containerRef.current
      if (offsetWidth > 0 && offsetHeight > 0) {
        setDimensions({ width: offsetWidth, height: offsetHeight })
      }
    }
  }, [])

  useEffect(() => {
    updateDimensions()
    const ro = new ResizeObserver(updateDimensions)
    if (containerRef.current) ro.observe(containerRef.current)
    return () => ro.disconnect()
  }, [updateDimensions])

  // Configure controls after globe and dimensions are ready
  useEffect(() => {
    if (!globeRef.current) return
    const controls = globeRef.current.controls()

    if (mode === 'showcase') {
      controls.autoRotate = true
      controls.autoRotateSpeed = 0.7
      controls.enableZoom = false
      controls.enablePan = false
      globeRef.current.pointOfView({ lat: 25, lng: 20, altitude: 2.2 }, 0)
    } else {
      controls.autoRotate = false
      controls.enableZoom = true
      controls.minDistance = 200
      controls.maxDistance = 700
    }
  }, [mode, dimensions])

  // Visited place dots — Sunset Orange
  const pointData = places.map(p => ({
    lat: p.latitude,
    lng: p.longitude,
    altitude: 0.05,
    radius: mode === 'interactive' ? 1.5 : 1.0,
    color: '#FFA07A', // Warm Peach
    place: p,
  }))

  // Labels — shown in interactive mode only
  const labelData = places.map(p => ({
    lat: p.latitude,
    lng: p.longitude,
    text: p.city ?? p.country,
    place: p,
  }))

  // Create custom globe material for Mist Blue Ocean
  const [globeMaterial, setGlobeMaterial] = useState<any>(null)
  useEffect(() => {
    import('three').then(THREE => {
      const material = new THREE.MeshPhongMaterial({
        color: '#FFFFFF', // Pure cloud white
        transparent: true,
        opacity: 0.95
      } as any)
      setGlobeMaterial(material)
    })
  }, [])

  return (
    <div ref={containerRef} style={{ width: '100%', height: '100%', position: 'relative' }}>
      {globeMaterial && (
        <Globe
          ref={globeRef}
          width={dimensions.width}
          height={dimensions.height}
          backgroundColor="rgba(0,0,0,0)"

          // Base Globe
          showGlobe={true}
          globeImageUrl={null as any}
          globeMaterial={globeMaterial}
          
          // Atmosphere
          showAtmosphere={true}
          atmosphereColor="#E8F0FE" // Soft Sky Blue glow
          atmosphereAltitude={0.15}

          // ── Continents (Data-Viz Hexagons instead of solid polys) ────────
          hexPolygonsData={countries.features}
          hexPolygonResolution={3}
          hexPolygonMargin={0.2}
          hexPolygonColor={() => '#9FA8DA'} // Soft Indigo
          hexPolygonAltitude={0.015}

          // ── Visited place orange dots ─────────────────────────────────────
          pointsData={pointData}
          pointLat={d => (d as typeof pointData[0]).lat}
          pointLng={d => (d as typeof pointData[0]).lng}
          pointAltitude={d => (d as typeof pointData[0]).altitude}
          pointRadius={d => (d as typeof pointData[0]).radius}
          pointColor={d => (d as typeof pointData[0]).color}
          pointsMerge={false}
          onPointClick={(d) => {
            if (mode === 'interactive' && onPlaceClick) {
              onPlaceClick((d as typeof pointData[0]).place)
            }
          }}

          // ── City labels (interactive mode only) ───────────────────────────
          labelsData={mode === 'interactive' ? labelData : []}
          labelLat={d => (d as typeof labelData[0]).lat}
          labelLng={d => (d as typeof labelData[0]).lng}
          labelText={d => (d as typeof labelData[0]).text}
          labelSize={1.5}
          labelDotRadius={0}
          labelColor={() => '#1A237E'} // Navy blue
          labelResolution={3}
          labelAltitude={0.06}
          onLabelClick={(d) => {
            if (mode === 'interactive' && onPlaceClick) {
              onPlaceClick((d as typeof labelData[0]).place)
            }
          }}
        />
      )}
    </div>
  )
}
