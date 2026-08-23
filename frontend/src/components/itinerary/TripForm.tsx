import { useState, useEffect } from 'react'
import type { BudgetLevel, Interest, TripRequest, TripContext } from '../../types/itinerary'
import { Alert } from '../ui/Alert'

const INTERESTS: { value: Interest | string; label: string }[] = [
  { value: 'culture', label: 'Culture 🏛️' },
  { value: 'food', label: 'Food 🍣' },
  { value: 'nature', label: 'Nature 🌲' },
  { value: 'shopping', label: 'Shopping 🛍️' },
  { value: 'architecture', label: 'Architecture 🏛️' },
  { value: 'history', label: 'History 📜' },
  { value: 'art', label: 'Art 🎨' },
  { value: 'nightlife', label: 'Nightlife 🥂' },
  { value: 'adventure', label: 'Adventure 🏕️' },
  { value: 'relaxation', label: 'Relaxation 🌴' },
]

const BUDGETS: { value: BudgetLevel; label: string }[] = [
  { value: 'backpacker', label: 'Backpacker' },
  { value: 'low', label: 'Moderate' },
  { value: 'medium', label: 'Premium' },
  { value: 'high', label: 'Luxury' },
  { value: 'luxury', label: 'Ultra' },
  { value: 'ultra_luxury', label: 'Ultra Luxury' },
]

interface TripFormProps {
  onGenerate: (request: TripRequest) => void;
  isGenerating: boolean;
  onCancel: () => void;
  engineOffline?: boolean;
  initialDestination?: string;
}

// ── Number badges: ① ② ③ … ──────────────────────────────────────────────────
const CIRCLED_DIGITS = ['①', '②', '③', '④', '⑤', '⑥', '⑦', '⑧', '⑨', '⑩']
export function badge(idx: number): string {
  return CIRCLED_DIGITS[idx] ?? `${idx + 1}.`
}



export function TripForm({ onGenerate, isGenerating, onCancel, engineOffline = false, initialDestination = '' }: TripFormProps) {
  // Single Page Form State

  // Step 1: Destinations
  const [destInput, setDestInput] = useState(initialDestination)
  const [destinations, setDestinations] = useState<string[]>(initialDestination ? [initialDestination] : [])
  const [duration, setDuration] = useState(7)

  // Step 2: Route & Allocations
  const [originCity, setOriginCity] = useState('')
  const [returnCity, setReturnCity] = useState('')
  const [startDate, setStartDate] = useState('')
  const [allocations, setAllocations] = useState<Record<string, number>>({})

  const [formError, setFormError] = useState<string | null>(null)

  // Initialize or update allocations when destinations change
  useEffect(() => {
    setAllocations(prev => {
      const newAlloc = { ...prev }
      destinations.forEach(d => {
        if (!(d in newAlloc)) newAlloc[d] = 0
      })
      // Remove deleted destinations
      Object.keys(newAlloc).forEach(k => {
        if (!destinations.includes(k)) delete newAlloc[k]
      })
      return newAlloc
    })
  }, [destinations])

  const totalAllocated = Object.values(allocations).reduce((a, b) => a + b, 0)
  const isAllocationComplete = totalAllocated === duration
  const allocationDiff = totalAllocated - duration

  // Step 3: Vibes
  const [budget, setBudget] = useState<BudgetLevel>('medium')
  const [interests, setInterests] = useState<string[]>(['nature', 'culture'])
  const [notes, setNotes] = useState('')

  // ── Step 1 helpers ──────────────────────────────────────────────────────────

  const addDestination = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') {
      e.preventDefault()
      const val = destInput.trim()
      if (val && !destinations.includes(val)) {
        setDestinations([...destinations, val])
        setDestInput('')
      }
    }
  }

  const removeDestination = (idx: number) => {
    setDestinations(destinations.filter((_, i) => i !== idx))
  }

  const moveUp = (idx: number) => {
    if (idx === 0) return
    const next = [...destinations]
    ;[next[idx - 1], next[idx]] = [next[idx], next[idx - 1]]
    setDestinations(next)
  }

  const moveDown = (idx: number) => {
    if (idx === destinations.length - 1) return
    const next = [...destinations]
    ;[next[idx], next[idx + 1]] = [next[idx + 1], next[idx]]
    setDestinations(next)
  }

  // ── Step 2 helpers ──────────────────────────────────────────────────────────

  const updateAllocation = (dest: string, delta: number) => {
    setAllocations(prev => {
      const current = prev[dest] || 0
      const next = Math.max(0, current + delta)
      return { ...prev, [dest]: next }
    })
  }

  const validateForm = () => {
    if (destinations.length === 0 && !destInput.trim()) {
      setFormError('Please add at least one destination.')
      return false
    }
    if (!startDate) {
      setFormError('Please select a trip start date.')
      return false
    }
    if (!isAllocationComplete) {
      setFormError(`Please allocate exactly ${duration} days. You have ${totalAllocated} assigned.`)
      return false
    }
    setFormError(null)
    return true
  }

  const toggleInterest = (val: string) => {
    setInterests((prev) =>
      prev.includes(val) ? prev.filter((i) => i !== val) : [...prev, val]
    )
  }

  // ── Submit ──────────────────────────────────────────────────────────────────

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()

    // Auto-commit pending destination
    let finalDestinations = [...destinations]
    if (destInput.trim() && !finalDestinations.includes(destInput.trim())) {
      finalDestinations.push(destInput.trim())
      setDestinations(finalDestinations)
    }

    if (!validateForm()) return
    if (finalDestinations.length === 0 || interests.length === 0 || !isAllocationComplete || !startDate) return

    const tripContext: TripContext | undefined = (originCity.trim() || returnCity.trim()) ? {
      origin_city: originCity.trim() || 'Unknown',
      origin_country: 'Auto',
      return_city: returnCity.trim() || undefined,
      return_country: returnCity.trim() ? 'Auto' : undefined,
      travel_legs: []
    } : undefined

    onGenerate({
      destination: finalDestinations[0],
      destinations: finalDestinations,
      duration_days: duration,
      budget,
      interests: interests as Interest[],
      notes: notes.trim() || undefined,
      start_date: startDate,
      trip_context: tripContext,
      allocation_mode: 'USER',
      allocations: allocations,
      use_travel_history: false
    })
  }

  const isDisabled = isGenerating || engineOffline

  return (
    <div className="card animate-fade-up" style={{ padding: 'var(--space-8)' }}>
      {formError && (
        <div style={{ marginBottom: 'var(--space-6)' }}>
          <Alert type="error" title="Oops!" message={formError} />
        </div>
      )}

      <form onSubmit={handleSubmit} onKeyDown={(e) => { if (e.key === 'Enter' && e.target instanceof HTMLInputElement && e.target.type !== 'submit') e.preventDefault(); }} noValidate>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-12)' }}>
          {/* ── Section 1: Destinations ────────────────────────────────────────── */}
          <div className="animate-fade-up">
            <h3 style={{ marginBottom: 'var(--space-4)', fontSize: 'var(--text-2xl)', fontWeight: 800, letterSpacing: '-0.5px' }}>Where to?</h3>

            <div className="form-group">
              <label className="form-label" style={{ display: 'flex', justifyContent: 'space-between' }}>
                <span>Destinations</span>
                <span style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)', fontWeight: 500 }}>
                  Press Enter to add · Use ↑↓ to reorder
                </span>
              </label>

              {/* Ordered destination pills */}
              {destinations.length > 0 && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginBottom: '16px' }}>
                  {destinations.map((d, idx) => (
                    <div
                      key={`${d}-${idx}`}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: '12px',
                        background: 'var(--color-surface-1)',
                        border: '1px solid var(--color-surface-3)',
                        borderRadius: '16px',
                        padding: '8px 12px 8px 16px',
                        boxShadow: '0 2px 4px rgba(0,0,0,0.02), inset 0 1px 0 rgba(255,255,255,0.4)',
                      }}
                    >
                      {/* Sequence badge */}
                      <span style={{
                        fontSize: '1.1rem',
                        color: 'var(--color-primary)',
                        fontWeight: 800,
                        minWidth: '24px',
                        userSelect: 'none',
                      }}>
                        {badge(idx)}
                      </span>

                      {/* City name */}
                      <span style={{ flex: 1, fontWeight: 700, fontSize: 'var(--text-md)', color: 'var(--color-text)' }}>
                        {d}
                      </span>

                      {/* Up / Down buttons */}
                      <div style={{ display: 'flex', flexDirection: 'column', gap: '2px', background: 'var(--color-surface-2)', borderRadius: '6px', padding: '2px' }}>
                        <button
                          type="button"
                          onClick={() => moveUp(idx)}
                          disabled={idx === 0 || isDisabled}
                          style={{
                            background: 'none', border: 'none',
                            cursor: idx === 0 ? 'default' : 'pointer',
                            opacity: idx === 0 ? 0.3 : 0.8,
                            padding: '2px 4px', fontSize: '0.7rem', lineHeight: 1,
                          }}
                        >▲</button>
                        <button
                          type="button"
                          onClick={() => moveDown(idx)}
                          disabled={idx === destinations.length - 1 || isDisabled}
                          style={{
                            background: 'none', border: 'none',
                            cursor: idx === destinations.length - 1 ? 'default' : 'pointer',
                            opacity: idx === destinations.length - 1 ? 0.3 : 0.8,
                            padding: '2px 4px', fontSize: '0.7rem', lineHeight: 1,
                          }}
                        >▼</button>
                      </div>

                      {/* Remove */}
                      <button
                        type="button"
                        onClick={() => removeDestination(idx)}
                        disabled={isDisabled}
                        style={{
                          background: 'none', border: 'none', cursor: 'pointer',
                          fontSize: '1rem', color: 'var(--color-text-muted)',
                          padding: '4px 8px', borderRadius: '8px',
                        }}
                      >✕</button>
                    </div>
                  ))}
                </div>
              )}

              <input
                type="text"
                className="form-input"
                placeholder="e.g. Kyoto, Japan"
                value={destInput}
                onChange={(e) => setDestInput(e.target.value)}
                onKeyDown={addDestination}
                disabled={isDisabled}
                style={{ borderRadius: '16px' }}
              />
            </div>

            <div className="form-group" style={{ marginTop: 'var(--space-6)' }}>
              <label className="form-label">Total Days</label>
              <input
                type="number"
                min={1}
                max={30}
                className="form-input"
                value={duration}
                onChange={(e) => setDuration(parseInt(e.target.value) || 1)}
                disabled={isDisabled}
                style={{ borderRadius: '16px', maxWidth: '200px' }}
              />
            </div>
          </div>

          {/* ── Section 2: Route Context & Day Allocation ──────────────────────── */}
          <div className="animate-fade-up">
          <h3 style={{ marginBottom: 'var(--space-4)', fontSize: 'var(--text-2xl)', fontWeight: 800, letterSpacing: '-0.5px' }}>Your Journey</h3>

            <div style={{
              background: 'var(--color-surface-2)',
              borderRadius: '20px',
              padding: '24px',
              boxShadow: 'inset 0 2px 4px rgba(0,0,0,0.03)',
              marginBottom: 'var(--space-8)'
            }}>
              
              {/* Origin & Date */}
              <div style={{ display: 'flex', gap: '16px', marginBottom: '20px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '16px', flex: 1 }}>
                  <span style={{ fontSize: '1.2rem', opacity: 0.8 }}>🛫</span>
                  <input 
                    type="text" 
                    className="form-input" 
                    value={originCity} 
                    onChange={(e) => setOriginCity(e.target.value)} 
                    placeholder="Starting from (e.g. Istanbul)" 
                    style={{ flex: 1, background: 'var(--color-surface-1)', border: 'none' }}
                  />
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '16px', flex: 1 }}>
                  <span style={{ fontSize: '1.2rem', opacity: 0.8 }}>📅</span>
                  <input 
                    type="date" 
                    className="form-input" 
                    value={startDate} 
                    onChange={(e) => setStartDate(e.target.value)} 
                    style={{ flex: 1, background: 'var(--color-surface-1)', border: 'none', color: startDate ? 'inherit' : '#9ca3af' }}
                  />
                </div>
              </div>
              

              {/* Destinations */}
              <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', paddingLeft: '8px', borderLeft: '2px dashed var(--color-border)', marginLeft: '12px', marginBottom: '20px' }}>
                {destinations.map((dest, i) => (
                  <div key={dest} style={{ 
                    display: 'flex', alignItems: 'center', justifyContent: 'space-between', 
                    background: 'var(--color-surface-1)', padding: '12px 16px', borderRadius: '16px',
                    marginLeft: '20px', position: 'relative'
                  }}>
                    <div style={{ position: 'absolute', left: '-29px', width: '20px', height: '2px', background: 'var(--color-border)' }} />
                    
                    <span style={{ fontWeight: 700, fontSize: '1.1rem' }}>{badge(i)} {dest}</span>
                    
                    <div style={{ display: 'flex', alignItems: 'center', gap: '12px', background: 'var(--color-surface-2)', padding: '4px', borderRadius: '12px' }}>
                      <button type="button" onClick={() => updateAllocation(dest, -1)} disabled={allocations[dest] <= 0} style={{ width: '32px', height: '32px', borderRadius: '8px', border: 'none', background: 'var(--color-surface-1)', fontWeight: 800, cursor: 'pointer' }}>-</button>
                      <span style={{ fontWeight: 700, minWidth: '50px', textAlign: 'center' }}>{allocations[dest] || 0} {allocations[dest] === 1 ? 'day' : 'days'}</span>
                      <button type="button" onClick={() => updateAllocation(dest, 1)} disabled={totalAllocated >= duration} style={{ width: '32px', height: '32px', borderRadius: '8px', border: 'none', background: 'var(--color-surface-1)', fontWeight: 800, cursor: 'pointer' }}>+</button>
                    </div>
                  </div>
                ))}
              </div>

              {/* Return */}
              <div style={{ display: 'flex', alignItems: 'center', gap: '16px', marginBottom: '24px' }}>
                <span style={{ fontSize: '1.2rem', opacity: 0.8 }}>🛬</span>
                <input 
                  type="text" 
                  className="form-input" 
                  value={returnCity} 
                  onChange={(e) => setReturnCity(e.target.value)} 
                  placeholder="Returning to (e.g. Istanbul)" 
                  style={{ flex: 1, background: 'var(--color-surface-1)', border: 'none' }}
                />
              </div>

              {/* Status Bar */}
              <div style={{ 
                display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '12px',
                padding: '16px', borderRadius: '16px',
                background: isAllocationComplete ? 'rgba(34, 197, 94, 0.1)' : 'rgba(239, 68, 68, 0.1)',
                color: isAllocationComplete ? '#15803d' : '#b91c1c',
                fontWeight: 700
              }}>
                <span style={{ fontSize: '1.2rem' }}>{totalAllocated} / {duration} days</span>
                {isAllocationComplete ? (
                  <span>✓ Perfect</span>
                ) : allocationDiff > 0 ? (
                  <span>⚠️ Remove {allocationDiff} day{allocationDiff > 1 ? 's' : ''}</span>
                ) : (
                  <span>⚠️ Assign {Math.abs(allocationDiff)} more day{Math.abs(allocationDiff) > 1 ? 's' : ''}</span>
                )}
              </div>
            </div>
          </div>
        </div>

        {/* ── Section 3: Vibe ───────────────────────────────────────────────── */}
        <div className="animate-fade-up" style={{ marginTop: 'var(--space-12)' }}>
          <h3 style={{ marginBottom: 'var(--space-4)', fontSize: 'var(--text-2xl)', fontWeight: 800, letterSpacing: '-0.5px' }}>What's your vibe?</h3>

            <div className="form-group">
              <div className="tag-group">
                {INTERESTS.map((interest) => (
                  <button key={interest.value} type="button" className={`tag ${interests.includes(interest.value) ? 'tag--selected' : ''}`} onClick={() => toggleInterest(interest.value)} disabled={isDisabled}>
                    {interest.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="form-group" style={{ marginBottom: 'var(--space-8)', marginTop: 'var(--space-6)' }}>
              <label className="form-label">Budget Level</label>
              <div className="tag-group">
                {BUDGETS.map((b) => (
                  <button key={b.value} type="button" className={`tag ${budget === b.value ? 'tag--selected' : ''}`} style={{ background: budget === b.value ? 'var(--color-warning)' : undefined, color: budget === b.value ? '#000' : undefined, borderColor: budget === b.value ? 'var(--color-warning)' : undefined }} onClick={() => setBudget(b.value as BudgetLevel)} disabled={isDisabled}>
                    {b.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="form-group" style={{ marginBottom: 'var(--space-8)' }}>
              <label className="form-label">Optional Preferences / Notes</label>
              <textarea
                className="form-input"
                placeholder="Tell Cartena anything else about your trip... e.g., 'Traditional local food and nature experiences.'"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                disabled={isDisabled}
                style={{ borderRadius: '16px', minHeight: '100px', resize: 'vertical' }}
              />
          </div>
        </div>

        {engineOffline && (
          <div style={{ marginBottom: 'var(--space-6)', marginTop: 'var(--space-8)' }}>
            <Alert type="warning" title="AI Engine Offline" message="Start the AI engine to generate itineraries." />
          </div>
        )}

        <div style={{ display: 'flex', gap: '16px', marginTop: 'var(--space-12)' }}>
          <button type="submit" disabled={isDisabled} className="btn btn-primary btn-lg" style={{ flex: 1, borderRadius: '16px' }}>
            {isGenerating ? 'Building Journey...' : 'Build Journey'}
          </button>
        </div>

        {isGenerating && (
          <button type="button" onClick={onCancel} className="btn btn-ghost btn-lg" style={{ width: '100%', marginTop: '16px' }}>
            Cancel
          </button>
        )}
      </form>
    </div>
  )
}
