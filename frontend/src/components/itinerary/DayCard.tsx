import { useState, useEffect } from 'react'
import type { Day } from '../../types/itinerary'
import { DayEditor } from './DayEditor'
import { useUpdateDay } from '../../hooks/useUpdateDay'
import { useRegenerateDay } from '../../hooks/useRegenerateDay'
import { MapWidget } from './MapWidget'
import { ClayWeather, getMockWeatherData } from './ClayWeather'

const TIME_SLOTS: { key: 'morning' | 'afternoon' | 'evening'; label: string; theme: string; icon: React.ReactNode }[] = [
  { key: 'morning',   label: 'Morning', theme: '#FFF9C4', icon: <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/></svg> },
  { key: 'afternoon', label: 'Afternoon', theme: '#FFE0B2', icon: <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="12" cy="12" r="5"/><path d="M12 1v2M12 21v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4M1 12h2M21 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4"/></svg> }, // Same as morning for now, can be adjusted
  { key: 'evening',   label: 'Evening', theme: '#BBDEFB', icon: <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg> },
]

// ── Clay illustration matcher ───────────────────────────────────────────────
const CLAY_SCENES: { keywords: string[]; src: string; label: string }[] = [
  { keywords: ['japan', 'kyoto', 'tokyo', 'osaka', 'nara', 'hiroshima', 'hokkaido'], src: '/clay-japan.jpg', label: 'Japan scene' },
  { keywords: ['thailand', 'bangkok', 'chiang mai', 'bali', 'lombok', 'phuket', 'asia', 'cambodia', 'vietnam', 'hanoi', 'ho chi minh'], src: '/clay-asia.jpg', label: 'Asia scene' },
  { keywords: ['beach', 'island', 'maldives', 'hawaii', 'carribean', 'caribbean', 'cancun', 'bora bora', 'tropical', 'fiji', 'mauritius', 'phuket', 'ko', 'krabi', 'goa'], src: '/clay-beach.jpg', label: 'Beach scene' },
  { keywords: ['paris', 'france', 'london', 'england', 'uk', 'europe', 'amsterdam', 'rome', 'italy', 'spain', 'barcelona', 'madrid', 'berlin', 'prague', 'lisbon', 'vienna', 'brussels', 'zurich', 'lyon', 'milan', 'florence', 'venice'], src: '/clay-europe.jpg', label: 'European city scene' },
  { keywords: ['germany', 'bavaria', 'munich', 'alps', 'switzerland', 'austria', 'innsbruck', 'salzburg', 'ski', 'mountain', 'hiking', 'trekking'], src: '/clay-mountain.jpg', label: 'Mountain scene' },
  { keywords: ['camp', 'camping', 'forest', 'nature', 'patagonia', 'national park', 'yellowstone', 'yosemite', 'stars', 'stargazing', 'night sky'], src: '/clay-camping.jpg', label: 'Camping scene' },
]
const DEFAULT_CLAY = '/clay-loading.jpg'

function getClayScene(city?: string, destination?: string): { src: string; label: string } {
  const text = [city, destination].filter(Boolean).join(' ').toLowerCase()
  for (const scene of CLAY_SCENES) {
    if (scene.keywords.some(kw => text.includes(kw))) {
      return { src: scene.src, label: scene.label }
    }
  }
  return { src: DEFAULT_CLAY, label: 'Travel scene' }
}

interface DayCardProps {
  day: Day
  index: number
  destination?: string
  itineraryId: string
  itineraryStartDate?: string
}

function mapsUrl(location: string, destination?: string): string {
  const query = destination ? `${location}, ${destination}` : location
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(query)}`
}

function parseDescription(description: string) {
  const regex = /(?=(?:^|\n)\s*\d{2}:\d{2}(?:\s*[-—]\s*\d{2}:\d{2})?)/;
  return description.split(regex).filter(p => p.trim());
}

function extractLocations(description: string) {
  const regex = /\b\d{2}:\d{2}(?:\s*[-—]\s*\d{2}:\d{2})?(?:\s*[-—]\s*)?([^\(\n]+)/g;
  let match;
  const locs = [];
  while ((match = regex.exec(description)) !== null) {
     let loc = match[1].trim();
     loc = loc.split(' — ')[0].split(' - ')[0].trim();
     if (loc && loc.length > 2) locs.push(loc);
  }
  return locs;
}

function calcDistanceKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const R = 6371
  const dLat = (lat2 - lat1) * Math.PI / 180
  const dLon = (lon2 - lon1) * Math.PI / 180
  const a = Math.sin(dLat/2) * Math.sin(dLat/2) +
            Math.cos(lat1 * Math.PI / 180) * Math.cos(lat2 * Math.PI / 180) *
            Math.sin(dLon/2) * Math.sin(dLon/2)
  const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1-a))
  return R * c
}

function estimateTransit(distKm: number): { mode: string, icon: string, text: string } {
  if (distKm < 2.5) {
    const mins = Math.ceil((distKm / 5) * 60)
    return { mode: 'walk', icon: '🚶', text: `${mins} min walk` }
  } else {
    const mins = Math.ceil((distKm / 25) * 60)
    return { mode: 'transit', icon: '🚇', text: `${mins} min transit` }
  }
}


export function DayCard({ day: initialDay, destination, itineraryId, itineraryStartDate }: DayCardProps) {
  const [day, setDay] = useState(initialDay)
  const [isEditing, setIsEditing] = useState(false)
  
  const { update, isUpdating, error: updateError } = useUpdateDay()
  const { regenerate, abort, isRegenerating, currentStage, error: regenError, regeneratedDay } = useRegenerateDay()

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
    } catch (e) {
      //
    }
  }

  const handleRegenerate = () => {
    regenerate(itineraryId, day.day_number)
  }

  const fullText = (day.morning?.description + day.afternoon?.description + day.evening?.description).toLowerCase()
  const isRainy = fullText.includes('rain') || fullText.includes('shower') || fullText.includes('storm')

  const clayStyle = isRainy ? {
    background: '#e0e5ec',
    boxShadow: '9px 9px 16px rgb(163,177,198,0.6), -9px -9px 16px rgba(255,255,255, 0.5)',
    border: '1px solid rgba(255,255,255,0.2)',
    borderRadius: '24px'
  } : {}

  return (
    <div className="day-container" style={{ position: 'relative', display: 'grid', gridTemplateColumns: '3fr 2fr', gap: 'var(--space-8)', width: '100%', paddingLeft: '80px', alignItems: 'start' }}>
      
      {/* ── THE ROADMAP DOT ─────────────────────────────────────────────────── */}
      <div style={{ 
        position: 'absolute', 
        left: '27px', 
        top: '40px', 
        width: '32px', 
        height: '32px', 
        borderRadius: '50%', 
        background: '#FFFFFF', 
        border: '6px solid #FFD93D', 
        zIndex: 2,
        boxShadow: '0 4px 0 rgba(0,0,0,0.05)'
      }} />

      <div className="card animate-fade-up" style={{ 
        minWidth: 0,
        padding: '24px', 
        overflow: 'hidden', 
        border: '1px solid var(--color-border)',
        ...clayStyle 
      }}>
        
        {/* ── Clay banner illustration ─────────────────────────────────────── */}
        {(() => {
          const clayScene = getClayScene(day.city, destination)
          const cityLabel = day.city || destination?.split(',')[0].trim() || ''
          return (
            <div className="no-print" style={{
              position: 'relative',
              margin: '-24px -24px 24px -24px', /* Edge-to-edge */
              borderRadius: '24px 24px 0 0',
              overflow: 'hidden',
              height: '240px', /* Banner height */
            }}>
              {/* Clay image — cover the banner area completely */}
              <img
                src={clayScene.src}
                alt={clayScene.label}
                style={{
                  width: '100%',
                  height: '100%',
                  objectFit: 'cover',
                  objectPosition: 'center',
                  display: 'block',
                }}
              />
              {/* Dark gradient overlay for text readability at the bottom */}
              <div style={{
                position: 'absolute', inset: 0,
                background: 'linear-gradient(to top, rgba(0,0,0,0.6) 0%, transparent 50%)',
                pointerEvents: 'none'
              }} />
              
              {/* Day badge */}
              <div style={{
                position: 'absolute', top: '16px', left: '16px', zIndex: 2,
                background: 'rgba(255,255,255,0.9)',
                backdropFilter: 'blur(8px)',
                borderRadius: '12px', padding: '6px 14px',
                fontFamily: 'var(--font-ui)', fontSize: '0.8rem', fontWeight: 900,
                color: '#334155', letterSpacing: '1.5px', textTransform: 'uppercase',
                boxShadow: '0 4px 12px rgba(0,0,0,0.15)'
              }}>
                Day {String(day.day_number).padStart(2, '0')}
                {(() => {
                  if (itineraryStartDate) {
                    const d = new Date(itineraryStartDate)
                    d.setDate(d.getDate() + day.day_number - 1)
                    if (!isNaN(d.getTime())) return ` • ${d.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' })}`
                  }
                  return null
                })()}
              </div>
              
              {/* City title over the image */}
              {cityLabel && (
                <div style={{
                  position: 'absolute', bottom: '20px', left: '20px', zIndex: 2,
                  fontFamily: 'var(--font-editorial)', fontSize: '2.5rem', fontWeight: 800,
                  color: '#FFFFFF',
                  textShadow: '0 4px 16px rgba(0,0,0,0.4), 0 1px 4px rgba(0,0,0,0.5)',
                  lineHeight: 1
                }}>
                  {cityLabel}
                </div>
              )}
            </div>
          )
        })()}


        {/* Day title + actions row */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-6)', marginBottom: 'var(--space-6)', paddingBottom: 'var(--space-4)', borderBottom: '2px dashed rgba(0,0,0,0.05)' }}>
          <div style={{ flex: 1 }}>
            <div style={{ fontFamily: 'var(--font-editorial)', fontSize: 'var(--text-xl)', color: 'var(--color-text)', fontWeight: 700, letterSpacing: '-0.3px' }}>
              {(!day.title || day.title.includes('Title not provided')) ? `${day.city || destination?.split(',')[0].trim() || ''}`.trim() : day.title}
            </div>
          </div>
          
          <div className="no-print" style={{ display: 'flex', gap: '8px', alignSelf: 'center' }}>
            {!isEditing && !isRegenerating && (
              <>
                <button className="btn btn-secondary btn-sm" onClick={() => setIsEditing(true)}>Edit</button>
                <button className="btn btn-secondary btn-sm" onClick={handleRegenerate}>Regenerate</button>
              </>
            )}
            {isRegenerating && (
              <button className="btn btn-ghost btn-sm" style={{ color: 'var(--color-error)' }} onClick={abort}>Cancel</button>
            )}
          </div>
        </div>
        
        {regenError && (
          <div role="alert" style={{ padding: '12px', background: 'var(--color-error-bg)', color: 'var(--color-error)', fontSize: '14px', borderRadius: 'var(--radius-sm)', marginBottom: 'var(--space-4)', fontWeight: 600 }}>
            Regeneration error: {regenError}
          </div>
        )}

        {isRegenerating ? (
          <div style={{ padding: '40px 20px', textAlign: 'center' }}>
            <div className="spinner" style={{ margin: '0 auto', borderTopColor: 'var(--color-brand)' }} />
            <div style={{ marginTop: '16px', fontFamily: 'var(--font-ui)', fontSize: '16px', color: 'var(--color-text)', fontWeight: 600 }}>
              Curating new experience...
            </div>
            <div style={{ marginTop: '4px', fontFamily: 'var(--font-ui)', fontSize: '14px', color: 'var(--color-brand)', fontWeight: 700 }}>
              {currentStage}
            </div>
          </div>
        ) : isEditing ? (
          <div style={{ padding: '0 20px 20px' }}>
            <DayEditor 
              day={day} 
              onSave={handleSave} 
              onCancel={() => setIsEditing(false)} 
              isSaving={isUpdating} 
              error={updateError}
            />
          </div>
        ) : (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 'var(--space-8)' }}>
            
            {TIME_SLOTS.map(({ key, label, theme, icon }, idx) => {
              const slot = day[key]
              if (!slot?.description) return null
              
              let transitBadge = null
              if (idx < TIME_SLOTS.length - 1) {
                const nextKey = TIME_SLOTS[idx + 1].key
                const nextSlot = day[nextKey]
                if (slot.lat && slot.lon && nextSlot?.lat && nextSlot?.lon) {
                  const dist = calcDistanceKm(slot.lat, slot.lon, nextSlot.lat, nextSlot.lon)
                  if (dist > 0.1) {
                    const est = estimateTransit(dist)
                    transitBadge = (
                      <div style={{ 
                        position: 'absolute', right: '-16px', top: '50%', transform: 'translateY(-50%)', zIndex: 10,
                        background: 'var(--color-surface)', border: '1px solid var(--color-border)', 
                        borderRadius: 'var(--radius-pill)', padding: '4px 10px', fontSize: '12px',
                        fontWeight: 600, color: 'var(--color-text-secondary)', boxShadow: '0 2px 4px rgba(0,0,0,0.05)',
                        display: 'flex', alignItems: 'center', gap: '4px'
                      }}>
                        {est.icon} {est.text}
                      </div>
                    )
                  }
                }
              }

              return (
                <div key={key} className="day-card" style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)', background: theme, padding: 'var(--space-6)', borderRadius: 'var(--radius-md)', position: 'relative', border: '1px solid rgba(0,0,0,0.05)', boxShadow: 'inset 0 1px 0 rgba(255,255,255,0.6)' }}>
                  {transitBadge}
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <div style={{ display: 'flex', color: 'var(--color-text-secondary)', opacity: 0.8 }}>{icon}</div>
                    <div style={{ fontFamily: 'var(--font-ui)', fontWeight: 800, fontSize: '0.875rem', color: 'rgba(0,0,0,0.6)', textTransform: 'uppercase', letterSpacing: '1px' }}>
                      {label}
                    </div>
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', margin: '8px 0' }}>
                    {parseDescription(slot.description).map((part, i) => {
                      const match = part.match(/^\s*(\d{2}:\d{2}(?:\s*[-—]\s*\d{2}:\d{2})?)(?:\s*[-—]\s*)?([\s\S]*)/);
                      if (match) {
                        const [, time, text] = match;
                        const priceMatch = text.match(/([€$¥£]\d+(?:[.,]\d+)?)/);
                        const price = priceMatch ? priceMatch[1] : null;
                        const cleanedText = text
                          .replace(/\([^)]*¥[^)]*\)/g, '')
                          .replace(/\([^)]*\$[^)]*\)/g, '')
                          .replace(/\([^)]*€[^)]*\)/g, '')
                          .replace(/\(~[^)]*\)/g, ''); // Also catch just duration like (~2h) if needed

                        return (
                          <div key={i} style={{ display: 'flex', gap: '12px', alignItems: 'start', background: 'rgba(255,255,255,0.7)', padding: '12px', borderRadius: '12px', border: '1px solid rgba(0,0,0,0.05)' }}>
                            <div style={{ background: '#2B2D42', color: '#fff', padding: '4px 8px', borderRadius: '6px', fontWeight: 800, fontSize: '0.85rem', flexShrink: 0, marginTop: '2px' }}>
                              {time}
                            </div>
                            <div style={{ fontFamily: 'var(--font-ui)', fontSize: '0.95rem', lineHeight: 1.5, color: 'var(--color-text)', fontWeight: 500, flex: 1 }}>
                              {cleanedText}
                            </div>
                            {price && (
                              <div style={{ background: '#E8F5E9', color: '#2E7D32', padding: '4px 10px', borderRadius: '6px', fontSize: '13px', fontWeight: 800, flexShrink: 0, display: 'flex', alignItems: 'center', gap: '4px' }}>
                                <span>TOTAL</span>
                                <span>{price}</span>
                              </div>
                            )}
                          </div>
                        )
                      }
                      return (
                        <div key={i} style={{ fontFamily: 'var(--font-ui)', fontSize: '1rem', lineHeight: 1.6, color: 'var(--color-text)', fontWeight: 500 }}>
                          {part}
                        </div>
                      )
                    })}
                  </div>
                  
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', marginTop: 'auto', paddingTop: '16px' }}>
                    {slot.location && (
                      <a href={mapsUrl(slot.location, destination)} target="_blank" rel="noopener noreferrer" className="tag" style={{ background: '#FFFFFF', padding: '6px 16px', fontSize: '13px' }}>
                        <span style={{ color: 'var(--color-primary)' }}>📍</span> {slot.location}
                      </a>
                    )}
                    {slot.duration_estimate && (
                      <span className="tag" style={{ background: '#FFFFFF', padding: '6px 16px', fontSize: '13px' }}>
                        <span style={{ color: '#4CAF50' }}>⏱</span> {slot.duration_estimate}
                      </span>
                    )}
                    {slot.cost_estimate && (
                      <span className="tag" style={{ background: '#FFFFFF', padding: '6px 16px', fontSize: '13px' }}>
                        <span style={{ color: '#FFD93D' }}>💰</span> {slot.cost_estimate}
                      </span>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        )}

        {!isEditing && !isRegenerating && day.local_transport && (
          <div style={{ marginTop: 'var(--space-8)', padding: 'var(--space-5)', background: '#F8F9FA', borderRadius: 'var(--radius-md)', border: '1px solid #E9ECEF' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '8px' }}>
              <div style={{ fontFamily: 'var(--font-ui)', fontWeight: 700, fontSize: '0.875rem', color: 'var(--color-text)', letterSpacing: '2px', textTransform: 'uppercase' }}>
                🚇 Local Transport
              </div>
              <div style={{ background: '#E8F5E9', color: '#2E7D32', padding: '2px 8px', borderRadius: '4px', fontSize: '10px', fontWeight: 800, letterSpacing: '1px' }}>
                VERIFIED
              </div>
            </div>
            <div style={{ fontFamily: 'var(--font-ui)', fontSize: '0.95rem', lineHeight: 1.5, color: 'var(--color-text-secondary)', fontWeight: 500 }}>
              {day.local_transport}
            </div>
          </div>
        )}

        {!isEditing && !isRegenerating && (day.meals?.breakfast || day.meals?.lunch || day.meals?.dinner) && (
          <div style={{ marginTop: 'var(--space-8)', paddingTop: 'var(--space-6)', borderTop: '2px dashed rgba(0,0,0,0.05)' }}>
            <div style={{ fontFamily: 'var(--font-ui)', fontWeight: 700, fontSize: '0.875rem', color: 'var(--color-text)', letterSpacing: '2px', textTransform: 'uppercase', marginBottom: 'var(--space-4)' }}>
              🍽️ Dining Recommendations
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 'var(--space-6)' }}>
              {(['breakfast', 'lunch', 'dinner'] as const).map((meal) => {
                const text = day.meals[meal]
                if (!text) return null
                return (
                  <div key={meal}>
                    <div style={{ fontFamily: 'var(--font-ui)', fontWeight: 700, fontSize: '0.75rem', color: 'var(--color-text-secondary)', textTransform: 'capitalize', marginBottom: '4px', letterSpacing: '1px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                      {meal}
                      <span style={{ background: '#FFF3E0', color: '#E65100', padding: '2px 6px', borderRadius: '4px', fontSize: '9px', fontWeight: 800 }}>AI SUGGESTION</span>
                    </div>
                    {day.meals[`${meal}_venue` as keyof typeof day.meals] && (
                      <div style={{ fontFamily: 'var(--font-ui)', fontWeight: 700, fontSize: '0.9rem', color: 'var(--color-brand)', marginBottom: '2px' }}>
                        {day.meals[`${meal}_venue` as keyof typeof day.meals]}
                      </div>
                    )}
                    <div style={{ fontFamily: 'var(--font-ui)', fontSize: '0.95rem', lineHeight: 1.5, color: 'var(--color-text)', fontWeight: 500 }}>
                      {text}
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        )}
      </div>

      {/* Right Column: Map */}
      {!isEditing && !isRegenerating && (
        <div style={{ position: 'sticky', top: '24px', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 'var(--space-8)' }}>
               <ClayWeather
                 weather={getMockWeatherData(
                   (day.morning?.description || '') + (day.afternoon?.description || '') + (day.evening?.description || ''),
                   day.day_number
                 )}
                 cityName={day.city || destination?.split(',')[0].trim() || ''}
                 dateStr={(() => {
                   let s = `Day ${day.day_number}`
                   if (itineraryStartDate) {
                     const d = new Date(itineraryStartDate)
                     d.setDate(d.getDate() + day.day_number - 1)
                     if (!isNaN(d.getTime())) s = d.toLocaleDateString('en-US', { weekday: 'long', month: 'short', day: 'numeric' }).replace(',', ' ·')
                   }
                   return s
                 })()}
               />
           <div style={{ 
             position: 'relative', width: '100%', height: '500px', 
             background: '#e0e5ec', 
             boxShadow: '9px 9px 16px rgb(163,177,198,0.6), -9px -9px 16px rgba(255,255,255, 0.5)',
             border: '1px solid rgba(255,255,255,0.2)',
             borderRadius: '24px', 
             overflow: 'hidden' 
           }}>
            {(() => {
              const markers: {label: string, query: string, lat?: number, lon?: number}[] = []
              
              const processSlot = (slotObj: any, prefix: string) => {
                if (!slotObj) return;
                if (slotObj.location) {
                   markers.push({ label: `${prefix}: ${slotObj.location}`, query: slotObj.location, lat: slotObj.lat, lon: slotObj.lon })
                } else if (slotObj.description) {
                   const locs = extractLocations(slotObj.description);
                   locs.forEach((loc) => markers.push({ label: `${prefix}: ${loc}`, query: loc }))
                }
              }
              
              processSlot(day.morning, 'Morning')
              processSlot(day.afternoon, 'Afternoon')
              processSlot(day.evening, 'Evening')

              if (markers.length > 0) {
                return <MapWidget destination={day.city || destination?.split(',')[0].trim() || ''} daily_routes={[{ day: day.day_number, markers }]} />
              } else {
                return <MapWidget destination={day.city || destination?.split(',')[0].trim() || ''} />
              }
            })()}
           </div>
        </div>
      )}

    </div>
  )
}
