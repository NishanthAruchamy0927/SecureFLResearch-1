import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import App from '../App'
import { ChatPage } from '../pages/ChatPage'
import { chatResponse, health, providerStatus, stubFetch } from './fixtures'

function send(text: string) {
  fireEvent.change(screen.getByLabelText('Message'), { target: { value: text } })
  fireEvent.click(screen.getByRole('button', { name: /send/i }))
}

describe('ChatPage', () => {
  it('sends a question, shows the cited answer, activity and the quoted evidence', async () => {
    const { fn, calls } = stubFetch((url) => {
      if (url === '/api/agent/chat') return { status: 200, body: chatResponse() }
      if (url.startsWith('/api/conversations/conv-abc/evidence')) {
        return { status: 200, body: { citation: 'K1.E2', kind: 'knowledge_passage', path: 'FINAL_RESULTS.csv', lines: [20, 24], truncated: false, heading: 'rows', text: 'multikrum,0.9068', source_sha256: 'a', current_sha256: 'a', unchanged: true, notice: 'Quoted from a project file.' } }
      }
      return undefined
    })
    vi.stubGlobal('fetch', fn)
    render(<ChatPage status={providerStatus()} />)
    send('Which aggregator is most robust?')
    expect(screen.getByText(/researching/)).toBeTruthy()
    await screen.findByRole('button', { name: 'K1.E2' })
    expect(screen.getByText(/contains unverified citations/)).toBeTruthy()
    expect(screen.getByText('compare_aggregation_algorithms')).toBeTruthy()
    expect(screen.getByText(/no tool returned in this conversation: K9.E9/)).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'K1.E2' }))
    expect(await screen.findByText('multikrum,0.9068')).toBeTruthy()
    expect(screen.getByText(/unchanged since the tool read it/)).toBeTruthy()

    // an unverified citation is explained, never fetched
    const before = calls.length
    fireEvent.click(screen.getByRole('button', { name: 'K9.E9' }))
    expect(screen.getByText(/cannot be checked/)).toBeTruthy()
    expect(calls.length).toBe(before)
  })

  it('continues the same conversation on follow-up questions', async () => {
    const { fn, calls } = stubFetch(() => ({ status: 200, body: chatResponse() }))
    vi.stubGlobal('fetch', fn)
    render(<ChatPage status={providerStatus()} />)
    send('first')
    await screen.findAllByRole('button', { name: 'K1.E2' })
    send('second')
    await waitFor(() => expect(calls.length).toBe(2))
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({ message: 'first' })
    expect(JSON.parse(String(calls[1].init?.body))).toEqual({ message: 'second', conversation_id: 'conv-abc' })
  })

  it('shows quota errors with a countdown and blocks retry until it ends', async () => {
    const { fn } = stubFetch(() => ({ status: 429, body: { error: { type: 'llm_credits_exhausted', message: 'The Gemini API quota or billing limit is exhausted (429).', retry_after: 90 } } }))
    vi.stubGlobal('fetch', fn)
    render(<ChatPage status={providerStatus()} />)
    send('hello')
    expect(await screen.findByText('Gemini quota used up')).toBeTruthy()
    expect(screen.getByText(/waiting 1 min/)).toBeTruthy()
    expect((screen.getByRole('button', { name: /retry/i }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('shows the patient-data rejection without retry', async () => {
    const { fn } = stubFetch(() => ({ status: 422, body: { error: { type: 'patient_data_rejected', message: 'The message looks like it contains a patient identifier.' } } }))
    vi.stubGlobal('fetch', fn)
    render(<ChatPage status={providerStatus()} />)
    send('MRN 1234567')
    expect(await screen.findByText(/possible patient identifier/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: /retry/i })).toBeNull()
  })

  it('disables chat when the agent is offline', () => {
    render(<ChatPage status={providerStatus({ mode: 'offline', reason: 'GEMINI_MODEL is not set' })} />)
    expect((screen.getByLabelText('Message') as HTMLTextAreaElement).disabled).toBe(true)
    expect(screen.getByText(/GEMINI_MODEL is not set/)).toBeTruthy()
  })
})

describe('App', () => {
  it('always shows the research-prototype banner and the model status', async () => {
    const { fn } = stubFetch((url) => {
      if (url === '/api/health') return { status: 200, body: health }
      if (url === '/api/provider/status') return { status: 200, body: providerStatus() }
      return undefined
    })
    vi.stubGlobal('fetch', fn)
    render(<App />)
    expect(screen.getByText(/Research prototype on MNIST – not a clinical system/)).toBeTruthy()
    expect(await screen.findByText(/Gemini online · gemini-test/)).toBeTruthy()
  })

  it('keeps the conversation when switching pages', async () => {
    const { fn } = stubFetch((url) => {
      if (url === '/api/health') return { status: 200, body: health }
      if (url === '/api/provider/status') return { status: 200, body: providerStatus() }
      if (url === '/api/agent/chat') return { status: 200, body: chatResponse() }
      if (url === '/api/tools') return { status: 200, body: { tools: [], auto_executable: [] } }
      return undefined
    })
    vi.stubGlobal('fetch', fn)
    render(<App />)
    await screen.findByText(/Gemini online/)
    send('keep me')
    await screen.findAllByRole('button', { name: 'K1.E2' })
    fireEvent.click(screen.getByRole('button', { name: 'Status' }))
    fireEvent.click(screen.getByRole('button', { name: 'Research chat' }))
    expect(screen.getAllByText('keep me').length).toBeGreaterThan(0)
  })
})
