import type { Itinerary } from '../../types/itinerary'

interface PrintableViewProps {
  itinerary: Itinerary
}

export function PrintableView({ itinerary }: PrintableViewProps) {
  const startDateStr = itinerary.start_date 
    ? new Date(itinerary.start_date).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })
    : 'Unknown Date'
  
  let endDateStr = 'Unknown Date'
  if (itinerary.start_date && itinerary.duration_days) {
    const end = new Date(itinerary.start_date)
    end.setDate(end.getDate() + itinerary.duration_days - 1)
    endDateStr = end.toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })
  }

  // Get mock weather since the weather api is mocked in DayCard
  const getMockWeather = (isRainy: boolean) => {
    return isRainy ? '🌧️ 18°C · Light Rain' : '☀️ 24°C · Partly Cloudy'
  }

  return (
    <div className="print-only" style={{ fontFamily: 'sans-serif', color: '#000', background: '#fff', padding: '20px' }}>
      
      {/* HEADER */}
      <div style={{ borderBottom: '2px solid #000', paddingBottom: '20px', marginBottom: '30px' }}>
        <h1 style={{ margin: '0 0 10px 0', fontSize: '28px', textTransform: 'uppercase', letterSpacing: '2px' }}>
          CARTENA — {itinerary.destination.toUpperCase()}
        </h1>
        <div style={{ fontSize: '16px', fontWeight: 'bold' }}>
          {itinerary.duration_days} DAYS · {startDateStr.toUpperCase()} — {endDateStr.toUpperCase()}
        </div>
      </div>

      {/* DAYS */}
      {itinerary.days.map((day) => {
        const fullText = (day.morning?.description + day.afternoon?.description + day.evening?.description).toLowerCase()
        const isRainy = fullText.includes('rain') || fullText.includes('shower') || fullText.includes('storm')

        return (
          <div key={day.day_number} style={{ marginBottom: '40px', pageBreakInside: 'avoid' }}>
            
            {/* Day Header */}
            <div style={{ borderBottom: '1px solid #ccc', paddingBottom: '10px', marginBottom: '20px' }}>
              <h2 style={{ margin: 0, fontSize: '20px', textTransform: 'uppercase' }}>
                DAY {day.day_number} — {day.city || itinerary.destination}
              </h2>
            </div>

            {/* Time Slots */}
            {(['morning', 'afternoon', 'evening'] as const).map(slotKey => {
              const slot = day[slotKey]
              if (!slot || !slot.description) return null
              
              return (
                <div key={slotKey} style={{ marginBottom: '15px' }}>
                  <h3 style={{ margin: '0 0 5px 0', fontSize: '14px', textTransform: 'uppercase', color: '#555' }}>
                    {slotKey}
                  </h3>
                  {slot.location && (
                    <div style={{ fontWeight: 'bold', fontSize: '14px', marginBottom: '4px' }}>
                      {slot.duration_estimate ? `${slot.duration_estimate} — ` : ''}{slot.location}
                    </div>
                  )}
                  <p style={{ margin: 0, fontSize: '14px', lineHeight: 1.4 }}>
                    {slot.description}
                  </p>
                </div>
              )
            })}

            {/* Dining */}
            {(day.meals?.breakfast || day.meals?.lunch || day.meals?.dinner) && (
              <div style={{ marginTop: '20px' }}>
                <h3 style={{ margin: '0 0 10px 0', fontSize: '14px', textTransform: 'uppercase', color: '#555' }}>
                  DINING
                </h3>
                {(['breakfast', 'lunch', 'dinner'] as const).map(meal => {
                  const mealDesc = day.meals?.[meal]
                  const venue = day.meals?.[`${meal}_venue` as keyof typeof day.meals]
                  if (!mealDesc) return null
                  return (
                    <div key={meal} style={{ marginBottom: '6px', fontSize: '14px' }}>
                      <strong>{meal.charAt(0).toUpperCase() + meal.slice(1)}:</strong> {venue ? `${venue} - ` : ''} {mealDesc}
                    </div>
                  )
                })}
              </div>
            )}

            {/* Weather */}
            <div style={{ marginTop: '20px' }}>
              <h3 style={{ margin: '0 0 5px 0', fontSize: '14px', textTransform: 'uppercase', color: '#555' }}>
                WEATHER
              </h3>
              <div style={{ fontSize: '14px' }}>
                {day.city || itinerary.destination} · {getMockWeather(isRainy)}
              </div>
            </div>

            <div style={{ borderBottom: '1px dashed #eee', margin: '30px 0' }} />
          </div>
        )
      })}
    </div>
  )
}
