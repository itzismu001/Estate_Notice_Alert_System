import { useEffect, useState } from 'react'
import { Download, RefreshCw } from 'lucide-react'
import { apiRequest, ApiError } from '../../api/client'

type Run = {
  id: number
  status: string
  dispatch_status: string | null
  successful_documents: number
  failed_documents: number
  documents: { id: number; title: string; status: string }[]
}

type Edition = {
  name: string
  schedule_id: number | null
  provider: string | null
  publication_date: string | null
  can_collect: boolean
  reason: string
  run: Run | null
}

type Submission = {
  schedule_id: number
  name: string
  outcome: string
  run: Run | null
}

const ENDPOINT = '/internal/collect-extract/'

function selectionKey(row: Edition) {
  return `${row.schedule_id}:${row.publication_date}`
}

function describeError(error: unknown) {
  if (error instanceof ApiError) {
    return typeof error.data === 'string'
      ? `Collection request failed (${error.status}).`
      : JSON.stringify(error.data)
  }
  return error instanceof Error ? error.message : 'Collection request failed.'
}

function readable(value: string | null) {
  return value ? value.replaceAll('_', ' ').toLowerCase() : 'not submitted'
}

export default function CollectExtract({
  onChanged, onViewNewspapers,
}: {
  onChanged: () => void
  onViewNewspapers: () => void
}) {
  const [editions, setEditions] = useState<Edition[]>([])
  const [selected, setSelected] = useState<string[]>([])
  const [confirmed, setConfirmed] = useState(false)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [pollError, setPollError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [submissions, setSubmissions] = useState<Submission[]>([])

  useEffect(() => {
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout> | undefined

    async function load() {
      try {
        const data = await apiRequest<{ editions: Edition[] }>(ENDPOINT, {
          signal: controller.signal,
        })
        if (!controller.signal.aborted) {
          setEditions(data.editions)
          setPollError('')
        }
      } catch (err) {
        if (!controller.signal.aborted) setPollError(describeError(err))
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false)
          timer = setTimeout(() => void load(), 6000)
        }
      }
    }

    void load()
    return () => {
      controller.abort()
      if (timer !== undefined) clearTimeout(timer)
    }
  }, [refresh])

  const choices = editions.filter(row => row.can_collect && selected.includes(selectionKey(row)))
  const available = editions.filter(row => row.can_collect)
  const disabled = loading || saving || !!pollError
  const ready = !disabled && choices.length > 0 && choices.length === selected.length && confirmed

  async function submit() {
    if (!ready) return
    setSaving(true)
    setError('')
    setSubmissions([])
    try {
      const data = await apiRequest<{ results: Submission[] }>(ENDPOINT, {
        method: 'POST',
        body: JSON.stringify({
          selections: choices.map(row => ({
            schedule_id: row.schedule_id,
            publication_date: row.publication_date,
          })),
          confirm: confirmed,
        }),
      })
      setSubmissions(data.results)
      setSelected([])
      setConfirmed(false)
      setLoading(true)
      setRefresh(value => value + 1)
      onChanged()
    } catch (err) {
      setError(describeError(err))
      setConfirmed(false)
      setRefresh(value => value + 1)
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="cw-body nw-collect-panel" id="nw-collect-extract" aria-label="Collect and extract newspapers">
      <div className="nw-collect-head">
        <div>
          <h3>Collect and extract newspapers</h3>
          <p className="nw-help">Download today's selected editions and queue OCR and public-notice extraction. Only enabled, supported providers can be selected.</p>
        </div>
        <button type="button" className="cw-link" disabled={saving || loading}
          onClick={() => {
            setLoading(true)
            setSelected([])
            setConfirmed(false)
            setRefresh(value => value + 1)
          }}>
          <RefreshCw size={15} aria-hidden="true" /> Refresh status
        </button>
      </div>
      {error && <div className="eg-error" role="alert">{error}</div>}
      {pollError && <div className="eg-error" role="alert">Unable to refresh collection status. {pollError}</div>}
      {submissions.length > 0 && (
        <div className="nw-collect-results" role="status">
          <strong>Collection request results</strong>
          <ul>{submissions.map(row => (
            <li key={row.schedule_id}>{row.name}: {readable(row.outcome)}{row.run ? ` · Run #${row.run.id}` : ''}</li>
          ))}</ul>
        </div>
      )}
      {loading && !editions.length ? <p role="status">Loading collection sources…</p> : (
        <>
          {!available.length && !loading && !pollError && (
            <p className="nw-help">No new editions are ready to collect. Configure an approved provider and enabled schedule, or inspect today's existing runs.</p>
          )}
          <div className="nw-collect-editions">
            {editions.map(row => {
              const key = selectionKey(row)
              return (
                <article className="nw-collect-edition" key={row.name}>
                  <label className="nw-collect-choice">
                    <input type="checkbox" checked={selected.includes(key)}
                      disabled={disabled || !row.can_collect}
                      onChange={event => {
                        const checked = event.target.checked
                        setSelected(old => checked ? [...old, key] : old.filter(value => value !== key))
                        setConfirmed(false)
                      }} />
                    <span><strong>{row.name}</strong>
                      <small>{row.publication_date || 'No edition date'}{row.provider ? ` · ${readable(row.provider)}` : ''}</small>
                    </span>
                  </label>
                  {row.run ? (
                    <div className="nw-collect-progress">
                      <div className="nw-collect-progress-line">
                        <span>Collection #{row.run.id}</span>
                        <span className="nw-badge" data-state={row.run.status.toLowerCase()}>{readable(row.run.status)}</span>
                      </div>
                      <small>Dispatch: {readable(row.run.dispatch_status)}</small>
                      {row.run.documents.map(doc => (
                        <div className="nw-collect-progress-line" key={doc.id}>
                          <span>Extraction · Document #{doc.id}</span>
                          <span className="nw-badge" data-state={doc.status.toLowerCase()}>{readable(doc.status)}</span>
                        </div>
                      ))}
                      {!row.run.documents.length && <small>No document registered yet.</small>}
                    </div>
                  ) : <small>{row.can_collect ? 'Ready to collect' : row.reason}</small>}
                  {row.run && row.reason && <small>{row.reason}</small>}
                </article>
              )
            })}
          </div>
          <label className="nw-confirm">
            <input type="checkbox" checked={confirmed}
              disabled={disabled || !choices.length}
              onChange={event => setConfirmed(event.target.checked)} />
            Collect the selected editions and automatically extract notices. Manual approval is still required.
          </label>
          <div className="nw-collect-actions">
            <button type="button" className="eg-primary-action" disabled={!ready}
              onClick={() => void submit()}>
              <Download size={17} aria-hidden="true" /> {saving ? 'Submitting…' : 'Start collection and extraction'}
            </button>
            <button type="button" className="cw-link" onClick={onViewNewspapers}>View newspaper library</button>
          </div>
          <p className="nw-help">Status updates every six seconds. A running Celery worker is required for download and extraction.</p>
        </>
      )}
    </section>
  )
}
