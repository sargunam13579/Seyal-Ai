import { render, act, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import React from 'react'

// Mock SeyalAiContext & VoiceContext state
interface MessageItem {
  id: string
  role: 'user' | 'assistant'
  content: string
  timestamp: string
}

let messagesState: MessageItem[] = []
let transcriptListeners: Array<(text: string) => void> = []
let textInputOpenState = false

const mockSetComputerUseMessages = vi.fn((updater: any) => {
  if (typeof updater === 'function') {
    messagesState = updater(messagesState)
  } else {
    messagesState = updater
  }
})

const mockSetIsTextInputPopupOpen = vi.fn((updater: any) => {
  if (typeof updater === 'function') {
    textInputOpenState = updater(textInputOpenState)
  } else {
    textInputOpenState = updater
  }
})

vi.mock('../context/SeyalAiContext', () => ({
  useSeyalAi: () => ({
    computerUseMessages: messagesState,
    setComputerUseMessages: mockSetComputerUseMessages,
    computerUseConversationId: 'test-conv-1',
    setComputerUseConversationId: vi.fn(),
    addActivity: vi.fn(),
    identity: { user_name: 'TestUser' },
    setActiveConversationId: vi.fn(),
    isHeroLogoOpen: false,
    isTextInputPopupOpen: textInputOpenState,
    setIsTextInputPopupOpen: mockSetIsTextInputPopupOpen,
    userProfileAvatar: null,
    isTaskExecuting: false,
    setIsTaskExecuting: vi.fn(),
    agentStatus: 'idle',
    setAgentStatus: vi.fn(),
    liveSteps: [],
    setLiveSteps: vi.fn(),
  }),
}))

let isListeningState = false
let isMutedState = false
let isSpeakingState = false
const mockStartListening = vi.fn(() => { isListeningState = true })
const mockStartContinuousListening = vi.fn(() => { isListeningState = true })
const mockStopListening = vi.fn(() => { isListeningState = false })
const mockStopSpeaking = vi.fn(() => { isSpeakingState = false })
const mockSetIsMuted = vi.fn((muted: boolean) => { isMutedState = muted })
const mockToggleMute = vi.fn(() => { isMutedState = !isMutedState })

vi.mock('../context/VoiceContext', () => ({
  useVoice: () => ({
    voiceState: isSpeakingState ? 'speaking' : isListeningState ? 'listening' : 'idle',
    isListening: isListeningState,
    isSpeaking: isSpeakingState,
    isUserSpeaking: false,
    interimTranscript: '',
    startListening: mockStartListening,
    startContinuousListening: mockStartContinuousListening,
    stopListening: mockStopListening,
    speakInstant: vi.fn(),
    speakAssistantResponse: vi.fn(),
    preloadAssistantAudio: vi.fn(),
    getNextTurnId: vi.fn(() => 1),
    stopSpeaking: mockStopSpeaking,
    setProcessing: vi.fn(),
    registerBargeInHandler: vi.fn(() => () => {}),
    registerTranscriptHandler: (handler: (text: string) => void) => {
      transcriptListeners.push(handler)
      return () => {
        transcriptListeners = transcriptListeners.filter((h) => h !== handler)
      }
    },
    isMuted: isMutedState,
    setIsMuted: mockSetIsMuted,
    toggleMute: mockToggleMute,
    autoListen: true,
  }),
}))

const mockRunComputerUseStream = vi.fn(() => Promise.resolve())

vi.mock('../services/api', () => ({
  api: {
    sendComputerUsePromptStream: vi.fn(() => Promise.resolve()),
    runComputerUseStream: (...args: any[]) => (mockRunComputerUseStream as any)(...args),
    getComputerUseStatus: vi.fn(() => Promise.resolve({ status: 'idle', is_busy: false })),
    stopComputerUse: vi.fn(() => Promise.resolve()),
    steerComputerUse: vi.fn(() => Promise.resolve()),
  },
}))

import { ConvoComputerUseAgentView } from '../features/computer_agent/ConvoComputerUseAgentView'

describe('ConvoComputerUseAgentView — Pure Voice-Only HUD + Bottom-Right Text Popup', () => {
  beforeEach(() => {
    messagesState = []
    transcriptListeners = []
    textInputOpenState = false
    isListeningState = false
    isMutedState = false
    isSpeakingState = false
    mockSetComputerUseMessages.mockClear()
    mockSetIsTextInputPopupOpen.mockClear()
    mockStartListening.mockClear()
    mockStartContinuousListening.mockClear()
    mockStopListening.mockClear()
    mockStopSpeaking.mockClear()
    mockSetIsMuted.mockClear()
    mockToggleMute.mockClear()
    mockRunComputerUseStream.mockClear()
    vi.clearAllMocks()
  })

  it('renders zero text conversation bubbles and dispatches voice speech exactly once', () => {
    const { queryByText, getByTestId } = render(<ConvoComputerUseAgentView />)

    expect(getByTestId('voice-only-hud')).toBeInTheDocument()

    act(() => {
      transcriptListeners.forEach((handler) => {
        handler('Chrome open pannu')
      })
    })

    // Zero text bubbles shown on screen in Voice-Only mode
    expect(queryByText('Chrome open pannu')).toBeNull()
    expect(mockRunComputerUseStream).toHaveBeenCalledTimes(1)
  })

  it('keeps bottom-right text input popup collapsed by default and opens on toggle click', () => {
    textInputOpenState = false
    const { getByTestId } = render(<ConvoComputerUseAgentView />)

    expect(document.querySelector('input[data-seyal-input="true"]')).toBeNull()
    const keyboardBtn = getByTestId('keyboard-fallback-toggle')
    expect(keyboardBtn).toBeInTheDocument()

    fireEvent.click(keyboardBtn)
    expect(mockSetIsTextInputPopupOpen).toHaveBeenCalledWith(true)
  })

  it('closes expanded bottom-right text input popup on Close button click and Escape keydown', () => {
    textInputOpenState = true
    const { getByTestId } = render(<ConvoComputerUseAgentView />)

    const inputEl = document.querySelector('input[data-seyal-input="true"]')
    expect(inputEl).not.toBeNull()

    fireEvent.click(getByTestId('close-text-input-btn'))
    expect(mockSetIsTextInputPopupOpen).toHaveBeenCalledWith(false)

    mockSetIsTextInputPopupOpen.mockClear()
    fireEvent.keyDown(inputEl as HTMLInputElement, { key: 'Escape' })
    expect(mockSetIsTextInputPopupOpen).toHaveBeenCalledWith(false)
  })

  it('toggles mic cleanly when muted/listening and immediately stops speech when speaking', () => {
    isMutedState = true
    isListeningState = false
    const { getByTestId, rerender } = render(<ConvoComputerUseAgentView />)

    fireEvent.click(getByTestId('voice-dock-mic-btn'))
    expect(mockSetIsMuted).toHaveBeenCalledWith(false)
    expect(mockStartContinuousListening).toHaveBeenCalledTimes(1)
    expect(isMutedState).toBe(false)
    expect(isListeningState).toBe(true)

    rerender(<ConvoComputerUseAgentView />)
    fireEvent.click(getByTestId('voice-dock-mic-btn'))
    expect(mockStopListening).toHaveBeenCalledTimes(1)
    expect(mockSetIsMuted).toHaveBeenCalledWith(true)

    isSpeakingState = true
    isListeningState = false
    isMutedState = false
    rerender(<ConvoComputerUseAgentView />)
    fireEvent.click(getByTestId('voice-dock-mic-btn'))
    expect(mockStopSpeaking).toHaveBeenCalled()
    expect(isSpeakingState).toBe(false)
  })

  it('renders Seyal AI tactical cockpit panels and dock without chat bubbles', () => {
    const { getByText, getByLabelText } = render(<ConvoComputerUseAgentView />)

    expect(getByText('Systems')).toBeInTheDocument()
    expect(getByText('Windows')).toBeInTheDocument()
    expect(getByText('Network')).toBeInTheDocument()
    expect(getByText('Tasks')).toBeInTheDocument()
    expect(getByText('Communications')).toBeInTheDocument()
    expect(getByText('Command')).toBeInTheDocument()
    expect(getByLabelText('Seyal AI tactical dock')).toBeInTheDocument()
  })

  it('keeps center HUD spotless and switches Face, Point Cloud, and Reactor via dock Look popover', () => {
    const { getByText, getByTestId, queryByText } = render(<ConvoComputerUseAgentView />)

    // Center HUD has zero cluttered toggle pills by default
    expect(queryByText('Holo Face')).toBeNull()
    expect(queryByText('Point Cloud')).toBeNull()
    expect(getByTestId('voice-dock-mic-btn')).toBeInTheDocument()

    // Open minimal Look popover from bottom dock
    fireEvent.click(getByTestId('dock-look-btn'))
    expect(getByText('Hologram')).toBeInTheDocument()
    expect(getByText('Point Cloud')).toBeInTheDocument()

    // Toggle to pure 3D Point Cloud mode
    fireEvent.click(getByText('Point Cloud'))

    // Switch to Reactor (hides Face Style controls, preserves mic trigger)
    fireEvent.click(getByText('Reactor'))
    expect(queryByText('Point Cloud')).toBeNull()
    expect(getByTestId('voice-dock-mic-btn')).toBeInTheDocument()

    // Switch back to Face cleanly
    fireEvent.click(getByText('Face'))
    expect(getByText('Point Cloud')).toBeInTheDocument()
  })
})
