interface WeatherData {
  condition: 'sunny' | 'rain' | 'storm' | 'cloudy' | 'snow' | 'partly_cloudy'
  temp: number
  wind: number
  precip: number
  desc: string
}

interface ClayWeatherProps {
  weather: WeatherData
  cityName: string
  dateStr: string
}

const CONDITION_IMAGES: Record<string, string> = {
  sunny: '/clay_sun.jpg',
  partly_cloudy: '/clay_sun.jpg',
  cloudy: '/clay_sun.jpg',
  rain: '/clay_rain.jpg',
  storm: '/clay_storm.jpg',
  snow: '/clay_rain.jpg'
}

const CONDITION_BG: Record<string, string> = {
  sunny:         'linear-gradient(135deg, #FFF9C4 0%, #FFE082 100%)',
  partly_cloudy: 'linear-gradient(135deg, #E3F2FD 0%, #FFF9C4 100%)',
  cloudy:        'linear-gradient(135deg, #ECEFF1 0%, #CFD8DC 100%)',
  rain:          'linear-gradient(135deg, #E3F2FD 0%, #B0BEC5 100%)',
  storm:         'linear-gradient(135deg, #CFD8DC 0%, #78909C 100%)',
  snow:          'linear-gradient(135deg, #E3F2FD 0%, #B3E5FC 100%)',
}
const CONDITION_FG: Record<string, string> = {
  sunny: '#5D4037', partly_cloudy: '#37474F', cloudy: '#37474F',
  rain: '#1A237E', storm: '#FFFFFF', snow: '#0D47A1',
}

const CW_STYLES = `
  .cw-root {
    border-radius: 24px; padding: 20px;
    display: flex; flex-direction: column; gap: 12px;
    position: relative; overflow: hidden;
    box-shadow: 8px 8px 20px rgba(0,0,0,0.10), -4px -4px 12px rgba(255,255,255,0.6), inset 0 1px 0 rgba(255,255,255,0.55);
  }
  .cw-header { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
  .cw-city { font-family: var(--font-ui); font-size: 0.72rem; font-weight: 900; letter-spacing: 1.8px; text-transform: uppercase; opacity: 0.7; }
  .cw-date { font-family: var(--font-ui); font-size: 0.72rem; font-weight: 600; opacity: 0.55; }
  .cw-main { display: flex; align-items: center; gap: 16px; }
  .cw-img-wrap { width: 90px; height: 90px; border-radius: 20px; overflow: hidden; box-shadow: 0 8px 16px rgba(0,0,0,0.15); flex-shrink: 0; }
  .cw-img { width: 100%; height: 100%; object-fit: cover; animation: cwFloat 6s ease-in-out infinite; }
  .cw-temp { font-family: var(--font-editorial); font-size: 3rem; font-weight: 900; letter-spacing: -3px; line-height: 1; }
  .cw-desc-col { flex: 1; }
  .cw-desc { font-family: var(--font-ui); font-size: 0.88rem; font-weight: 700; margin-bottom: 4px; }
  .cw-stats { display: flex; gap: 10px; font-family: var(--font-ui); font-size: 0.72rem; font-weight: 700; opacity: 0.65; }
  .cw-stat { display: flex; align-items: center; gap: 3px; }
  .cw-orb { position: absolute; border-radius: 50%; pointer-events: none; width: 100px; height: 100px; background: rgba(255,255,255,0.18); bottom: -30px; right: -20px; filter: blur(24px); }
  @keyframes cwFloat { 0%,100% { transform: translateY(0); } 50% { transform: translateY(-4px); } }
`

export function ClayWeather({ weather, cityName, dateStr }: ClayWeatherProps) {
  const bg = CONDITION_BG[weather.condition] ?? CONDITION_BG.cloudy
  const fg = CONDITION_FG[weather.condition] ?? '#37474F'
  const imgSrc = CONDITION_IMAGES[weather.condition] ?? '/clay_sun.jpg'

  return (
    <>
      <style>{CW_STYLES}</style>
      <div className="cw-root no-print" style={{ background: bg, color: fg }}>
        <div className="cw-orb" />
        <div className="cw-header">
          <span className="cw-city">{cityName}</span>
          <span className="cw-date">{dateStr}</span>
        </div>
        <div className="cw-main">
          <div className="cw-img-wrap">
            <img src={imgSrc} alt={weather.desc} className="cw-img" />
          </div>
          <div className="cw-desc-col">
            <div className="cw-temp">{weather.temp}&#176;</div>
            <div className="cw-desc">{weather.desc}</div>
            <div className="cw-stats">
              <div className="cw-stat">
                <svg width="10" height="12" viewBox="0 0 10 12"><path d="M5 0 Q5 0 5 0 C5 0 1 6 1 8.5a4 4 0 0 0 8 0C9 6 5 0 5 0Z" fill="currentColor" opacity="0.7"/></svg>
                {weather.precip}%
              </div>
              <div className="cw-stat">
                <svg width="12" height="10" viewBox="0 0 12 10"><path d="M0 5h8M6 2l4 3-4 3" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" fill="none"/></svg>
                {weather.wind} km/h
              </div>
            </div>
          </div>
        </div>
      </div>
    </>
  )
}

export function getMockWeatherData(text: string, dayNumber: number): WeatherData {
  const lower = text.toLowerCase()
  const isStorm = lower.includes('storm') || lower.includes('thunder') || lower.includes('lightning')
  const isSnow  = lower.includes('snow') || lower.includes('blizzard') || lower.includes('frost')
  const isRain  = lower.includes('rain') || lower.includes('shower') || lower.includes('drizzle')
  const isCloud = lower.includes('cloud') || lower.includes('overcast') || lower.includes('fog')

  const seed = dayNumber * 7 + 13
  const temp = 12 + (seed % 20)
  const wind = 5 + (seed % 18)
  const precip = isRain || isStorm ? 55 + (seed % 35) : isCloud ? 20 + (seed % 25) : 5 + (seed % 15)

  if (isStorm) return { condition: 'storm',        temp, wind, precip, desc: 'Thunderstorm' }
  if (isSnow)  return { condition: 'snow',          temp: temp - 10, wind, precip, desc: 'Light Snow' }
  if (isRain)  return { condition: 'rain',          temp, wind, precip, desc: 'Light Rain' }
  if (isCloud) return { condition: 'partly_cloudy', temp, wind, precip, desc: 'Partly Cloudy' }

  const fallbacks: WeatherData['condition'][] = ['sunny','partly_cloudy','sunny','partly_cloudy','cloudy']
  return { condition: fallbacks[dayNumber % fallbacks.length], temp, wind, precip, desc: 'Clear Sky' }
}
