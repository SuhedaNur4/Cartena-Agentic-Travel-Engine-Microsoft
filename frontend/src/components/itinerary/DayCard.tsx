import { useState, useEffect } from 'react'
import type { Day } from '../../types/itinerary'
import { DayEditor } from './DayEditor'
import { useUpdateDay } from '../../hooks/useUpdateDay'
import { useRegenerateDay } from '../../hooks/useRegenerateDay'
import { MapWidget } from './MapWidget'
import { ClayWeather } from './ClayWeather'

const TIME_SLOTS: {
  key: 'morning' | 'afternoon' | 'evening'
  label: string
  theme: string
  icon: string
  accent: string
}[] = [
  { key: 'morning', label: 'Morning', theme: '#FFFBEB', icon: '🌅', accent: '#F59E0B' },
  { key: 'afternoon', label: 'Afternoon', theme: '#EFF6FF', icon: '☀️', accent: '#3B82F6' },
  { key: 'evening', label: 'Evening', theme: '#F5F3FF', icon: '🌙', accent: '#8B5CF6' },
]

const CLAY_SCENES: { keywords: string[]; src: string; label: string }[] = [
  { keywords: ['turkey', 'türkiye', 'istanbul', 'antalya', 'cappadocia', 'kapadokya', 'izmir', 'alaçatı', 'bodrum', 'kaş', 'fethiye', 'kemer', 'göreme'], src: '/clay-turkey.jpg', label: 'Turkish & Mediterranean scene' },
  { keywords: ['africa', 'afrika', 'egypt', 'cairo', 'morocco', 'marrakech', 'safari', 'kenya', 'tanzania', 'south africa', 'cape town', 'zanzibar', 'nairobi', 'desert', 'sahara', 'dubai', 'uae', 'qatar', 'doha', 'saudi', 'riyadh'], src: '/clay-africa.jpg', label: 'African safari & desert scene' },
  { keywords: ['america', 'usa', 'united states', 'new york', 'nyc', 'san francisco', 'los angeles', 'california', 'las vegas', 'miami', 'chicago', 'canada', 'brazil', 'mexico', 'latin america', 'sydney', 'australia', 'melbourne'], src: '/clay-america.jpg', label: 'American & global landmark scene' },
  { keywords: ['japan', 'kyoto', 'tokyo', 'osaka', 'nara', 'hiroshima', 'hokkaido', 'fuji'], src: '/clay-japan.jpg', label: 'Japan scene' },
  { keywords: ['thailand', 'bangkok', 'chiang mai', 'bali', 'lombok', 'phuket', 'asia', 'vietnam', 'singapore', 'korea', 'seoul'], src: '/clay-asia.jpg', label: 'Asia scene' },
  { keywords: ['beach', 'island', 'maldives', 'hawaii', 'caribbean', 'cancun', 'bora bora'], src: '/clay-beach.jpg', label: 'Beach scene' },
  { keywords: [
      'paris', 'france', 'london', 'uk', 'england', 'europe', 'rome', 'italy', 'spain', 'barcelona', 'madrid', 'seville', 'valencia',
      'berlin', 'germany', 'munich', 'münchen', 'frankfurt', 'hamburg', 'cologne',
      'amsterdam', 'netherlands', 'holland', 'vienna', 'austria', 'prague', 'czech', 'budapest', 'hungary',
      'dublin', 'ireland', 'edinburgh', 'glasgow', 'scotland', 'lisbon', 'porto', 'portugal',
      'zurich', 'geneva', 'switzerland', 'brussels', 'belgium', 'copenhagen', 'denmark', 'stockholm', 'sweden',
      'oslo', 'norway', 'helsinki', 'finland', 'warsaw', 'krakow', 'poland', 'athens', 'greece', 'santorini',
      'belgrade', 'dubrovnik', 'croatia'
    ], src: '/clay-europe.jpg', label: 'European city scene' },
  { keywords: ['mountain', 'hiking', 'alps', 'dolomites', 'everest', 'trekking', 'ski', 'snowboard'], src: '/clay-mountain.jpg', label: 'Mountain scene' },
  { keywords: ['camp', 'camping', 'forest', 'nature', 'national park', 'yellowstone', 'stars'], src: '/clay-camping.jpg', label: 'Nature scene' },
]
const DEFAULT_CLAY = '/clay-europe.jpg'

function getClayScene(city?: string, destination?: string): { src: string; label: string } {
  const text = [city, destination].filter(Boolean).join(' ').toLowerCase()
  for (const scene of CLAY_SCENES) {
    if (scene.keywords.some((kw) => text.includes(kw))) {
      return { src: scene.src, label: scene.label }
    }
  }
  return { src: DEFAULT_CLAY, label: 'European & world travel scene' }
}

interface DayCardProps {
  day: Day
  index: number
  destination?: string
  itineraryId: string
  itineraryStartDate?: string
}

function mapsUrl(location: string, destination?: string, lat?: number, lon?: number): string {
  if (typeof lat === 'number' && typeof lon === 'number' && !isNaN(lat) && !isNaN(lon)) {
    return `https://www.google.com/maps/search/?api=1&query=${lat},${lon}`
  }
  const query = destination ? `${location}, ${destination}` : location
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(query)}`
}

function parseDescription(description: string) {
  const regex = /(?=(?:^|\n)\s*\d{2}:\d{2}(?:\s*[-—]\s*\d{2}:\d{2})?)/
  return description.split(regex).filter((p) => p.trim())
}

function extractPriceAndClean(text: string): { cleanText: string; price: string | null; duration: string | null } {
  let cleanText = text
  let price: string | null = null
  let duration: string | null = null

  // 1. Combined duration & price patterns like: (~3h, ~$30), (~2.5h, ~20€), (~3h, ~15€), (~2h, ~10€)
  const combinedMatch = cleanText.match(/\((?:~?\s*(\d+(?:\.\d+)?\s*(?:h|hours?|min|minutes?))\s*,\s*(~?\s*[\$€₺]?\s*[\d\s\-–—]+(?:\s*(?:USD|EUR|TL|\$|€|₺))?(?:\s*(?:\/|per)\s*person)?))\)/i)
  if (combinedMatch) {
    duration = combinedMatch[1].trim()
    price = combinedMatch[2].trim()
    cleanText = cleanText.replace(combinedMatch[0], '').trim()
  }

  // 2. Category + price like: (nightlife; ~$15/person) or (dining; ~$20)
  const catPriceMatch = cleanText.match(/\((?:[a-zA-Z\s]+;\s*)(~?\s*[\$€₺]?\s*[\d\s\-–—]+(?:\s*(?:USD|EUR|TL|\$|€|₺))?(?:\s*(?:\/|per)\s*person)?)\)/i)
  if (catPriceMatch) {
    price = catPriceMatch[1].trim()
    cleanText = cleanText.replace(catPriceMatch[0], '').trim()
  }

  // 3. Standalone price patterns like: (~$15), (~20€), (approx 15 USD per person), (~$15/person), (approx 20 USD)
  if (!price) {
    const pricePatterns = [
      /\((?:approx\.?\s*)?(~?\s*[\$€₺]?\s*[\d\s\-–—]+(?:\s*(?:USD|EUR|TL|\$|€|₺))?(?:\s*(?:\/|per)\s*person)?)\)/i,
      /\((?:~?\s*[\$€₺]|\$?\s*~)\s*([\d\s\-–—]+(?:USD|EUR|TL|\$|€|₺)?(?:\s*(?:\/|per)\s*person)?)\)/i,
      /\b(?:approx\.?\s*)(\d+\s*(?:USD|EUR|TL|\$|€|₺)(?:\s*(?:\/|per)\s*person)?)/i,
    ]
    for (const pattern of pricePatterns) {
      const m = cleanText.match(pattern)
      if (m && m[1] && /\d/.test(m[1])) {
        price = m[1].trim()
        cleanText = cleanText.replace(m[0], '').trim()
        break
      }
    }
  }

  // 4. Standalone duration patterns like: (~3h), (~2.5 hours), (~1-2h), (~45 min)
  if (!duration) {
    const durMatch = cleanText.match(/\((~?\s*\d+(?:\.\d+)?\s*(?:h|hours?|min|minutes?))\)/i)
    if (durMatch) {
      duration = durMatch[1].trim()
      cleanText = cleanText.replace(durMatch[0], '').trim()
    }
  }

  // 5. Clean parenthetical category tags: (nature), (culture), (nightlife), (food), (beach), (historical), etc.
  cleanText = cleanText.replace(/\((?:nature|culture|nightlife|food|beach|history|historical|shopping|adventure|relaxation|sightseeing|leisure|art|dining)\)/gi, '').trim()

  // Format price nicely
  if (price) {
    price = price.replace(/^approx\.?\s*/i, '~')
    if (!price.startsWith('~') && !price.startsWith('$') && !price.startsWith('€') && !price.startsWith('₺')) {
      price = `~${price}`
    }
  }

  // Format duration nicely
  if (duration && !duration.startsWith('~')) {
    duration = `~${duration}`
  }

  // Clean trailing/dangling punctuation
  cleanText = cleanText
    .replace(/\s{2,}/g, ' ')
    .replace(/\s*,\s*—/g, ' —')
    .replace(/\s*—\s*—/g, ' —')
    .replace(/\s*,\s*for\s+lunch/i, ' for lunch')
    .replace(/\(\s*\)/g, '')
    .trim()

  return { cleanText, price, duration }
}

function extractLocations(description: string) {
  const regex = /\b\d{2}:\d{2}(?:\s*[-—]\s*\d{2}:\d{2})?(?:\s*[-—]\s*)?([^\(\n]+)/g
  let match
  const locs: string[] = []
  while ((match = regex.exec(description)) !== null) {
    let loc = match[1].trim()
    loc = loc.split(' — ')[0].split(' - ')[0].trim()
    if (loc && loc.length > 2) locs.push(loc)
  }
  return locs
}

export function DayCard({
  day: initialDay,
  destination,
  itineraryId,
  itineraryStartDate,
}: DayCardProps) {
  const [day, setDay] = useState(initialDay)
  const [isEditing, setIsEditing] = useState(false)

  const { update, isUpdating, error: updateError } = useUpdateDay()
  const {
    regenerate,
    abort,
    isRegenerating,
    currentStage,
    error: regenError,
    regeneratedDay,
  } = useRegenerateDay()

  useEffect(() => {
    return () => abort()
  }, [abort])

  useEffect(() => {
    if (regeneratedDay) {
      setDay(regeneratedDay)
    }
  }, [regeneratedDay])

  const handleSave = async (updatedDay: Day) => {
    try {
      await update(itineraryId, day.day_number, updatedDay)
      setDay(updatedDay)
      setIsEditing(false)
    } catch {
      // Error handled in hook
    }
  }

  const handleRegenerate = () => {
    regenerate(itineraryId, day.day_number)
  }

  const clayScene = getClayScene(day.city, destination)
  const cityLabel = day.city || destination?.split(',')[0].trim() || ''

  return (
    <div
      className="day-container"
      style={{
        position: 'relative',
        display: 'grid',
        gridTemplateColumns: 'minmax(0, 3fr) minmax(320px, 2fr)',
        gap: '28px',
        width: '100%',
        paddingLeft: '64px',
        alignItems: 'start',
        marginBottom: '48px',
      }}
    >
      {/* ── ROADMAP SEQUENCE DOT ────────────────────────────────────────────── */}
      <div
        style={{
          position: 'absolute',
          left: '18px',
          top: '36px',
          width: '32px',
          height: '32px',
          borderRadius: '50%',
          background: '#FFFFFF',
          border: '5px solid var(--color-primary, #0D9488)',
          zIndex: 2,
          boxShadow: '0 4px 12px rgba(13, 148, 136, 0.25)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          fontSize: '0.75rem',
          fontWeight: 900,
          color: 'var(--color-primary, #0D9488)',
        }}
      >
        {day.day_number}
      </div>

      {/* ── LEFT COLUMN: MAIN DAY CONTENT ─────────────────────────────────── */}
      <div
        className="card animate-fade-up"
        style={{
          minWidth: 0,
          padding: '24px',
          background: 'var(--color-surface-1, #FFFFFF)',
          borderRadius: '28px',
          border: '1px solid var(--color-surface-3, #E2E8F0)',
          boxShadow: '0 10px 30px rgba(0, 0, 0, 0.04)',
          overflow: 'hidden',
        }}
      >
        {/* Banner Scene */}
        <div
          className="no-print"
          style={{
            position: 'relative',
            margin: '-24px -24px 20px -24px',
            height: '200px',
            overflow: 'hidden',
          }}
        >
          <img
            src={clayScene.src}
            alt={clayScene.label}
            style={{
              width: '100%',
              height: '100%',
              objectFit: 'cover',
              objectPosition: 'center',
            }}
          />
          <div
            style={{
              position: 'absolute',
              inset: 0,
              background: 'linear-gradient(to top, rgba(15, 23, 42, 0.75) 0%, transparent 60%)',
            }}
          />

          {/* Day Badge */}
          <div
            style={{
              position: 'absolute',
              top: '16px',
              left: '16px',
              zIndex: 2,
              background: 'rgba(255, 255, 255, 0.92)',
              backdropFilter: 'blur(10px)',
              borderRadius: '12px',
              padding: '6px 14px',
              fontSize: '0.8rem',
              fontWeight: 900,
              color: '#0F172A',
              letterSpacing: '1px',
              boxShadow: '0 4px 12px rgba(0,0,0,0.15)',
            }}
          >
            Day {String(day.day_number).padStart(2, '0')}
            {(() => {
              if (itineraryStartDate) {
                const d = new Date(itineraryStartDate)
                d.setDate(d.getDate() + day.day_number - 1)
                if (!isNaN(d.getTime())) {
                  return ` • ${d.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' })}`
                }
              }
              return null
            })()}
          </div>

          {/* City Heading */}
          {cityLabel && (
            <div
              style={{
                position: 'absolute',
                bottom: '16px',
                left: '20px',
                zIndex: 2,
                fontSize: '2rem',
                fontWeight: 800,
                color: '#FFFFFF',
                textShadow: '0 2px 10px rgba(0,0,0,0.5)',
              }}
            >
              {cityLabel}
            </div>
          )}
        </div>

        {/* Day Header Title & Action Buttons */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            marginBottom: '20px',
            paddingBottom: '14px',
            borderBottom: '1px dashed var(--color-surface-3, #E2E8F0)',
          }}
        >
          <h3 style={{ fontSize: '1.25rem', fontWeight: 800, color: 'var(--color-text, #0F172A)', margin: 0 }}>
            {day.title && !day.title.includes('Title not provided') ? day.title : `${cityLabel} Highlights`}
          </h3>

          <div className="no-print" style={{ display: 'flex', gap: '8px' }}>
            {!isEditing && !isRegenerating && (
              <>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => setIsEditing(true)}
                >
                  Edit
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={handleRegenerate}
                >
                  Regenerate
                </button>
              </>
            )}
            {isRegenerating && (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                style={{ color: '#EF4444' }}
                onClick={abort}
              >
                Cancel
              </button>
            )}
          </div>
        </div>

        {regenError && (
          <div
            role="alert"
            style={{
              padding: '12px 16px',
              background: 'rgba(239, 68, 68, 0.1)',
              color: '#DC2626',
              fontSize: '0.85rem',
              borderRadius: '12px',
              marginBottom: '16px',
              fontWeight: 600,
            }}
          >
            Regeneration note: {regenError}
          </div>
        )}

        {isRegenerating ? (
          <div style={{ padding: '40px 20px', textAlign: 'center' }}>
            <div className="spinner" style={{ margin: '0 auto' }} />
            <div style={{ marginTop: '14px', fontSize: '1rem', fontWeight: 700, color: 'var(--color-text)' }}>
              Re-curating day itinerary...
            </div>
            <div style={{ marginTop: '4px', fontSize: '0.85rem', color: 'var(--color-primary)', fontWeight: 600 }}>
              {currentStage}
            </div>
          </div>
        ) : isEditing ? (
          <DayEditor
            day={day}
            onSave={handleSave}
            onCancel={() => setIsEditing(false)}
            isSaving={isUpdating}
            error={updateError}
          />
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            {/* Morning, Afternoon, Evening Activity Cards */}
            {TIME_SLOTS.map(({ key, label, theme, icon, accent }) => {
              const slot = day[key]
              if (!slot?.description) return null

              return (
                <div
                  key={key}
                  style={{
                    background: theme,
                    border: '1px solid rgba(0,0,0,0.06)',
                    borderRadius: '20px',
                    padding: '18px 20px',
                    position: 'relative',
                    boxShadow: '0 4px 12px rgba(0,0,0,0.02)',
                  }}
                >
                  {/* Slot Header */}
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <span style={{ fontSize: '1.2rem' }}>{icon}</span>
                      <span
                        style={{
                          fontSize: '0.85rem',
                          fontWeight: 800,
                          color: accent,
                          textTransform: 'uppercase',
                          letterSpacing: '0.5px',
                        }}
                      >
                        {label}
                      </span>
                    </div>

                    {/* Verified Place Badge */}
                    {slot.is_verified && (
                      <div
                        style={{
                          background: '#DCFCE7',
                          color: '#15803D',
                          padding: '3px 10px',
                          borderRadius: '999px',
                          fontSize: '0.72rem',
                          fontWeight: 800,
                          display: 'flex',
                          alignItems: 'center',
                          gap: '4px',
                          border: '1px solid rgba(34, 197, 94, 0.3)',
                        }}
                        title="Verified against real-world POI database"
                      >
                        <span>✓</span> Verified Place
                      </div>
                    )}
                  </div>

                  {/* Activity Timelines & Text */}
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginBottom: '12px' }}>
                    {parseDescription(slot.description).map((part, i) => {
                      const match = part.match(/^\s*(\d{2}:\d{2}(?:\s*[-—]\s*\d{2}:\d{2})?)(?:\s*[-—]\s*)?([\s\S]*)/)
                      if (match) {
                        const [, time, rawText] = match
                        const { cleanText, price, duration } = extractPriceAndClean(rawText)
                        const effectivePrice = price || slot.cost_estimate
                        const effectiveDuration = duration || slot.duration_estimate

                        return (
                          <div
                            key={i}
                            style={{
                              display: 'flex',
                              gap: '12px',
                              alignItems: 'center',
                              justifyContent: 'space-between',
                              background: 'rgba(255, 255, 255, 0.85)',
                              padding: '10px 14px',
                              borderRadius: '12px',
                              border: '1px solid rgba(0,0,0,0.05)',
                              boxShadow: '0 2px 6px rgba(0,0,0,0.02)',
                            }}
                          >
                            <div style={{ display: 'flex', gap: '10px', alignItems: 'flex-start', flex: 1, minWidth: 0 }}>
                              <span
                                style={{
                                  background: '#1E293B',
                                  color: '#FFFFFF',
                                  padding: '2px 8px',
                                  borderRadius: '6px',
                                  fontSize: '0.78rem',
                                  fontWeight: 800,
                                  flexShrink: 0,
                                  marginTop: '2px',
                                }}
                              >
                                {time}
                              </span>
                              <span style={{ fontSize: '0.92rem', color: '#1E293B', lineHeight: 1.5, fontWeight: 500 }}>
                                {cleanText}
                              </span>
                            </div>

                            {/* Total Price & Duration Badges on the right */}
                            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexShrink: 0 }}>
                              {effectiveDuration && (
                                <span
                                  style={{
                                    background: '#F1F5F9',
                                    color: '#16A34A',
                                    padding: '3px 8px',
                                    borderRadius: '8px',
                                    fontSize: '0.75rem',
                                    fontWeight: 700,
                                  }}
                                >
                                  ⏱ {effectiveDuration}
                                </span>
                              )}
                              {effectivePrice && (
                                <span
                                  style={{
                                    background: '#FEF3C7',
                                    color: '#B45309',
                                    padding: '3px 10px',
                                    borderRadius: '8px',
                                    fontSize: '0.78rem',
                                    fontWeight: 800,
                                    boxShadow: '0 1px 3px rgba(0,0,0,0.05)',
                                  }}
                                >
                                  💰 {effectivePrice}
                                </span>
                              )}
                            </div>
                          </div>
                        )
                      }
                      const { cleanText, price } = extractPriceAndClean(part)
                      return (
                        <div key={i} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.92rem', color: '#1E293B', lineHeight: 1.5, fontWeight: 500 }}>
                          <span>{cleanText}</span>
                          {price && (
                            <span style={{ background: '#FEF3C7', color: '#B45309', padding: '2px 8px', borderRadius: '6px', fontSize: '0.78rem', fontWeight: 800 }}>
                              💰 {price}
                            </span>
                          )}
                        </div>
                      )
                    })}
                  </div>

                  {/* Why Recommended Callout */}
                  {slot.why_recommended && (
                    <div
                      style={{
                        background: 'rgba(255, 255, 255, 0.85)',
                        borderLeft: `3px solid ${accent}`,
                        padding: '8px 12px',
                        borderRadius: '8px',
                        fontSize: '0.82rem',
                        color: '#475569',
                        fontStyle: 'italic',
                        marginBottom: '12px',
                      }}
                    >
                      💡 {slot.why_recommended}
                    </div>
                  )}

                  {/* Tags & Metadata Badges */}
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', alignItems: 'center' }}>
                    {slot.location && (
                      <a
                        href={mapsUrl(slot.location, cityLabel, slot.lat, slot.lon)}
                        target="_blank"
                        rel="noopener noreferrer"
                        style={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: '5px',
                          background: '#FFFFFF',
                          border: '1px solid rgba(0,0,0,0.08)',
                          padding: '4px 12px',
                          borderRadius: '999px',
                          fontSize: '0.8rem',
                          fontWeight: 700,
                          color: '#0F172A',
                          textDecoration: 'none',
                        }}
                      >
                        <span>📍</span> {slot.location}
                      </a>
                    )}

                    {slot.reservation_needed && (
                      <span
                        style={{
                          background: '#FEE2E2',
                          color: '#991B1B',
                          padding: '4px 10px',
                          borderRadius: '999px',
                          fontSize: '0.75rem',
                          fontWeight: 700,
                        }}
                      >
                        🎟️ Reservation Needed
                      </span>
                    )}

                    {slot.transport_suggestion && (
                      <span
                        style={{
                          background: '#FFFFFF',
                          border: '1px solid rgba(0,0,0,0.08)',
                          padding: '4px 10px',
                          borderRadius: '999px',
                          fontSize: '0.75rem',
                          color: '#64748B',
                          fontWeight: 600,
                        }}
                      >
                        🚇 {slot.transport_suggestion}
                      </span>
                    )}
                  </div>
                </div>
              )
            })}

            {/* Local Transport Details */}
            {day.local_transport && (
              <div
                style={{
                  background: 'var(--color-surface-2, #F8FAFC)',
                  borderRadius: '16px',
                  padding: '14px 18px',
                  border: '1px solid var(--color-surface-3, #E2E8F0)',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '4px' }}>
                  <span style={{ fontSize: '1rem' }}>🚇</span>
                  <span style={{ fontSize: '0.8rem', fontWeight: 800, color: 'var(--color-text-muted)', textTransform: 'uppercase', letterSpacing: '0.5px' }}>
                    Local Day Transit
                  </span>
                </div>
                <div style={{ fontSize: '0.9rem', color: 'var(--color-text)', fontWeight: 500 }}>
                  {day.local_transport}
                </div>
              </div>
            )}

            {/* Dining Recommendations Section */}
            {day.meals && (day.meals.breakfast || day.meals.lunch || day.meals.dinner) && (
              <div style={{ marginTop: '8px', paddingTop: '16px', borderTop: '1px dashed var(--color-surface-3, #E2E8F0)' }}>
                <h4 style={{ fontSize: '0.9rem', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '1px', color: '#475569', marginBottom: '12px' }}>
                  🍽️ Dining & Culinary Recommendations
                </h4>

                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '14px' }}>
                  {(['breakfast', 'lunch', 'dinner'] as const).map((meal) => {
                    const rawMealDesc = day.meals[meal]
                    const venueKey = `${meal}_venue` as keyof typeof day.meals
                    const venueName = day.meals[venueKey] as string | undefined

                    if (!rawMealDesc && !venueName) return null

                    const { cleanText: rawClean, price: mealPrice } = extractPriceAndClean(rawMealDesc || '')
                    // Strip duplicate venue prefix from notes if present
                    let mealDesc = rawClean
                    if (venueName && mealDesc.toLowerCase().startsWith(venueName.toLowerCase())) {
                      mealDesc = mealDesc.slice(venueName.length).replace(/^[\s\—\–\-\:\,]+/, '').trim()
                    }
                    
                    const mealClayThemes = {
                      breakfast: {
                        bg: 'linear-gradient(145deg, #FFFDF7 0%, #FEF3C7 100%)',
                        border: '1px solid rgba(245, 158, 11, 0.28)',
                        shadow: '0 8px 20px rgba(217, 119, 6, 0.08), inset 0 2px 0 rgba(255, 255, 255, 0.9), inset 0 -2px 1px rgba(245, 158, 11, 0.12)',
                        tagColor: '#B45309',
                        venueColor: '#92400E',
                        icon: '🥐',
                      },
                      lunch: {
                        bg: 'linear-gradient(145deg, #F0FDF9 0%, #D1FAE5 100%)',
                        border: '1px solid rgba(16, 185, 129, 0.28)',
                        shadow: '0 8px 20px rgba(16, 185, 129, 0.08), inset 0 2px 0 rgba(255, 255, 255, 0.9), inset 0 -2px 1px rgba(16, 185, 129, 0.12)',
                        tagColor: '#047857',
                        venueColor: '#065F46',
                        icon: '🍱',
                      },
                      dinner: {
                        bg: 'linear-gradient(145deg, #FDF2F8 0%, #FCE7F3 100%)',
                        border: '1px solid rgba(236, 72, 153, 0.28)',
                        shadow: '0 8px 20px rgba(219, 39, 119, 0.08), inset 0 2px 0 rgba(255, 255, 255, 0.9), inset 0 -2px 1px rgba(236, 72, 153, 0.12)',
                        tagColor: '#BE185D',
                        venueColor: '#9D174D',
                        icon: '🍷',
                      },
                    }

                    const theme = mealClayThemes[meal]

                    return (
                      <div
                        key={meal}
                        style={{
                          background: theme.bg,
                          borderRadius: '20px',
                          padding: '16px',
                          border: theme.border,
                          boxShadow: theme.shadow,
                          display: 'flex',
                          flexDirection: 'column',
                          gap: '8px',
                          transition: 'transform 0.2s ease, box-shadow 0.2s ease',
                        }}
                      >
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                          <span style={{ fontSize: '0.78rem', fontWeight: 900, textTransform: 'uppercase', color: theme.tagColor, display: 'flex', alignItems: 'center', gap: '6px', letterSpacing: '0.5px' }}>
                            <span style={{ fontSize: '1.1rem' }}>{theme.icon}</span> {meal}
                          </span>

                          <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                            {mealPrice && (
                              <span style={{ background: '#FFFFFF', color: '#B45309', fontSize: '0.72rem', fontWeight: 800, padding: '2px 8px', borderRadius: '8px', boxShadow: '0 1px 3px rgba(0,0,0,0.06)' }}>
                                💰 {mealPrice}
                              </span>
                            )}
                          </div>
                        </div>

                        {venueName ? (
                          <>
                            <div style={{ fontWeight: 800, fontSize: '0.94rem', color: theme.venueColor, marginTop: '2px' }}>
                              {venueName}
                            </div>
                            {mealDesc && (
                              <div style={{ fontSize: '0.84rem', color: '#334155', lineHeight: 1.45, fontWeight: 500 }}>
                                {mealDesc}
                              </div>
                            )}
                          </>
                        ) : (
                          <div style={{ fontStyle: 'italic', fontSize: '0.82rem', color: '#64748B', marginTop: '2px' }}>
                            No verified dining recommendation available
                          </div>
                        )}

                        {venueName && (
                          <a
                            href={mapsUrl(
                              venueName,
                              cityLabel,
                              day.meals[`${meal}_lat` as keyof typeof day.meals] as number | undefined,
                              day.meals[`${meal}_lon` as keyof typeof day.meals] as number | undefined
                            )}
                            target="_blank"
                            rel="noopener noreferrer"
                            style={{
                              marginTop: 'auto',
                              paddingTop: '8px',
                              fontSize: '0.74rem',
                              fontWeight: 800,
                              color: theme.tagColor,
                              textDecoration: 'none',
                              display: 'inline-flex',
                              alignItems: 'center',
                              gap: '4px',
                            }}
                          >
                            <span>🗺️</span> Find on Maps
                          </a>
                        )}
                      </div>
                    )
                  })}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* ── RIGHT COLUMN: WEATHER & MAP WIDGET ─────────────────────────────── */}
      {!isEditing && !isRegenerating && (
        <div style={{ position: 'sticky', top: '24px', minWidth: 0, display: 'flex', flexDirection: 'column', gap: '16px' }}>
          {/* Pink 3D Clay Date Pill (Only exact date, no Day prefix) */}
          <div
            className="no-print"
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '8px',
              padding: '11px 20px',
              borderRadius: '999px',
              background: 'linear-gradient(135deg, #F472B6 0%, #EC4899 50%, #DB2777 100%)',
              boxShadow: '0 8px 24px rgba(236, 72, 153, 0.35), inset 0 2px 1px rgba(255, 255, 255, 0.6), inset 0 -2px 2px rgba(157, 23, 77, 0.3)',
              color: '#FFFFFF',
              fontWeight: 800,
              fontSize: '0.92rem',
              letterSpacing: '0.3px',
              border: '1px solid rgba(255, 255, 255, 0.4)',
              textShadow: '0 1px 2px rgba(157, 23, 77, 0.35)',
            }}
          >
            <span style={{ fontSize: '1.05rem' }}>📅</span>
            <span>
              {(() => {
                if (itineraryStartDate) {
                  const d = new Date(itineraryStartDate)
                  d.setDate(d.getDate() + day.day_number - 1)
                  if (!isNaN(d.getTime())) {
                    return d.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' })
                  }
                }
                const fallbackDate = new Date()
                fallbackDate.setDate(fallbackDate.getDate() + day.day_number - 1)
                return fallbackDate.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' })
              })()}
            </span>
          </div>

          <ClayWeather
            cityName={cityLabel || destination}
            lat={day.morning?.lat ?? day.afternoon?.lat ?? day.evening?.lat ?? undefined}
            lon={day.morning?.lon ?? day.afternoon?.lon ?? day.evening?.lon ?? undefined}
            dayNumber={day.day_number}
            startDate={(() => {
              if (itineraryStartDate) {
                const d = new Date(itineraryStartDate)
                d.setDate(d.getDate() + day.day_number - 1)
                if (!isNaN(d.getTime())) {
                  return d.toISOString().split('T')[0]
                }
              }
              const d = new Date()
              d.setDate(d.getDate() + day.day_number - 1)
              return d.toISOString().split('T')[0]
            })()}
            fallbackContext={(day.morning?.description || '') + (day.afternoon?.description || '') + (day.evening?.description || '')}
            dateStr={(() => {
              if (itineraryStartDate) {
                const d = new Date(itineraryStartDate)
                d.setDate(d.getDate() + day.day_number - 1)
                if (!isNaN(d.getTime())) {
                  return d.toLocaleDateString('en-US', { weekday: 'long', month: 'short', day: 'numeric' })
                }
              }
              const d = new Date()
              d.setDate(d.getDate() + day.day_number - 1)
              return d.toLocaleDateString('en-US', { weekday: 'long', month: 'short', day: 'numeric' })
            })()}
          />

          <div
            style={{
              position: 'relative',
              width: '100%',
              height: '480px',
              borderRadius: '24px',
              overflow: 'hidden',
              boxShadow: '0 12px 36px rgba(0,0,0,0.06)',
              border: '1px solid var(--color-surface-3, #E2E8F0)',
            }}
          >
            {(() => {
              const markers: { label: string; query: string; lat?: number; lon?: number }[] = []

              const processSlot = (slotObj: any, prefix: string) => {
                if (!slotObj) return
                const label = slotObj.location || (slotObj.description ? extractLocations(slotObj.description)[0] : '')
                if (label) {
                  markers.push({
                    label: `${prefix}: ${label}`,
                    query: label,
                    lat: typeof slotObj.lat === 'number' && !isNaN(slotObj.lat) ? slotObj.lat : undefined,
                    lon: typeof slotObj.lon === 'number' && !isNaN(slotObj.lon) ? slotObj.lon : undefined,
                  })
                }
              }

              processSlot(day.morning, 'Morning')
              processSlot(day.afternoon, 'Afternoon')
              processSlot(day.evening, 'Evening')

              if (day.meals) {
                if (day.meals.breakfast_venue || (typeof day.meals.breakfast_lat === 'number' && typeof day.meals.breakfast_lon === 'number')) {
                  const bName = day.meals.breakfast_venue || 'Breakfast'
                  markers.push({
                    label: `Breakfast: ${bName}`,
                    query: bName,
                    lat: typeof day.meals.breakfast_lat === 'number' && !isNaN(day.meals.breakfast_lat) ? day.meals.breakfast_lat : undefined,
                    lon: typeof day.meals.breakfast_lon === 'number' && !isNaN(day.meals.breakfast_lon) ? day.meals.breakfast_lon : undefined,
                  })
                }
                if (day.meals.lunch_venue || (typeof day.meals.lunch_lat === 'number' && typeof day.meals.lunch_lon === 'number')) {
                  const lName = day.meals.lunch_venue || 'Lunch'
                  markers.push({
                    label: `Lunch: ${lName}`,
                    query: lName,
                    lat: typeof day.meals.lunch_lat === 'number' && !isNaN(day.meals.lunch_lat) ? day.meals.lunch_lat : undefined,
                    lon: typeof day.meals.lunch_lon === 'number' && !isNaN(day.meals.lunch_lon) ? day.meals.lunch_lon : undefined,
                  })
                }
                if (day.meals.dinner_venue || (typeof day.meals.dinner_lat === 'number' && typeof day.meals.dinner_lon === 'number')) {
                  const dName = day.meals.dinner_venue || 'Dinner'
                  markers.push({
                    label: `Dinner: ${dName}`,
                    query: dName,
                    lat: typeof day.meals.dinner_lat === 'number' && !isNaN(day.meals.dinner_lat) ? day.meals.dinner_lat : undefined,
                    lon: typeof day.meals.dinner_lon === 'number' && !isNaN(day.meals.dinner_lon) ? day.meals.dinner_lon : undefined,
                  })
                }
              }

              if (markers.length > 0) {
                return (
                  <MapWidget
                    destination={cityLabel}
                    daily_routes={[{ day: day.day_number, markers }]}
                  />
                )
              } else {
                return <MapWidget destination={cityLabel} />
              }
            })()}
          </div>
        </div>
      )}
    </div>
  )
}
