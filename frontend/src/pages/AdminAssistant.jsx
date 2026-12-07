
import { useEffect, useRef, useState } from 'react'
import {
  Bot,
  Database,
  Maximize2,
  Minimize2,
  RefreshCw,
  Send,
  Sparkles,
  X,
} from 'lucide-react'
import api, { errorMessage } from '../lib/api'
import { t } from '../lib/i18n'

const WELCOME_MESSAGE =
  'Hi! Ask me anything about our programmes, field activities, villages, beneficiaries, targets, cases, events, or attendance. I answer using all database records across all programmes.'

function readableAnswer(value) {
  if (typeof value === 'string') return value.trim()

  // Handle LangChain content blocks if the API returns them directly.
  if (Array.isArray(value)) {
    return value
      .map((part) => {
        if (typeof part === 'string') return part
        if (part && typeof part.text === 'string') return part.text
        return ''
      })
      .filter(Boolean)
      .join('\n')
      .trim()
  }

  if (value && typeof value === 'object') {
    if (typeof value.answer === 'string') return readableAnswer(value.answer)
    if (typeof value.text === 'string') return value.text.trim()
  }

  return t('The assistant returned an unreadable response. Please try again.')
}

function cleanSources(sources) {
  if (!Array.isArray(sources)) return []
  const seen = new Set()

  return sources.filter((source) => {
    if (!source || typeof source.collection !== 'string') return false
    const key = `${source.collection}:${source.record_id || ''}`
    if (seen.has(key)) return false
    seen.add(key)
    return true
  })
}

export default function AdminAssistant() {
  const [open, setOpen] = useState(false)
  const [minimized, setMinimized] = useState(false)
  const [status, setStatus] = useState(null)
  const [showDatabase, setShowDatabase] = useState(false)
  const [question, setQuestion] = useState('')
  const [messages, setMessages] = useState([
    { role: 'assistant', content: t(WELCOME_MESSAGE) },
  ])
  const [busy, setBusy] = useState(false)
  const [reindexing, setReindexing] = useState(false)
  const [reindexProgress, setReindexProgress] = useState('')
  const [error, setError] = useState('')
  const bottomRef = useRef(null)
  const inputRef = useRef(null)
  const syncStopRef = useRef(false)
  const syncingRef = useRef(false)

  async function loadStatus() {
    try {
      const response = await api.get('/ai/status')
      setStatus(response.data)
      setError('')
      if (response.data?.is_reindexing) runSync(false) // carry on a sync that was left half-way
      return response.data
    } catch (err) {
      setError(errorMessage(err))
      return null
    }
  }

  useEffect(() => {
    loadStatus()
    return () => { syncStopRef.current = true }
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({
      behavior: 'smooth',
      block: 'end',
    })
  }, [messages, busy, open, showDatabase, reindexing])

  useEffect(() => {
    if (open && !minimized) {
      const timer = setTimeout(() => inputRef.current?.focus(), 80)
      return () => clearTimeout(timer)
    }
  }, [open, minimized])

  // The server syncs in short slices (so no request hits the time limit); keep calling until it is done.
  async function runSync(force) {
    if (syncingRef.current) return
    syncingRef.current = true
    syncStopRef.current = false
    setReindexing(true)
    setReindexProgress(force ? t('Rebuilding…') : t('Checking…'))
    setError('')
    let failures = 0
    let first = force
    try {
      while (!syncStopRef.current) {
        let data
        try {
          data = (await api.post(`/ai/reindex${first ? '?force=true' : ''}`)).data || {}
          first = false
          failures = 0
        } catch (err) {
          if (++failures >= 3) throw err // a slice can time out; the server saved its progress, so retry
          continue
        }
        if (data.total > 0) {
          const pct = Math.min(100, Math.round((data.progress / data.total) * 100))
          setReindexProgress(`${data.progress.toLocaleString()}/${data.total.toLocaleString()} (${pct}%)`)
        }
        if (data.done) {
          setMessages((previous) => [...previous, { role: 'assistant', content: data.message }])
          break
        }
        if (data.busy) await new Promise((r) => setTimeout(r, 3000))
      }
      await loadStatus()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      syncingRef.current = false
      setReindexing(false)
      setReindexProgress('')
    }
  }

  function handleReindex(force = false) {
    if (!reindexing) runSync(force)
  }

  async function handleSend(event, retryPrompt) {
    event?.preventDefault()

    const prompt = (retryPrompt ?? question).trim()
    if (!prompt || busy) return

    // On "Try again", drop the failed attempt (its question and the error reply) before resending.
    const base = retryPrompt ? messages.slice(0, -2) : messages
    const history = [
      ...base,
      { role: 'user', content: prompt },
    ]

    setMessages(history)
    if (!retryPrompt) setQuestion('')
    setBusy(true)
    setError('')

    try {
      const response = await api.post('/ai/chat', {
        question: prompt,
        history: history
          .slice(-7)
          .map(({ role, content }) => ({ role, content })),
      })

      const data = response.data || {}
      const answer = readableAnswer(data.answer)

      setMessages((previous) => [
        ...previous,
        {
          role: 'assistant',
          content: answer,
          sources: cleanSources(data.sources),
        },
      ])
    } catch (err) {
      const status = err?.response?.status
      const retryable = !err?.response || [429, 502, 503, 504].includes(status)
      setError('')
      setMessages((previous) => [
        ...previous,
        {
          role: 'assistant',
          content: errorMessage(err),
          failed: true,
          retryPrompt: retryable ? prompt : null,
        },
      ])
    } finally {
      setBusy(false)
    }
  }

  function closeAssistant() {
    setOpen(false)
    setMinimized(false)
    setShowDatabase(false)
    setQuestion('')
    setError('')
    setMessages([{ role: 'assistant', content: WELCOME_MESSAGE }])
  }

  function toggleAssistant() {
    if (minimized) {
      setMinimized(false)
      setOpen(true)
      return
    }

    if (open) {
      closeAssistant()
      return
    }

    setOpen(true)
    setMinimized(false)
  }

  return (
    <div className="fixed bottom-4 right-4 z-[80]">
      {open && !minimized && (
        <section
          role="dialog"
          aria-label={t('Ask AI')}
          className="mb-3 flex h-[min(620px,calc(100dvh-100px))] w-[min(410px,calc(100vw-24px))] flex-col overflow-hidden rounded-2xl border border-gray-200 bg-white shadow-2xl ring-1 ring-black/5 sm:h-[600px]"
        >
          <header className="flex shrink-0 items-center gap-3 bg-brand-700 px-4 py-3 text-white">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-white/15">
              <Bot className="h-5 w-5" />
            </div>

            <div className="min-w-0 flex-1">
              <div className="font-semibold">{t('Ask AI')}</div>
              <div className="text-xs text-white/75">
                {t('All programmes & database assistant')}
              </div>
            </div>

            <button
              type="button"
              onClick={() => {
                setShowDatabase((current) => !current)
                loadStatus()
              }}
              title={t('Open database and index details')}
              aria-label={t('Open database and index details')}
              aria-expanded={showDatabase}
              className={`rounded-lg p-2 hover:bg-white/15 ${
                showDatabase ? 'bg-white/20' : ''
              }`}
            >
              <Database className="h-4 w-4" />
            </button>

            <button
              type="button"
              onClick={() => setMinimized(true)}
              title={t('Minimize assistant')}
              aria-label={t('Minimize assistant')}
              className="rounded-lg p-2 hover:bg-white/15"
            >
              <Minimize2 className="h-4 w-4" />
            </button>

            <button
              type="button"
              onClick={closeAssistant}
              title={t('Close assistant and clear conversation')}
              aria-label={t('Close assistant')}
              className="rounded-lg p-2 hover:bg-white/15"
            >
              <X className="h-4 w-4" />
            </button>
          </header>

          {showDatabase && (
            <div className="shrink-0 border-b border-blue-100 bg-blue-50 px-4 py-3 text-xs text-blue-950">
              <div className="mb-2 flex items-center justify-between">
                <strong>{t('Knowledge database')}</strong>
                <button
                  type="button"
                  onClick={() => setShowDatabase(false)}
                  className="rounded px-2 py-1 hover:bg-blue-100"
                >
                  {t('Hide')}
                </button>
              </div>

              <div>
                {t('Indexed chunks:')}{' '}
                <strong>{status?.indexed_chunks ?? 'Unknown'}</strong>
              </div>
              <div>
                {t('Retrieval mode:')}{' '}
                <strong>{status?.retrieval_mode || 'Unknown'}</strong>
              </div>
              <div>
                {t('Chat model:')}{' '}
                <strong>{status?.model || 'Unknown'}</strong>
              </div>
              <div>
                {t('API configured:')}{' '}
                <strong>{status?.configured ? t('Yes') : t('No')}</strong>
              </div>

              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => handleReindex(false)}
                  disabled={reindexing || !status?.configured}
                  className="rounded border border-blue-300 bg-white px-2.5 py-1 font-semibold text-blue-900 shadow-sm hover:bg-blue-100 disabled:opacity-50"
                  title={t('Check database for newly added or modified data')}
                >
                  {reindexing ? t('Syncing…') : t('Sync New Data')}
                </button>

                <button
                  type="button"
                  onClick={() => {
                    if (window.confirm(t('Do you want to force a full re-index of all records?'))) {
                      handleReindex(true)
                    }
                  }}
                  disabled={reindexing || !status?.configured}
                  className="rounded border border-gray-300 bg-white px-2 py-1 text-gray-700 hover:bg-gray-100 disabled:opacity-50"
                  title={t('Force a complete rebuild from scratch')}
                >
                  {t('Full Rebuild')}
                </button>

                <button
                  type="button"
                  onClick={loadStatus}
                  className="rounded border border-blue-200 bg-white px-2 py-1 text-blue-800 hover:bg-blue-100"
                >
                  {t('Refresh')}
                </button>
              </div>
            </div>
          )}

          <div className="flex shrink-0 items-center justify-between gap-2 border-b border-gray-100 bg-gray-50 px-4 py-2 text-[11px] text-gray-500">
            <span className="truncate">
              {reindexing ? (
                <span className="font-medium text-brand-700 animate-pulse">
                  ⚡ {reindexProgress ? `${t('Syncing:')} ${reindexProgress}` : t('Syncing database…')}
                </span>
              ) : status ? (
                `${status.indexed_chunks || 0} chunks · ${
                  status.configured ? t('Assistant ready') : t('AI not configured')
                } · ${status.retrieval_mode || 'unknown'} retrieval`
              ) : (
                t('Checking assistant status…')
              )}
            </span>

            <button
              type="button"
              onClick={() => handleReindex(false)}
              disabled={reindexing || !status?.configured}
              className="inline-flex shrink-0 items-center gap-1 rounded-md px-2 py-1 font-medium text-brand-700 hover:bg-brand-50 disabled:cursor-not-allowed disabled:opacity-50"
              title={t('Check database for newly added or modified data')}
            >
              <RefreshCw
                className={`h-3 w-3 ${reindexing ? 'animate-spin' : ''}`}
              />
              {reindexing ? (reindexProgress || t('Syncing…')) : t('Sync Data')}
            </button>
          </div>

          <div className="flex-1 space-y-3 overflow-y-auto bg-gray-50/70 p-3">
            {messages.map((message, index) => (
              <div
                key={`${index}-${message.role}`}
                className={`max-w-[92%] rounded-2xl px-3 py-2.5 text-sm leading-relaxed ${
                  message.role === 'user'
                    ? 'ml-auto rounded-br-md bg-brand-700 text-white'
                    : 'rounded-bl-md border border-gray-100 bg-white text-gray-800 shadow-sm'
                }`}
              >
                {message.role === 'assistant' && (
                  <div className="mb-1 flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-brand-700">
                    <Sparkles className="h-3 w-3" />
                    {t('Ask AI')}
                  </div>
                )}

                <div className={`whitespace-pre-wrap break-words ${message.failed ? 'text-red-800' : ''}`}>
                  {message.failed ? message.content : readableAnswer(message.content)}
                </div>

                {message.retryPrompt && index === messages.length - 1 && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleSend(null, message.retryPrompt)}
                    className="mt-2 inline-flex items-center gap-1 rounded-md border border-brand-200 px-2 py-1 text-xs font-medium text-brand-700 hover:bg-brand-50 disabled:opacity-50"
                  >
                    <RefreshCw className="h-3 w-3" /> {t('Try again')}
                  </button>
                )}

                {message.sources?.length > 0 && (
                  <div className="mt-2 border-t border-gray-100 pt-2 text-[10px] text-gray-500">
                    {t('Sources:')}{' '}
                    {[
                      ...new Set(message.sources.map((source) => source.collection)),
                    ].join(', ')}
                  </div>
                )}
              </div>
            ))}

            {busy && (
              <div className="w-fit rounded-xl border border-gray-100 bg-white px-3 py-2 text-xs text-gray-500 shadow-sm">
                <span className="mr-2 inline-block h-2 w-2 animate-pulse rounded-full bg-brand-600" />
                {t('Searching database records…')}
              </div>
            )}

            <div ref={bottomRef} />
          </div>

          {error && (
            <div
              role="alert"
              className="mx-3 mt-2 max-h-24 overflow-y-auto rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
            >
              {error}
            </div>
          )}

          <form
            onSubmit={handleSend}
            className="flex shrink-0 items-end gap-2 border-t border-gray-100 bg-white p-3"
          >
            <textarea
              ref={inputRef}
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey) {
                  event.preventDefault()
                  handleSend()
                }
              }}
              rows={1}
              maxLength={2000}
              placeholder={t('Ask about any programme or data…')}
              aria-label={t('Ask AI')}
              className="max-h-24 min-h-10 min-w-0 flex-1 resize-y rounded-xl border border-gray-200 px-3 py-2.5 text-sm outline-none focus:border-brand-500 focus:ring-2 focus:ring-brand-100"
            />

            <button
              type="submit"
              disabled={busy || !question.trim()}
              aria-label={t('Send message')}
              className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-700 text-white hover:bg-brand-800 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <Send className="h-4 w-4" />
            </button>
          </form>

          <div className="shrink-0 px-3 pb-2 text-center text-[10px] text-gray-400">
            {t('Verify important records against the source data.')}
          </div>
        </section>
      )}

      <button
        type="button"
        onClick={toggleAssistant}
        aria-label={
          minimized
            ? t('Restore Ask AI')
            : open
              ? t('Close Ask AI')
              : t('Open Ask AI')
        }
        aria-expanded={open && !minimized}
        className="ml-auto flex h-12 w-12 items-center justify-center gap-2 rounded-full bg-brand-700 text-white shadow-xl sm:h-14 sm:w-auto sm:px-4 transition hover:-translate-y-0.5 hover:bg-brand-800 focus:outline-none focus:ring-4 focus:ring-brand-200"
      >
        {minimized ? (
          <Maximize2 className="h-5 w-5" />
        ) : open ? (
          <X className="h-5 w-5" />
        ) : (
          <Bot className="h-6 w-6" />
        )}

        <span className="sr-only text-sm font-semibold sm:not-sr-only">
          {minimized
            ? t('Restore Ask AI')
            : open
              ? t('Close Ask AI')
              : t('Ask AI')}
        </span>
      </button>
    </div>
  )
}
