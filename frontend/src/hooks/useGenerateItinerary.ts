import { useCallback } from 'react'
import { streamGenerate, streamResumeWorkflow } from '../services/api'
import { useItineraryStore } from '../store/itineraryStore'
import type { TripRequest } from '../types/itinerary'

let _activeController: AbortController | null = null

export function useGenerateItinerary() {
  const store = useItineraryStore()

  const generate = useCallback(async (request: TripRequest) => {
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
          store.appendChunk(event.text || event.content || '')
        } else if (event.type === 'quality_report') {
          store.setQualityWarnings(event.warnings || [])
        } else if (event.type === 'warning') {
          store.addWarning(event.message)
        } else if (event.type === 'checkpoint') {
          store.setCheckpoint({
            workflowId: event.workflow_id,
            issue: event.issue,
            options: event.options,
            requestId: event.request_id,
          })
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
        try {
          if (msg.includes('{')) {
            const parsed = JSON.parse(msg)
            if (parsed.code === 'TRIP_CONTEXT_INVALID' && parsed.violations && parsed.violations.length > 0) {
              msg = parsed.violations.map((v: any) => `${v.message} ${v.suggestion || ''}`).join('\n')
            }
          }
        } catch {
          // Keep original msg
        }
        store.setError(msg)
      }
    }
  }, [store])

  const resumeWorkflow = useCallback(async (workflowId: string, resolutionId: string) => {
    _activeController?.abort()
    _activeController = new AbortController()

    store.setResuming(true)

    try {
      let finalId: string | null = null

      for await (const event of streamResumeWorkflow(workflowId, resolutionId, _activeController.signal)) {
        if (event.type === 'stage') {
          store.setStage(event.name)
        } else if (event.type === 'chunk') {
          store.appendChunk(event.text || event.content || '')
        } else if (event.type === 'quality_report') {
          store.setQualityWarnings(event.warnings || [])
        } else if (event.type === 'warning') {
          store.addWarning(event.message)
        } else if (event.type === 'checkpoint') {
          store.setCheckpoint({
            workflowId: event.workflow_id,
            issue: event.issue,
            options: event.options,
            requestId: event.request_id,
          })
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
        store.setError(err.message || 'Failed to resume workflow')
      }
    }
  }, [store])

  const cancel = useCallback(() => {
    _activeController?.abort()
    _activeController = null
    store.resetGeneration()
  }, [store])

  return {
    generate,
    resumeWorkflow,
    cancel,
    isGenerating: store.isGenerating,
    isResuming: store.isResuming,
    streamedText: store.streamedText,
    generatedId: store.generatedId,
    kbMiss: store.kbMiss,
    kbChunks: store.kbChunks,
    currentStage: store.currentStage,
    qualityWarnings: store.qualityWarnings,
    warnings: store.warnings,
    checkpoint: store.checkpoint,
    error: store.error,
  }
}
