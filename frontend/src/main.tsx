import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router-dom'
import './index.css'
import { App } from './App'
import { PlannerPage } from './pages/PlannerPage'
import { HistoryPage } from './pages/HistoryPage'
import { ItineraryGenerationPage } from './pages/ItineraryGenerationPage'
import { ItineraryPage } from './pages/ItineraryPage'
import { MyJourney } from './pages/MyJourney'

const router = createBrowserRouter([
  {
    path: '/',
    element: <App />,
    children: [
      { index: true, element: <PlannerPage /> },
      { path: 'history', element: <HistoryPage /> },
      { path: 'my-journey', element: <MyJourney /> },
      { path: 'itinerary/new', element: <ItineraryGenerationPage /> },
      { path: 'itinerary/:id', element: <ItineraryPage /> },
    ],
  },
])

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
)
