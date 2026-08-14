import { useState } from 'react'
import type { BudgetLevel, Interest, TripRequest, TripContext, TravelLeg } from '../../types/itinerary'
import { Alert } from '../ui/Alert'

const INTERESTS: { value: Interest | string; label: string }[] = [
  { value: 'culture',    label: 'Culture 🏛️' },
  { value: 'food',       label: 'Food 🍣' },
  { value: 'adventure',  label: 'Adventure 🏕️' },
  { value: 'relaxation', label: 'Relaxation 🌴' },
  { value: 'nature',     label: 'Nature 🌲' },
  { value: 'nightlife',  label: 'Nightlife 🥂' },
  { value: 'photography',label: 'Photography 📸' },
  { value: 'history',    label: 'History 📜' },
]

const BUDGETS: { value: BudgetLevel; label: string }[] = [
  { value: 'low',    label: 'Budget' },
  { value: 'medium', label: 'Mid-range' },
  { value: 'high',   label: 'Luxury' },
  { value: 'luxury', label: 'Ultra' },
]

interface TripFormProps {
  onGenerate: (request: TripRequest) => void;
  isGenerating: boolean;
  onCancel: () => void;
  engineOffline?: boolean;
  initialDestination?: string;
}

export function TripForm({ onGenerate, isGenerating, onCancel, engineOffline = false, initialDestination = '' }: TripFormProps) {
  // Wizard State
  const [step, setStep] = useState(1)

  // Step 1: Destinations
  const [destInput, setDestInput] = useState(initialDestination)
  const [destinations, setDestinations] = useState<string[]>(initialDestination ? [initialDestination] : [])
  const [duration, setDuration] = useState(7)

  // Step 2: Flights & Route
  const [originCity, setOriginCity] = useState('')
  const [originCountry, setOriginCountry] = useState('')
  const [returnCity, setReturnCity] = useState('')
  const [returnCountry, setReturnCountry] = useState('')
  const [departureDate, setDepartureDate] = useState('')
  const [returnDate, setReturnDate] = useState('')
  const [departureAirport, setDepartureAirport] = useState('')
  const [returnAirport, setReturnAirport] = useState('')
  const [legs, setLegs] = useState<TravelLeg[]>([])

  // Step 3: Vibes
  const [budget, setBudget] = useState<BudgetLevel>('medium')
  const [interests, setInterests] = useState<string[]>(['nature', 'culture'])
  const [customInterest, setCustomInterest] = useState('')

  // Helpers Step 1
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

  const removeDestination = (dest: string) => {
    setDestinations(destinations.filter(d => d !== dest))
  }

  // Generate Default Legs when moving to step 3
  const generateDefaultLegs = (dests: string[]) => {
    if (dests.length < 2) {
      setLegs([])
      return
    }
    const newLegs: TravelLeg[] = []
    for (let i = 0; i < dests.length - 1; i++) {
      newLegs.push({
        from_destination: dests[i],
        from_country: 'Auto', // In a real app, resolved via registry before showing
        to_destination: dests[i+1],
        to_country: 'Auto',
        transport_mode: 'auto'
      })
    }
    setLegs(newLegs)
  }

  const nextStep = () => {
    let currentDestinations = [...destinations];
    
    // Auto-commit if there's text in the input
    if (step === 1 && destInput.trim()) {
      const val = destInput.trim();
      if (!currentDestinations.includes(val)) {
        currentDestinations.push(val);
        setDestinations(currentDestinations);
      }
      setDestInput('');
    }

    if (step === 1 && currentDestinations.length > 0) {
      setStep(2)
    } else if (step === 2) {
      // Validate dates
      if (departureDate && returnDate && new Date(returnDate) < new Date(departureDate)) {
        alert("Return date cannot be earlier than departure date.");
        return;
      }
      generateDefaultLegs(currentDestinations)
      setStep(3)
    }
  }
  
  const prevStep = () => {
    if (step > 1) setStep(step - 1)
  }

  // Helpers Step 3
  const toggleInterest = (val: string) => {
    setInterests((prev) =>
      prev.includes(val) ? prev.filter((i) => i !== val) : [...prev, val]
    )
  }

  const handleAddCustomInterest = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') {
      e.preventDefault()
      const trimmed = customInterest.trim()
      if (trimmed && !interests.includes(trimmed)) {
        setInterests([...interests, trimmed])
        setCustomInterest('')
      }
    }
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (destinations.length === 0 || interests.length === 0) return

    const knownKeys = INTERESTS.map(i => i.value)
    const strictInterests = interests.filter(i => knownKeys.includes(i)) as Interest[]
    const customOnes = interests.filter(i => !knownKeys.includes(i))
    
    let notes = ''
    if (customOnes.length > 0) {
      notes += `Focus on: ${customOnes.join(', ')}.\n`
    }

    const tripContext: TripContext | undefined = originCity.trim() ? {
      origin_city: originCity.trim(),
      origin_country: originCountry.trim() || 'Unknown',
      return_city: returnCity.trim() || undefined,
      return_country: returnCountry.trim() || undefined,
      departure_date: departureDate || undefined,
      return_date: returnDate || undefined,
      departure_airport: departureAirport || undefined,
      return_airport: returnAirport || undefined,
      travel_legs: legs
    } : undefined

    onGenerate({
      destination: destinations[0],
      destinations: destinations,
      duration_days: duration,
      budget,
      interests: strictInterests.length > 0 ? strictInterests : ['culture'],
      notes: notes.trim() || undefined,
      trip_context: tripContext,
      use_travel_history: false 
    })
  }

  const isDisabled = isGenerating || engineOffline
  
  return (
    <div className="card animate-fade-up" style={{ padding: 'var(--space-8)' }}>
      {/* Wizard Header */}
      <div style={{ display: 'flex', gap: '8px', marginBottom: 'var(--space-6)' }}>
        {[1, 2, 3].map(s => (
          <div key={s} style={{ 
            flex: 1, 
            height: '6px', 
            borderRadius: '4px', 
            background: step >= s ? 'var(--color-primary)' : 'var(--color-surface-3)' 
          }} />
        ))}
      </div>

      <form onSubmit={step === 3 ? handleSubmit : (e) => { e.preventDefault(); nextStep(); }} noValidate>
        
        {step === 1 && (
          <div className="animate-fade-up">
            <h3 style={{ marginBottom: 'var(--space-4)', fontSize: 'var(--text-2xl)' }}>Where to?</h3>
            <div className="form-group">
              <label className="form-label">Destinations (Press Enter to add)</label>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', marginBottom: '8px' }}>
                {destinations.map(d => (
                  <span key={d} className="tag tag--selected" style={{ padding: '4px 12px' }}>
                    {d} <button type="button" onClick={() => removeDestination(d)} style={{ background: 'none', border: 'none', cursor: 'pointer', marginLeft: '4px' }}>✕</button>
                  </span>
                ))}
              </div>
              <input
                type="text"
                className="form-input"
                placeholder="e.g. Kyoto, Japan"
                value={destInput}
                onChange={(e) => setDestInput(e.target.value)}
                onKeyDown={addDestination}
                disabled={isDisabled}
              />
            </div>
            <div className="form-group">
              <label className="form-label">Total Days</label>
              <input
                type="number"
                min={1}
                max={30}
                className="form-input"
                value={duration}
                onChange={(e) => setDuration(parseInt(e.target.value) || 1)}
                disabled={isDisabled}
              />
            </div>
          </div>
        )}

        {step === 2 && (
          <div className="animate-fade-up">
            <h3 style={{ marginBottom: 'var(--space-4)', fontSize: 'var(--text-2xl)' }}>Flights & Dates</h3>
            
            <h4 style={{ marginBottom: 'var(--space-2)', fontSize: 'var(--text-lg)', color: 'var(--color-primary)' }}>✈️ Departure</h4>
            <div className="grid-12" style={{ marginBottom: 'var(--space-6)' }}>
              <div className="form-group" style={{ gridColumn: 'span 4' }}>
                <label className="form-label">Origin City</label>
                <input type="text" className="form-input" value={originCity} onChange={(e) => setOriginCity(e.target.value)} placeholder="e.g. Istanbul" />
              </div>
              <div className="form-group" style={{ gridColumn: 'span 4' }}>
                <label className="form-label">Origin Country</label>
                <input type="text" className="form-input" value={originCountry} onChange={(e) => setOriginCountry(e.target.value)} placeholder="e.g. Turkey" />
              </div>
              <div className="form-group" style={{ gridColumn: 'span 4' }}>
                <label className="form-label">Airport (Optional)</label>
                <input type="text" className="form-input" value={departureAirport} onChange={(e) => setDepartureAirport(e.target.value)} placeholder="e.g. IST" />
              </div>
              <div className="form-group" style={{ gridColumn: 'span 12' }}>
                <label className="form-label">Departure Date</label>
                <input type="date" className="form-input" value={departureDate} onChange={(e) => setDepartureDate(e.target.value)} />
              </div>
            </div>

            <h4 style={{ marginBottom: 'var(--space-2)', fontSize: 'var(--text-lg)', color: 'var(--color-primary)' }}>🏁 Return</h4>
            <div className="grid-12">
              <div className="form-group" style={{ gridColumn: 'span 4' }}>
                <label className="form-label">Return City</label>
                <input type="text" className="form-input" value={returnCity} onChange={(e) => setReturnCity(e.target.value)} placeholder="e.g. Istanbul" />
              </div>
              <div className="form-group" style={{ gridColumn: 'span 4' }}>
                <label className="form-label">Return Country</label>
                <input type="text" className="form-input" value={returnCountry} onChange={(e) => setReturnCountry(e.target.value)} placeholder="e.g. Turkey" />
              </div>
              <div className="form-group" style={{ gridColumn: 'span 4' }}>
                <label className="form-label">Airport (Optional)</label>
                <input type="text" className="form-input" value={returnAirport} onChange={(e) => setReturnAirport(e.target.value)} placeholder="e.g. HND" />
              </div>
              <div className="form-group" style={{ gridColumn: 'span 12' }}>
                <label className="form-label">Return Date</label>
                <input type="date" className="form-input" value={returnDate} onChange={(e) => setReturnDate(e.target.value)} />
              </div>
            </div>
            
            {destinations.length > 1 && (
              <Alert type="info" title="Route Note" message={`You have selected ${destinations.length} destinations. Cartena will automatically determine the best transport modes (Flight, Train, etc.) between them in the next step.`} />
            )}
          </div>
        )}

        {step === 3 && (
          <div className="animate-fade-up">
            <h3 style={{ marginBottom: 'var(--space-4)', fontSize: 'var(--text-2xl)' }}>Vibe & Inter-City Travel</h3>
            
            {legs.length > 0 && (
              <div className="form-group" style={{ background: 'var(--color-surface-2)', padding: '16px', borderRadius: '12px' }}>
                <label className="form-label">Inter-City Travel Route</label>
                {legs.map((leg, idx) => (
                  <div key={idx} style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '8px' }}>
                    <span style={{ fontWeight: 600 }}>{leg.from_destination}</span>
                    <span style={{ color: 'var(--color-text-secondary)' }}>→</span>
                    <span style={{ fontWeight: 600 }}>{leg.to_destination}</span>
                    <select 
                      className="form-input" 
                      style={{ padding: '4px 8px', width: 'auto', flex: 1 }}
                      value={leg.transport_mode}
                      onChange={(e) => {
                        const newLegs = [...legs];
                        newLegs[idx].transport_mode = e.target.value;
                        setLegs(newLegs);
                      }}
                    >
                      <option value="auto">Let Cartena Decide</option>
                      <option value="flight">Flight</option>
                      <option value="train">Train</option>
                      <option value="bus">Bus</option>
                      <option value="car">Car</option>
                    </select>
                  </div>
                ))}
              </div>
            )}

            <div className="form-group">
              <label className="form-label">What's your vibe?</label>
              <div className="tag-group">
                {INTERESTS.map((interest) => (
                  <button key={interest.value} type="button" className={`tag ${interests.includes(interest.value) ? 'tag--selected' : ''}`} onClick={() => toggleInterest(interest.value)} disabled={isDisabled}>
                    {interest.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="form-group" style={{ marginBottom: 'var(--space-8)' }}>
              <label className="form-label">Budget Level</label>
              <div className="tag-group">
                {BUDGETS.map((b) => (
                  <button key={b.value} type="button" className={`tag ${budget === b.value ? 'tag--selected' : ''}`} style={{ background: budget === b.value ? 'var(--color-warning)' : undefined, color: budget === b.value ? '#000' : undefined, borderColor: budget === b.value ? 'var(--color-warning)' : undefined }} onClick={() => setBudget(b.value as BudgetLevel)} disabled={isDisabled}>
                    {b.label}
                  </button>
                ))}
              </div>
            </div>
          </div>
        )}

        {engineOffline && (
          <div style={{ marginBottom: 'var(--space-6)' }}>
            <Alert type="warning" title="AI Engine Offline" message="Start the AI engine to generate itineraries." />
          </div>
        )}

        <div style={{ display: 'flex', gap: '16px', marginTop: 'var(--space-6)' }}>
          {step > 1 && (
            <button type="button" onClick={prevStep} className="btn btn-secondary btn-lg" style={{ flex: 1 }} disabled={isDisabled}>
              Back
            </button>
          )}
          
          {step < 3 ? (
            <button type="button" onClick={nextStep} className="btn btn-primary btn-lg" style={{ flex: 2 }} disabled={isDisabled || (step === 1 && destinations.length === 0 && !destInput.trim())}>
              Continue
            </button>
          ) : (
            <button type="submit" disabled={isDisabled || destinations.length === 0 || interests.length === 0} className="btn btn-primary btn-lg" style={{ flex: 2 }}>
              {isGenerating ? 'Building...' : 'Build Journey'}
            </button>
          )}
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
