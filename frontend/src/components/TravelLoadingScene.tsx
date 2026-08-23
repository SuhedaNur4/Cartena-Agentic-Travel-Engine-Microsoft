export function TravelLoadingScene() {
  return (
    <div
      style={{
        width: '100%',
        height: '300px',
        borderRadius: '24px',
        overflow: 'hidden',
        position: 'relative',
        boxShadow: '0 12px 30px rgba(0,0,0,0.08)',
        marginBottom: '24px',
        backgroundColor: '#f1f1f1'
      }}
    >
      <img 
        src="/clay-loading.jpg" 
        alt="Curating trip" 
        style={{ width: '100%', height: '100%', objectFit: 'cover' }} 
        onError={(e) => {
          // Fallback if clay-loading.jpg is missing
          (e.target as HTMLImageElement).src = '/clay-europe.jpg';
        }}
      />
    </div>
  )
}
