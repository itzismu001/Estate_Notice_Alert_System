import { useEffect, useState } from 'react'
import { Play } from 'lucide-react'
import { apiRequest, ApiError } from '../../api/client'

const ENDPOINT = '/internal/property-matches/run/'
type Choice = { id: number; label: string }
type Choices = { next: string | null; results: Choice[] }
type Outcome = {
  notice_id: number; status: string; reason: string
  match_id: number | null; match_level?: string | null; score?: number | null
}
type Result = { evaluated: number; created: number; results: Outcome[] }

function message(error: unknown) {
  if (error instanceof ApiError && error.data && typeof error.data === 'object') {
    return Object.values(error.data).map(value => String(value)).join(' ')
  }
  return error instanceof Error ? error.message : 'Request failed.'
}

function Picker({ label, kind, company, value, onChange, disabled }: {
  label: string; kind: string; company?: string; value: string
  onChange: (id: string) => void; disabled: boolean
}) {
  const [rows, setRows] = useState<Choice[]>([])
  const [page, setPage] = useState(1)
  const [more, setMore] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    const params = new URLSearchParams({
      kind, page: String(page), page_size: '100', search,
    })
    if (company) params.set('company_id', company)
    apiRequest<Choices>(ENDPOINT + '?' + params, { signal: controller.signal })
      .then(data => {
        if (controller.signal.aborted) return
        setRows(previous => page === 1 ? data.results : [...previous, ...data.results])
        setMore(Boolean(data.next))
        setError('')
      })
      .catch(error => {
        if (!controller.signal.aborted) setError(message(error))
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [kind, company, page, search, retry])

  return (
    <div className="mw-run-field">
      <label>
        Search {label.toLowerCase()}
        <input value={search} disabled={disabled} maxLength={200}
          onChange={event => {
            setSearch(event.target.value)
            setRows([])
            setPage(1)
            setMore(false)
            setError('')
            setLoading(true)
            onChange('')
          }} placeholder={kind === 'notices' ? 'Notice ID or title' : 'Name or code'} />
      </label>
      <label>
        {label}
        <select value={value} onChange={event => onChange(event.target.value)}
          disabled={disabled || loading || Boolean(error)} required>
          <option value="">{loading ? 'Loading…' : 'Select ' + label.toLowerCase()}</option>
          {rows.map(row => <option key={row.id} value={String(row.id)}>{row.label}</option>)}
        </select>
      </label>
      {!loading && !error && rows.length === 0 && <small>No eligible records found.</small>}
      {error && <div className="mw-error" role="alert">{error}
        <button type="button" disabled={disabled} onClick={() => {
          setLoading(true)
          setRetry(n => n + 1)
        }}>Retry</button>
      </div>}
      {more && <button type="button" className="mw-link" disabled={disabled || loading || Boolean(error)}
        onClick={() => { setLoading(true); setPage(n => n + 1) }}>Load more</button>}
    </div>
  )
}

export default function RunMatching({ onComplete, onInspect }: {
  onComplete: () => void; onInspect: (id: number) => void
}) {
  const [company, setCompany] = useState('')
  const [property, setProperty] = useState('')
  const [scope, setScope] = useState('selected')
  const [notice, setNotice] = useState('')
  const [date, setDate] = useState('')
  const [running, setRunning] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<Result | null>(null)
  const ready = Boolean(company && property && (scope === 'all' ||
    (scope === 'selected' && notice) || (scope === 'date' && date)))

  async function run() {
    if (!ready || running) return
    setRunning(true)
    setError('')
    setResult(null)
    try {
      const data = await apiRequest<Result>(ENDPOINT, {
        method: 'POST', body: JSON.stringify({
          company_id: Number(company), property_id: Number(property), scope,
          ...(scope === 'selected' ? { notice_id: Number(notice) } : {}),
          ...(scope === 'date' ? { publication_date: date } : {}),
        }),
      })
      setResult(data)
      onComplete()
    } catch (error) {
      setError(message(error))
    } finally {
      setRunning(false)
    }
  }

  return (
    <section className="mw-run-panel" aria-label="Manual matching">
      <h3>Run property matching</h3>
      <p>Evaluate existing approved notices. Only verified associations can produce reviewable matches. No emails are sent.</p>
      <form onSubmit={event => { event.preventDefault(); void run() }}>
        <div className="mw-run-grid">
          <Picker label="Company" kind="companies" value={company} disabled={running}
            onChange={id => { setCompany(id); setProperty('') }} />
          {company ? <Picker key={company} label="Property" kind="properties" company={company}
            value={property} disabled={running} onChange={setProperty} />
            : <p>Select a company to list its active properties.</p>}
          <div className="mw-run-field">
            <label>Matching scope
              <select value={scope} disabled={running} onChange={event => {
                setScope(event.target.value); setNotice(''); setDate('')
              }}>
                <option value="selected">Selected notice</option>
                <option value="date">Publication date</option>
                <option value="all">All approved notices (maximum 100)</option>
              </select>
            </label>
          </div>
          {scope === 'selected' && <Picker label="Notice" kind="notices" value={notice}
            disabled={running} onChange={setNotice} />}
          {scope === 'date' && <div className="mw-run-field">
            <label>Publication date<input type="date" value={date} required disabled={running}
              onChange={event => setDate(event.target.value)} /></label>
          </div>}
        </div>
        <div className="mw-actions">
          <button type="submit" className="mw-primary" disabled={!ready || running}>
            <Play size={16} /> {running ? 'Matching in progress…' : 'Start matching'}
          </button>
        </div>
      </form>
      {running && <p role="status">Evaluating notices. Please wait.</p>}
      {error && <div className="mw-error" role="alert">{error}</div>}
      {result && <>
        <div className="mw-success" role="status">
          Evaluated {result.evaluated} notices. Created {result.created} reviewable candidates. No automatic alerts.
        </div>
        <div className="eg-table-scroll">
          <table className="eg-table">
            <thead><tr><th>Notice</th><th>Outcome</th><th>Match</th><th>Reason</th><th>Action</th></tr></thead>
            <tbody>{result.results.map(row => <tr key={row.notice_id}>
              <td>#{row.notice_id}</td><td>{row.status.replaceAll('_', ' ')}</td>
              <td>{row.match_level ? row.match_level + ' · ' + row.score + '%' : '—'}</td>
              <td>{row.reason}</td><td>{row.match_id !== null &&
                <button type="button" className="mw-link" onClick={() => { if (row.match_id !== null) onInspect(row.match_id) }}>Inspect</button>}
              </td>
            </tr>)}</tbody>
          </table>
        </div>
      </>}
    </section>
  )
}
