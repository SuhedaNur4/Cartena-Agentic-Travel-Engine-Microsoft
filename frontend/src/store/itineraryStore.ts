import { create } from 'zustand'
import type { ItinerarySummary, HITLCheckpoint } from '../types/itinerary'

interface ItineraryState {
  isGenerating: boolean
  isResuming: boolean
  streamedText: string
  generatedId: string | null
  kbMiss: boolean
  kbChunks: number
  currentStage: string
  qualityWarnings: string[]
  warnings: string[]
  checkpoint: HITLCheckpoint | null

  history: ItinerarySummary[]
  historyLoading: boolean

  error: string | null

  startGeneration: () => void
  appendChunk: (token: string) => void
  setContext: (kbChunks: number, kbMiss: boolean) => void
  setStage: (stage: string) => void
  setQualityWarnings: (warnings: string[]) => void
  addWarning: (warning: string) => void
  setCheckpoint: (checkpoint: HITLCheckpoint | null) => void
  setResuming: (isResuming: boolean) => void
  completeGeneration: (id: string) => void
  setError: (message: string) => void
  resetGeneration: () => void
  setHistory: (items: ItinerarySummary[]) => void
  setHistoryLoading: (loading: boolean) => void
}

export const useItineraryStore = create<ItineraryState>((set) => ({
  isGenerating: false,
  isResuming: false,
  streamedText: '',
  generatedId: null,
  kbMiss: false,
  kbChunks: 0,
  currentStage: '',
  qualityWarnings: [],
  warnings: [],
  checkpoint: null,
  history: [],
  historyLoading: false,
  error: null,

  startGeneration: () =>
    set({
      isGenerating: true,
      isResuming: false,
      streamedText: '',
      generatedId: null,
      kbMiss: false,
      kbChunks: 0,
      currentStage: 'Initializing generation pipeline...',
      qualityWarnings: [],
      warnings: [],
      checkpoint: null,
      error: null,
    }),

  appendChunk: (token) =>
    set((state) => ({ streamedText: state.streamedText + token })),

  setContext: (kbChunks, kbMiss) =>
    set({ kbChunks, kbMiss }),

  setStage: (stage) =>
    set({ currentStage: stage }),

  setQualityWarnings: (warnings) =>
    set({ qualityWarnings: warnings }),

  addWarning: (warning) =>
    set((state) => ({ warnings: [...state.warnings, warning] })),

  setCheckpoint: (checkpoint) =>
    set({ checkpoint, isResuming: false }),

  setResuming: (isResuming) =>
    set({ isResuming, checkpoint: null }),

  completeGeneration: (id) =>
    set({
      isGenerating: false,
      isResuming: false,
      generatedId: id,
      checkpoint: null,
      currentStage: 'Complete! Preparing your itinerary view...',
    }),

  setError: (message) =>
    set({ isGenerating: false, isResuming: false, error: message }),

  resetGeneration: () =>
    set({
      isGenerating: false,
      isResuming: false,
      streamedText: '',
      generatedId: null,
      kbMiss: false,
      kbChunks: 0,
      currentStage: '',
      qualityWarnings: [],
      warnings: [],
      checkpoint: null,
      error: null,
    }),

  setHistory: (items) => set({ history: items }),
  setHistoryLoading: (loading) => set({ historyLoading: loading }),
}))
