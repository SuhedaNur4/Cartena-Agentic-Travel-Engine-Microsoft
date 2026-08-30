import { useState } from 'react'
import type { Day } from '../../types/itinerary'

interface DayEditorProps {
  day: Day
  onSave: (day: Day) => Promise<void>
  onCancel: () => void
  isSaving: boolean
  error: string | null
}

const TIME_SLOTS = [
  { key: 'morning', label: 'Morning' },
  { key: 'afternoon', label: 'Afternoon' },
  { key: 'evening', label: 'Evening' },
] as const

export function DayEditor({ day: initialDay, onSave, onCancel, isSaving, error }: DayEditorProps) {
  const [day, setDay] = useState(initialDay)
  const [validationError, setValidationError] = useState<string | null>(null)

  const handleSaveClick = () => {
    if (!day.title.trim()) {
      setValidationError('Day title cannot be empty.')
      return
    }
    const hasAnyActivity = TIME_SLOTS.some((slot) => day[slot.key]?.description?.trim())
    if (!hasAnyActivity) {
      setValidationError('Please enter at least one activity description (Morning, Afternoon, or Evening).')
      return
    }

    setValidationError(null)
    onSave(day)
  }

  return (
    <div
      style={{
        padding: '24px',
        background: 'var(--color-surface-2, #F8FAFC)',
        borderRadius: '20px',
        border: '1px solid var(--color-surface-3, #E2E8F0)',
        marginBottom: '20px',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '16px' }}>
        <h4 style={{ margin: 0, fontWeight: 800, fontSize: '1.1rem', color: 'var(--color-text, #0F172A)' }}>
          Edit Day {day.day_number} Itinerary
        </h4>
        <span style={{ fontSize: '0.8rem', color: 'var(--color-text-secondary, #64748B)' }}>
          Customize activities, times & meals
        </span>
      </div>

      {(error || validationError) && (
        <div
          role="alert"
          style={{
            color: '#DC2626',
            marginBottom: '16px',
            fontSize: '0.85rem',
            background: 'rgba(239, 68, 68, 0.1)',
            padding: '10px 14px',
            borderRadius: '10px',
            fontWeight: 600,
          }}
        >
          {error || validationError}
        </div>
      )}

      {/* Day Title */}
      <div style={{ marginBottom: '20px' }}>
        <label className="form-label" style={{ fontSize: '0.8rem', fontWeight: 700, marginBottom: '4px' }}>
          Day Title
        </label>
        <input
          type="text"
          className="form-input"
          value={day.title}
          onChange={(e) => setDay({ ...day, title: e.target.value })}
          placeholder="e.g. Historic Center & Scenic Views"
          style={{ background: '#FFFFFF' }}
        />
      </div>

      {/* Morning, Afternoon, Evening Editors */}
      {TIME_SLOTS.map(({ key, label }) => (
        <div
          key={key}
          style={{
            marginBottom: '16px',
            padding: '16px',
            background: '#FFFFFF',
            borderRadius: '14px',
            border: '1px solid var(--color-surface-3, #E2E8F0)',
          }}
        >
          <div style={{ fontSize: '0.85rem', color: 'var(--color-primary, #0D9488)', fontWeight: 800, textTransform: 'uppercase', marginBottom: '8px' }}>
            {label} Activity
          </div>

          <label style={{ display: 'block', fontSize: '0.75rem', color: '#64748B', fontWeight: 600, marginBottom: '3px' }}>
            Description (with time)
          </label>
          <textarea
            className="form-input"
            value={day[key].description}
            onChange={(e) => setDay({ ...day, [key]: { ...day[key], description: e.target.value } })}
            style={{ minHeight: '64px', resize: 'vertical', marginBottom: '10px' }}
          />

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: '10px' }}>
            <div>
              <label style={{ display: 'block', fontSize: '0.75rem', color: '#64748B', fontWeight: 600, marginBottom: '3px' }}>
                Location
              </label>
              <input
                type="text"
                className="form-input"
                value={day[key].location || ''}
                onChange={(e) => setDay({ ...day, [key]: { ...day[key], location: e.target.value } })}
              />
            </div>
            <div>
              <label style={{ display: 'block', fontSize: '0.75rem', color: '#64748B', fontWeight: 600, marginBottom: '3px' }}>
                Cost Estimate
              </label>
              <input
                type="text"
                className="form-input"
                value={day[key].cost_estimate || ''}
                onChange={(e) => setDay({ ...day, [key]: { ...day[key], cost_estimate: e.target.value } })}
              />
            </div>
            <div>
              <label style={{ display: 'block', fontSize: '0.75rem', color: '#64748B', fontWeight: 600, marginBottom: '3px' }}>
                Duration
              </label>
              <input
                type="text"
                className="form-input"
                value={day[key].duration_estimate || ''}
                onChange={(e) => setDay({ ...day, [key]: { ...day[key], duration_estimate: e.target.value } })}
              />
            </div>
          </div>
        </div>
      ))}

      {/* Meals Editor */}
      <div
        style={{
          marginBottom: '20px',
          padding: '16px',
          background: '#FFFFFF',
          borderRadius: '14px',
          border: '1px solid var(--color-surface-3, #E2E8F0)',
        }}
      >
        <div style={{ fontSize: '0.85rem', color: '#D97706', fontWeight: 800, textTransform: 'uppercase', marginBottom: '10px' }}>
          Meals & Dining Recommendations
        </div>
        {(['breakfast', 'lunch', 'dinner'] as const).map((meal) => (
          <div key={meal} style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '8px' }}>
            <label style={{ width: '80px', fontSize: '0.8rem', fontWeight: 700, color: '#475569', textTransform: 'capitalize' }}>
              {meal}
            </label>
            <input
              type="text"
              className="form-input"
              value={day.meals[meal] || ''}
              onChange={(e) => setDay({ ...day, meals: { ...day.meals, [meal]: e.target.value } })}
              style={{ flex: 1 }}
            />
          </div>
        ))}
      </div>

      {/* Action Buttons */}
      <div style={{ display: 'flex', gap: '10px', justifyContent: 'flex-end', marginTop: '16px' }}>
        <button
          type="button"
          onClick={onCancel}
          disabled={isSaving}
          className="btn btn-secondary btn-sm"
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={handleSaveClick}
          disabled={isSaving}
          className="btn btn-primary btn-sm"
        >
          {isSaving ? 'Saving Changes...' : 'Save Changes'}
        </button>
      </div>
    </div>
  )
}
