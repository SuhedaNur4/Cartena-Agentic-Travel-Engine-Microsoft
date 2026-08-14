import { useEffect, useState, useCallback } from 'react'
import { InteractiveGlobe } from '../components/globe/InteractiveGlobe'
import type { VisitedPlace, GeocodingResult } from '../types/travelMemory'
import { getVisitedPlaces, addVisitedPlace, removeVisitedPlace, searchLocation } from '../api/travelMemory'
import { Search, MapPin, X, Trash2 } from 'lucide-react'

export function MyJourney() {
  const [places, setPlaces] = useState<VisitedPlace[]>([])
  const [loading, setLoading] = useState(true)
  const [searchQuery, setSearchQuery] = useState('')
  const [searchResults, setSearchResults] = useState<GeocodingResult[]>([])
  const [selectedPlace, setSelectedPlace] = useState<VisitedPlace | null>(null)
  const [addingId, setAddingId] = useState<string | null>(null)
  const [hoveredPlaceId, setHoveredPlaceId] = useState<string | null>(null)

  const loadPlaces = useCallback(async () => {
    try {
      setLoading(true)
      const data = await getVisitedPlaces()
      setPlaces(data)
    } catch {
      console.error('Could not load travel memory.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadPlaces()
  }, [loadPlaces])

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!searchQuery.trim()) return
    try {
      const results = await searchLocation(searchQuery)
      setSearchResults(results)
      if (results.length === 0) console.log(`No results for "${searchQuery}".`)
    } catch {
      console.error('Search failed.')
    }
  }

  const handleAddPlace = async (result: GeocodingResult) => {
    setAddingId(`${result.latitude}-${result.longitude}`)
    try {
      const newPlace = await addVisitedPlace({
        country: result.country,
        city: result.city,
        latitude: result.latitude,
        longitude: result.longitude,
      })
      setPlaces(prev => [newPlace, ...prev])
      setSearchQuery('')
      setSearchResults([])
    } catch (e: unknown) {
      console.error(e instanceof Error ? e.message : 'Failed to add place.')
    } finally {
      setAddingId(null)
    }
  }

  const handleRemovePlace = async (id: string) => {
    try {
      await removeVisitedPlace(id)
      setPlaces(prev => prev.filter(p => p.id !== id))
      if (selectedPlace?.id === id) setSelectedPlace(null)
    } catch {
      console.error('Failed to remove place.')
    }
  }

  const uniqueCountries = new Set(places.map(p => p.country)).size
  const uniqueCities = new Set(places.map(p => p.city).filter(Boolean)).size

  return (
    <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
      
      {/* ── LEFT COLUMN: STATS & GLOBE ────────────────────────────────────────── */}
      <div style={{ flex: '1 1 65%', display: 'flex', flexDirection: 'column', position: 'relative', background: '#E0F7FA' }}>
        
        {/* Header Stats */}
        <div style={{ padding: 'var(--space-8) var(--space-12)', display: 'flex', alignItems: 'center', justifyContent: 'space-between', zIndex: 10, position: 'absolute', top: 0, left: 0, right: 0 }}>
          <h1 style={{ fontSize: 'var(--text-5xl)', color: '#1B4332', margin: 0, fontWeight: 800 }}>
            Your world,<br/><span>mapped.</span>
          </h1>
          <div style={{ display: 'flex', gap: 'var(--space-12)' }}>
            <div>
              <div style={{ fontFamily: 'var(--font-editorial)', fontSize: '5rem', color: '#1B4332', lineHeight: 1 }}>{uniqueCountries}</div>
              <div style={{ fontFamily: 'var(--font-ui)', fontSize: '1rem', textTransform: 'uppercase', letterSpacing: '2px', color: '#2D6A4F', marginTop: '8px', fontWeight: 700 }}>Countries</div>
            </div>
            <div>
              <div style={{ fontFamily: 'var(--font-editorial)', fontSize: '5rem', color: '#1B4332', lineHeight: 1 }}>{uniqueCities}</div>
              <div style={{ fontFamily: 'var(--font-ui)', fontSize: '1rem', textTransform: 'uppercase', letterSpacing: '2px', color: '#2D6A4F', marginTop: '8px', fontWeight: 700 }}>Cities</div>
            </div>
          </div>
        </div>

        {/* Globe Container */}
        <div style={{ flex: 1, width: '100%', height: '100%' }}>
          <InteractiveGlobe
            places={places}
            onPlaceClick={setSelectedPlace}
            mode="interactive"
          />
        </div>
      </div>

      {/* ── RIGHT COLUMN: MEMORY LOG ────────────────────────────────────────── */}
      <div style={{ flex: '0 0 35%', minWidth: '400px', background: 'var(--color-surface)', borderLeft: '1px solid var(--color-border)', display: 'flex', flexDirection: 'column' }}>
        
        {/* Search Header */}
        <div style={{ padding: 'var(--space-8)' }}>
          <h2 style={{ fontSize: 'var(--text-2xl)', marginBottom: 'var(--space-4)' }}>Add memory</h2>
          <div style={{ background: 'var(--color-bg)', padding: 'var(--space-2) var(--space-4)', borderRadius: 'var(--radius-pill)', border: '1px solid var(--color-border)', display: 'flex', alignItems: 'center' }}>
            <form onSubmit={handleSearch} style={{ display: 'flex', alignItems: 'center', gap: '8px', width: '100%' }}>
              <Search size={18} color="var(--color-text-muted)" />
              <input
                type="text"
                placeholder="Search destination..."
                value={searchQuery}
                onChange={e => setSearchQuery(e.target.value)}
                style={{ flex: 1, border: 'none', outline: 'none', background: 'transparent', fontFamily: 'var(--font-ui)', fontSize: '1rem', color: 'var(--color-text)' }}
              />
              {searchQuery && (
                <button type="button" onClick={() => { setSearchQuery(''); setSearchResults([]) }} style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--color-text-muted)' }}>
                  <X size={16} />
                </button>
              )}
            </form>
          </div>
        </div>

        {/* Search Results Dropdown-like Area */}
        {searchResults.length > 0 && (
          <div style={{ borderBottom: '1px solid var(--color-border)', background: 'var(--color-surface-2)' }}>
            {searchResults.map((res, i) => {
              const key = `${res.latitude}-${res.longitude}`
              const isAdding = addingId === key
              return (
                <div key={i} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '16px 32px', borderBottom: i < searchResults.length - 1 ? '1px solid var(--color-border)' : 'none' }}>
                  <div>
                    <div style={{ fontFamily: 'var(--font-ui)', fontWeight: 600, fontSize: '14px', color: 'var(--color-text)' }}>{res.city ? res.city : res.country}</div>
                    <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)' }}>{res.city ? res.country : ''}</div>
                  </div>
                  <button onClick={() => handleAddPlace(res)} disabled={isAdding} className="btn btn-primary" style={{ padding: '6px 16px', fontSize: '12px' }}>
                    {isAdding ? 'Adding...' : 'Add'}
                  </button>
                </div>
              )
            })}
          </div>
        )}

        {/* Selected Place Overlay/Card */}
        {selectedPlace && (
          <div style={{ padding: 'var(--space-8)', background: '#4CAF50', color: 'var(--color-bg)', position: 'relative' }}>
            <button onClick={() => setSelectedPlace(null)} style={{ position: 'absolute', top: 'var(--space-4)', right: 'var(--space-4)', background: 'none', border: 'none', color: 'var(--color-bg)', cursor: 'pointer' }}>
              <X size={20} />
            </button>
            <div style={{ fontFamily: 'var(--font-editorial)', fontSize: 'var(--text-3xl)', marginBottom: '8px' }}>
              {selectedPlace.city ?? selectedPlace.country}
            </div>
            <div style={{ fontFamily: 'var(--font-ui)', fontSize: '0.875rem', opacity: 0.8, marginBottom: '16px' }}>
              {selectedPlace.city ? selectedPlace.country : 'Country'}
            </div>
            <button
              onClick={() => handleRemovePlace(selectedPlace.id)}
              className="btn btn-secondary"
              style={{ padding: '8px 16px', fontSize: '0.875rem', display: 'flex', alignItems: 'center', gap: '8px' }}
            >
              <Trash2 size={16} /> Remove Memory
            </button>
          </div>
        )}

        {/* Places Log */}
        <div style={{ flex: 1, padding: 'var(--space-8)', overflowY: 'auto' }}>
          <div style={{ fontSize: '0.75rem', fontWeight: 600, letterSpacing: '0.1em', textTransform: 'uppercase', color: 'var(--color-text-secondary)', marginBottom: 'var(--space-4)' }}>
            Memory Log
          </div>
          {places.length === 0 && !loading && (
            <div style={{ fontSize: '0.875rem', color: 'var(--color-text-secondary)' }}>No memories recorded yet.</div>
          )}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {places.map(p => (
              <div
                key={p.id}
                onClick={() => setSelectedPlace(p)}
                onMouseEnter={() => setHoveredPlaceId(p.id)}
                onMouseLeave={() => setHoveredPlaceId(null)}
                className="card card--interactive"
                style={{
                  padding: '16px',
                  background: selectedPlace?.id === p.id || hoveredPlaceId === p.id ? 'var(--color-surface-2)' : 'var(--color-surface)',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '16px',
                  border: selectedPlace?.id === p.id ? '2px solid var(--color-brand)' : '2px solid var(--color-border)',
                }}
              >
                <div style={{ width: '32px', height: '32px', borderRadius: '50%', background: 'var(--color-surface-3)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                  <MapPin size={16} color={selectedPlace?.id === p.id || hoveredPlaceId === p.id ? 'var(--color-brand)' : 'var(--color-text-muted)'} />
                </div>
                <div>
                  <div style={{ fontFamily: 'var(--font-ui)', fontWeight: 600, fontSize: '0.875rem', color: 'var(--color-text)' }}>
                    {p.city ?? p.country}
                  </div>
                  <div style={{ fontFamily: 'var(--font-ui)', fontSize: '0.75rem', color: 'var(--color-text-secondary)' }}>
                    {p.city ? p.country : 'Country'}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>

      </div>
    </div>
  )
}
