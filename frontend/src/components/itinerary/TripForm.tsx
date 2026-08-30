import { useState, useEffect } from 'react'
import type { BudgetLevel, Interest, TripRequest } from '../../types/itinerary'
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

const BUDGETS: { value: BudgetLevel; emoji: string; label: string; desc: string }[] = [
  { value: 'backpacker', emoji: '🎒', label: 'Backpacker', desc: 'Hostels & street food' },
  { value: 'low', emoji: '🪙', label: 'Budget', desc: 'Affordable hotels & local dining' },
  { value: 'medium', emoji: '💳', label: 'Standard', desc: 'Comfortable 3-4★ & popular spots' },
  { value: 'high', emoji: '✨', label: 'Luxury', desc: '4-5★ hotels & fine dining' },
  { value: 'luxury', emoji: '👑', label: 'Premium Luxury', desc: '5★ boutique & gourmet dining' },
  { value: 'ultra_luxury', emoji: '💎', label: 'Ultra Luxury', desc: 'Exclusive VIP experiences' },
]

interface TripFormProps {
  onGenerate: (request: TripRequest) => void
  isGenerating: boolean
  onCancel: () => void
  engineOffline?: boolean
  initialDestination?: string
}

// ── Number badges: ① ② ③ … ──────────────────────────────────────────────────
const CIRCLED_DIGITS = ['①', '②', '③', '④', '⑤', '⑥', '⑦', '⑧', '⑨', '⑩']
export function badge(idx: number): string {
  return CIRCLED_DIGITS[idx] ?? `${idx + 1}.`
}

export function TripForm({
  onGenerate,
  isGenerating,
  onCancel,
  engineOffline = false,
  initialDestination = '',
}: TripFormProps) {
  // Step 1: Destinations (starts completely empty by default)
  const [destInput, setDestInput] = useState('')
  const [destinations, setDestinations] = useState<string[]>(() => {
    return initialDestination.trim() ? [initialDestination.trim()] : []
  })

  // Step 2: Route & Allocations
  const [startDate, setStartDate] = useState('')
  const [allocations, setAllocations] = useState<Record<string, number>>({})

  const [formError, setFormError] = useState<string | null>(null)

  // Initialize or update allocations when destinations change (defaults to 1 day per city)
  useEffect(() => {
    setAllocations((prev) => {
      const newAlloc = { ...prev }
      destinations.forEach((d) => {
        if (!(d in newAlloc) || newAlloc[d] <= 0) {
          newAlloc[d] = 1
        }
      })
      // Remove deleted destinations
      Object.keys(newAlloc).forEach((k) => {
        if (!destinations.includes(k)) delete newAlloc[k]
      })
      return newAlloc
    })
  }, [destinations])

  const totalDuration = destinations.length > 0
    ? Object.values(allocations).reduce((a, b) => a + b, 0)
    : 0

  // Step 3: Vibes
  const [budget, setBudget] = useState<BudgetLevel>('medium')
  const [interests, setInterests] = useState<string[]>([])
  const [notes, setNotes] = useState('')

  // ── Step 1 helpers ──────────────────────────────────────────────────────────

  const addDestination = (e?: React.KeyboardEvent | React.MouseEvent) => {
    if (e && 'key' in e && e.key !== 'Enter') return
    if (e && 'preventDefault' in e) e.preventDefault()

    const val = destInput.trim()
    if (val && !destinations.includes(val)) {
      setDestinations([...destinations, val])
      setDestInput('')
      setFormError(null)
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
    setAllocations((prev) => {
      const current = prev[dest] ?? 1
      const nextVal = Math.max(1, Math.min(30, current + delta))
      return { ...prev, [dest]: nextVal }
    })
  }

  const toggleInterest = (val: string) => {
    setInterests((prev) =>
      prev.includes(val) ? prev.filter((i) => i !== val) : [...prev, val]
    )
  }

  const validateAndGetFinalDests = (): string[] | null => {
    const finalDests = [...destinations]
    const typed = destInput.trim()
    if (typed && !finalDests.includes(typed)) {
      finalDests.push(typed)
    }

    if (finalDests.length === 0) {
      setFormError('Please add at least one destination.')
      return null
    }
    if (interests.length === 0) {
      setFormError('Please select at least one travel interest.')
      return null
    }
    if (totalDuration < 1 || totalDuration > 30) {
      setFormError('Trip duration must be between 1 and 30 days.')
      return null
    }
    setFormError(null)
    return finalDests
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()

    const finalDests = validateAndGetFinalDests()
    if (!finalDests) return

    // Sync typed destination to state if needed
    if (destInput.trim() && !destinations.includes(destInput.trim())) {
      setDestinations(finalDests)
      setDestInput('')
    }

    const finalAllocations: Record<string, number> = {}
    finalDests.forEach((d) => {
      finalAllocations[d] = allocations[d] || 1
    })
    const finalDuration = Object.values(finalAllocations).reduce((a, b) => a + b, 0)

    onGenerate({
      destination: finalDests[0],
      destinations: finalDests,
      duration_days: finalDuration,
      budget,
      interests: interests as Interest[],
      notes: notes.trim() || undefined,
      start_date: startDate || undefined,
      trip_context: undefined,
      allocation_mode: 'USER',
      allocations: finalAllocations,
      use_travel_history: false,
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

      <form
        onSubmit={handleSubmit}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && e.target instanceof HTMLInputElement && e.target.type !== 'submit') {
            e.preventDefault()
          }
        }}
        noValidate
      >
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-12)' }}>
          {/* ── Section 1: Where to? ────────────────────────────────────────── */}
          <div className="animate-fade-up">
            <h3
              style={{
                marginBottom: 'var(--space-4)',
                fontSize: 'var(--text-2xl)',
                fontWeight: 800,
                letterSpacing: '-0.5px',
              }}
            >
              Where to?
            </h3>

            <div className="form-group" style={{ marginBottom: 'var(--space-4)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                <label className="form-label" style={{ margin: 0, fontWeight: 700 }}>Destinations</label>
                <span style={{ fontSize: '0.75rem', color: 'var(--color-text-secondary)' }}>
                  Press Enter to add / Use ↑↓ to reorder
                </span>
              </div>

              {/* Destination Items List */}
              {destinations.length > 0 && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginBottom: '12px' }}>
                  {destinations.map((dest, i) => (
                    <div
                      key={`${dest}-${i}`}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        background: 'var(--color-surface)',
                        border: '1.5px solid var(--color-border)',
                        padding: '10px 14px',
                        borderRadius: '16px',
                        boxShadow: 'var(--shadow-sm)',
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                        <span style={{ color: 'var(--color-primary)', fontWeight: 800, fontSize: '1.1rem' }}>
                          {badge(i)}
                        </span>
                        <span style={{ fontWeight: 700, fontSize: '0.95rem', color: 'var(--color-text)' }}>
                          {dest}
                        </span>
                      </div>

                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                        {/* Reorder Buttons in compact box */}
                        <div
                          style={{
                            display: 'flex',
                            flexDirection: 'column',
                            background: 'var(--color-surface-2)',
                            borderRadius: '8px',
                            border: '1px solid var(--color-border)',
                            overflow: 'hidden',
                          }}
                        >
                          <button
                            type="button"
                            onClick={() => moveUp(i)}
                            disabled={i === 0 || isDisabled}
                            style={{
                              border: 'none',
                              background: 'transparent',
                              padding: '2px 8px',
                              cursor: i === 0 ? 'not-allowed' : 'pointer',
                              fontSize: '0.65rem',
                              opacity: i === 0 ? 0.3 : 0.8,
                              fontWeight: 800,
                            }}
                          >
                            ▲
                          </button>
                          <button
                            type="button"
                            onClick={() => moveDown(i)}
                            disabled={i === destinations.length - 1 || isDisabled}
                            style={{
                              border: 'none',
                              background: 'transparent',
                              padding: '2px 8px',
                              cursor: i === destinations.length - 1 ? 'not-allowed' : 'pointer',
                              fontSize: '0.65rem',
                              opacity: i === destinations.length - 1 ? 0.3 : 0.8,
                              fontWeight: 800,
                            }}
                          >
                            ▼
                          </button>
                        </div>

                        {/* Remove Button */}
                        <button
                          type="button"
                          onClick={() => removeDestination(i)}
                          disabled={isDisabled}
                          style={{
                            border: 'none',
                            background: 'transparent',
                            cursor: 'pointer',
                            color: 'var(--color-text-secondary)',
                            fontSize: '1rem',
                            padding: '4px 8px',
                          }}
                        >
                          ✕
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {/* Destination Input */}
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
          </div>

          {/* ── Section 2: Your Journey ──────────────────────────────────────── */}
          <div className="animate-fade-up">
            <h3
              style={{
                marginBottom: 'var(--space-4)',
                fontSize: 'var(--text-2xl)',
                fontWeight: 800,
                letterSpacing: '-0.5px',
              }}
            >
              Your Journey
            </h3>

            <div
              style={{
                background: 'var(--color-surface-2)',
                borderRadius: '20px',
                padding: '24px',
                boxShadow: 'inset 0 2px 4px rgba(0,0,0,0.03)',
                marginBottom: 'var(--space-8)',
              }}
            >
              {/* Centered Trip Start Date Row */}
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  gap: '12px',
                  marginBottom: '24px',
                  background: 'var(--color-surface-1)',
                  padding: '12px 20px',
                  borderRadius: '16px',
                  boxShadow: 'var(--shadow-sm)',
                }}
              >
                <span style={{ fontSize: '1.2rem', opacity: 0.8 }}>📅</span>
                <span style={{ fontWeight: 700, fontSize: '0.9rem', color: 'var(--color-text)' }}>Trip Start Date:</span>
                <input
                  type="date"
                  className="form-input"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  style={{
                    maxWidth: '180px',
                    background: 'var(--color-surface-2, #F8FAFC)',
                    border: '1px solid var(--color-surface-3, #E2E8F0)',
                    borderRadius: '10px',
                    padding: '6px 12px',
                    fontSize: '0.9rem',
                    color: startDate ? 'inherit' : '#9ca3af',
                  }}
                />
              </div>

              {/* Destinations Timeline */}
              {destinations.length > 0 ? (
                <div
                  style={{
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '12px',
                    paddingLeft: '8px',
                    borderLeft: '2px dashed var(--color-border)',
                    marginLeft: '12px',
                    marginBottom: '24px',
                  }}
                >
                  {destinations.map((dest, i) => (
                    <div
                      key={dest}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        background: 'var(--color-surface-1)',
                        padding: '12px 16px',
                        borderRadius: '16px',
                        marginLeft: '20px',
                        position: 'relative',
                        boxShadow: 'var(--shadow-sm)',
                      }}
                    >
                      <div
                        style={{
                          position: 'absolute',
                          left: '-29px',
                          width: '20px',
                          height: '2px',
                          background: 'var(--color-border)',
                        }}
                      />

                      <span style={{ fontWeight: 700, fontSize: '1.05rem', color: 'var(--color-text)' }}>
                        {badge(i)} {dest}
                      </span>

                      <div
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: '6px',
                          background: 'var(--color-surface-2)',
                          padding: '4px 8px',
                          borderRadius: '12px',
                        }}
                      >
                        <button
                          type="button"
                          onClick={() => updateAllocation(dest, -1)}
                          disabled={allocations[dest] <= 1}
                          style={{
                            width: '28px',
                            height: '28px',
                            borderRadius: '8px',
                            border: 'none',
                            background: 'var(--color-surface-1)',
                            fontWeight: 800,
                            cursor: allocations[dest] <= 1 ? 'not-allowed' : 'pointer',
                            opacity: allocations[dest] <= 1 ? 0.4 : 1,
                            boxShadow: 'var(--shadow-sm)',
                          }}
                        >
                          -
                        </button>
                        <input
                          type="number"
                          min={1}
                          max={30}
                          value={allocations[dest] ?? 1}
                          onChange={(e) => {
                            const val = parseInt(e.target.value, 10)
                            setAllocations((prev) => ({
                              ...prev,
                              [dest]: isNaN(val) ? 1 : Math.max(1, Math.min(30, val)),
                            }))
                          }}
                          style={{
                            width: '36px',
                            textAlign: 'center',
                            fontWeight: 700,
                            border: 'none',
                            background: 'transparent',
                            fontSize: '0.95rem',
                            color: 'inherit',
                          }}
                        />
                        <span style={{ fontWeight: 600, fontSize: '0.82rem', color: 'var(--color-text-secondary, #64748B)', minWidth: '32px' }}>
                          {allocations[dest] === 1 ? 'day' : 'days'}
                        </span>
                        <button
                          type="button"
                          onClick={() => updateAllocation(dest, 1)}
                          disabled={allocations[dest] >= 30}
                          style={{
                            width: '28px',
                            height: '28px',
                            borderRadius: '8px',
                            border: 'none',
                            background: 'var(--color-surface-1)',
                            fontWeight: 800,
                            cursor: allocations[dest] >= 30 ? 'not-allowed' : 'pointer',
                            opacity: allocations[dest] >= 30 ? 0.4 : 1,
                            boxShadow: 'var(--shadow-sm)',
                          }}
                        >
                          +
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div
                  style={{
                    padding: '24px 16px',
                    textAlign: 'center',
                    color: 'var(--color-text-secondary)',
                    fontSize: '0.9rem',
                    marginBottom: '16px',
                  }}
                >
                  Add destination cities on the left to organize your journey timeline.
                </div>
              )}

              {/* Status Bar */}
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  gap: '8px',
                  padding: '14px',
                  borderRadius: '16px',
                  background: destinations.length > 0 ? 'rgba(13, 148, 136, 0.1)' : 'var(--color-surface-1)',
                  color: destinations.length > 0 ? 'var(--color-primary, #0D9488)' : 'var(--color-text-secondary)',
                  fontWeight: 800,
                  fontSize: '0.95rem',
                }}
              >
                <span>✨</span>
                <span>
                  {destinations.length > 0
                    ? `Total: ${totalDuration} ${totalDuration === 1 ? 'Day' : 'Days'} Planned`
                    : 'Add destinations on the left to set days'}
                </span>
              </div>
            </div>
          </div>
        </div>

        {/* ── Section 3: What's your vibe? ──────────────────────────────────── */}
        <div className="animate-fade-up" style={{ marginTop: 'var(--space-12)' }}>
          <h3
            style={{
              marginBottom: 'var(--space-4)',
              fontSize: 'var(--text-2xl)',
              fontWeight: 800,
              letterSpacing: '-0.5px',
            }}
          >
            What's your vibe?
          </h3>

          {/* Interest Tags */}
          <div className="form-group" style={{ marginBottom: 'var(--space-6)' }}>
            <div className="tag-group">
              {INTERESTS.map((interest) => (
                <button
                  key={interest.value}
                  type="button"
                  className={`tag ${interests.includes(interest.value) ? 'tag--selected' : ''}`}
                  onClick={() => toggleInterest(interest.value)}
                  disabled={isDisabled}
                >
                  {interest.label}
                </button>
              ))}
            </div>
          </div>

          {/* Budget Level Cards with Descriptions */}
          <div className="form-group" style={{ marginBottom: 'var(--space-8)', marginTop: 'var(--space-6)' }}>
            <label className="form-label" style={{ fontWeight: 700, marginBottom: '10px' }}>Budget Category</label>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: '12px' }}>
              {BUDGETS.map((b) => {
                const isSelected = budget === b.value
                return (
                  <button
                    key={b.value}
                    type="button"
                    className={`tag ${isSelected ? 'tag--selected' : ''}`}
                    style={{
                      display: 'flex',
                      flexDirection: 'column',
                      alignItems: 'flex-start',
                      padding: '14px 16px',
                      borderRadius: '18px',
                      background: isSelected
                        ? 'linear-gradient(135deg, #0D9488 0%, #0F766E 100%)'
                        : 'var(--color-surface)',
                      color: isSelected ? '#FFFFFF' : 'var(--color-text)',
                      borderColor: isSelected ? '#0D9488' : 'var(--color-border)',
                      boxShadow: isSelected
                        ? '0 8px 20px rgba(13, 148, 136, 0.32), inset 0 1px 0 rgba(255, 255, 255, 0.4)'
                        : '0 2px 4px rgba(0,0,0,0.03)',
                      textAlign: 'left',
                      height: 'auto',
                      cursor: 'pointer',
                      transition: 'all 0.2s cubic-bezier(0.4, 0, 0.2, 1)',
                    }}
                    onClick={() => setBudget(b.value as BudgetLevel)}
                    disabled={isDisabled}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '4px' }}>
                      <span style={{ fontSize: '1.25rem' }}>{b.emoji}</span>
                      <span style={{ fontWeight: 800, fontSize: '0.96rem' }}>
                        {b.label}
                      </span>
                    </div>
                    <span
                      style={{
                        fontSize: '0.76rem',
                        color: isSelected ? 'rgba(255, 255, 255, 0.88)' : 'var(--color-text-secondary)',
                        lineHeight: 1.35,
                        fontWeight: 500,
                      }}
                    >
                      {b.desc}
                    </span>
                  </button>
                )
              })}
            </div>
          </div>

          {/* Optional Preferences / Notes */}
          <div className="form-group" style={{ marginBottom: 'var(--space-8)' }}>
            <label className="form-label" style={{ fontWeight: 700 }}>Optional Preferences / Notes</label>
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

        {/* Submit & Cancel Buttons */}
        <div style={{ display: 'flex', gap: '16px', marginTop: 'var(--space-12)' }}>
          <button
            type="submit"
            disabled={isDisabled}
            className="btn btn-primary btn-lg"
            style={{ flex: 1, borderRadius: '16px' }}
          >
            {isGenerating ? 'Building Journey...' : 'Build Journey'}
          </button>
        </div>

        {isGenerating && (
          <button
            type="button"
            onClick={onCancel}
            className="btn btn-ghost btn-lg"
            style={{ width: '100%', marginTop: '16px' }}
          >
            Cancel
          </button>
        )}
      </form>
    </div>
  )
}
