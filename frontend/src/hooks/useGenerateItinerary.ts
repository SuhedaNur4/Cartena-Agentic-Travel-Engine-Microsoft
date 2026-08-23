import { useCallback } from 'react'
import { streamGenerate } from '../services/api'
import { useItineraryStore } from '../store/itineraryStore'
import type { TripRequest } from '../types/itinerary'

/**
 * Module-level AbortController.
 *
 * WHY: useGenerateItinerary() is called independently in PlannerPage (for
 * `generate`) and in ItineraryGenerationPage (for `cancel` / status reads).
 * Each hook call creates a new React component instance, so a useRef would
 * be scoped to that instance — the page that holds the Cancel button never
 * sees the controller created on the page that called generate().
 *
 * A module-level variable is shared across all instances of this hook within
 * the same JS module lifetime.  It is NOT reactive (no re-render on change),
 * which is intentional — the controller is an imperative handle, not state.
 */
let _activeController: AbortController | null = null

export function useGenerateItinerary() {
  const store = useItineraryStore()

  const generate = useCallback(async (request: TripRequest) => {
    // Abort any in-flight request before starting a new one
    _activeController?.abort()
    _activeController = new AbortController()

    store.startGeneration()

    try {
      let finalId: string | null = null

      for await (const event of streamGenerate(request, _activeController.signal)) {
        if (event.type === 'stage') {
          store.setStage(event.name)
        } else if (event.type === 'context') {
          store.setContext(event.kb_chunks, event.kb_miss)
        } else if (event.type === 'chunk') {
          store.appendChunk(event.content)
        } else if (event.type === 'quality_report') {
          store.setQualityWarnings(event.warnings)
        } else if (event.type === 'done') {
          if (event.id) finalId = event.id
        } else if (event.type === 'error') {
          store.setError(event.message)
          return
        }
      }

      if (finalId) {
        store.completeGeneration(finalId)
      }
    } catch (err: any) {
      if (err.name !== 'AbortError') {
        let msg = err.message || 'Generation failed'
        // Handle pre-generation validation errors (HTTP 422)
        try {
          if (msg.includes('{')) {
            const parsed = JSON.parse(msg)
            if (parsed.code === 'TRIP_CONTEXT_INVALID' && parsed.violations && parsed.violations.length > 0) {
              msg = parsed.violations.map((v: any) => `${v.message} ${v.suggestion || ''}`).join('\n')
            }
          }
        } catch (e) { }

        store.setError(msg)
      }
      // AbortError is intentional cancel — silently reset state
    }
  }, [store])

  const cancel = useCallback(() => {
    // Abort the shared module-level controller — works from any route
    _activeController?.abort()
    _activeController = null
    store.resetGeneration()
  }, [store])

  return {
    generate,
    cancel,
    isGenerating: store.isGenerating,
    streamedText: store.streamedText,
    generatedId: store.generatedId,
    kbMiss: store.kbMiss,
    kbChunks: store.kbChunks,
    currentStage: store.currentStage,
    qualityWarnings: store.qualityWarnings,
    error: store.error,
  }
}
