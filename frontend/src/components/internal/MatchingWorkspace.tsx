import { useEffect, useRef, useState } from 'react'
import {
  Search, RefreshCw, CheckCircle2,
  XCircle, MessageSquare, ArrowLeft,
  ChevronLeft, ChevronRight,
  GitCompareArrows,
} from 'lucide-react'

import { apiRequest, ApiError } from '../../api/client'
import type { StaffUser } from '../../api/staffAuth'

import RunMatching from './RunMatching'
import './MatchingWorkspace.css'

const BASE = '/internal/property-matches/'

type Row = Record<string, unknown>

type Page<T> = {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}

type Match = {
  id: number
  property_id: number
  property_code: string
  project_name: string
  company_name: string
  monitoring_status: string
  notice_id: number
  notice_title: string
  notice_type: string
  notice_status: string
  notice_confidence: string
  match_level: string
  match_score: number
  review_status: string
  updated_at: string
  created_at: string
}

type MatchDetail = Match & {
  match_summary: string
  matched_fields: unknown[]
  conflicting_fields: unknown[]
  missing_fields: unknown[]
  property: Row
  notice: {
    title: string
    summary: string
    notice_text: string
  }
}

type Inspection = {
  detail: MatchDetail
  evidence: Page<Row>
  history: Page<Row>
  noticePages: Page<Row>
}

type Decision =
  | 'CONFIRMED'
  | 'REJECTED'
  | 'NEEDS_INFORMATION'

type ReviewResult = {
  review_status: string
  alert_id: number | null
}

function display(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    const data = error.data

    if (typeof data === 'string') return data

    if (data && typeof data === 'object') {
      return Object.values(data as Row)
        .map(display)
        .join(' ')
    }

    return `Request failed (${error.status}).`
  }

  return error instanceof Error
    ? error.message
    : 'Unable to complete the request.'
}

function Status({ value }: { value: string }) {
  const label = value.replaceAll('_', ' ').toLowerCase()
  return (
    <span className={`mw-status mw-${value.toLowerCase()}`}>
      {label.charAt(0).toUpperCase() + label.slice(1)}
    </span>
  )
}

export default function MatchingWorkspace({
  role,
  refreshKey = 0,
}: {
  role: StaffUser['role']
  refreshKey?: number
}) {

  const canManage = role === 'OWNER' || role === 'MANAGER'

  const [showRun, setShowRun] = useState(false)
  const [records, setRecords] = useState<Page<Match> | null>(null)
  const [search, setSearch] = useState('')
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState('')
  const [level, setLevel] = useState('')
  const [page, setPage] = useState(1)
  const [revision, setRevision] = useState(0)
  const [loading, setLoading] = useState(true)
  const [listError, setListError] = useState('')

  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [inspection, setInspection] = useState<Inspection | null>(null)
  const [detailError, setDetailError] = useState('')
  const [remarks, setRemarks] = useState('')
  const [acknowledged, setAcknowledged] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')

  useEffect(() => {
    const controller = new AbortController()

    const params = new URLSearchParams({
      page: String(page),
      page_size: '20',
    })

    if (query) params.set('search', query)
    if (status) params.set('review_status', status)
    if (level) params.set('match_level', level)

    apiRequest<Page<Match>>(`${BASE}?${params}`, {
      signal: controller.signal,
    })
      .then(data => {
        setRecords(data)
        setListError('')
      })
      .catch(error => {
        if (!controller.signal.aborted) {
          setListError(errorMessage(error))
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })

    return () => controller.abort()
  }, [query, status, level, page, revision, refreshKey])

  useEffect(() => {
    if (selectedId === null) return

    const controller = new AbortController()

    async function loadInspection() {
      const endpoint = `${BASE}${selectedId}/`

      const detail = await apiRequest<MatchDetail>(
        endpoint,
        { signal: controller.signal },
      )

      const [evidence, history, noticePages] = await Promise.all([
        apiRequest<Page<Row>>(
          endpoint + 'evidence/?page_size=100',
          { signal: controller.signal },
        ),
        apiRequest<Page<Row>>(
          endpoint + 'history/?page_size=100',
          { signal: controller.signal },
        ),
        apiRequest<Page<Row>>(
          `/internal/notices/${detail.notice_id}/pages/?page_size=100`,
          { signal: controller.signal },
        ),
      ])

      setInspection({ detail, evidence, history, noticePages })
      setDetailError('')
    }

    void loadInspection().catch(error => {
      if (!controller.signal.aborted) {
        setDetailError(errorMessage(error))
      }
    })

    return () => controller.abort()
  }, [selectedId, revision, refreshKey])

  const workspace = useRef<HTMLElement>(null)
  const lastMatch = useRef<number | null>(null)

  useEffect(() => {
    if (selectedId !== null) {
      lastMatch.current = selectedId
      workspace.current?.querySelector<HTMLElement>('.mw-inspection h2')?.focus()
    } else if (lastMatch.current !== null) {
      const button = workspace.current?.querySelector<HTMLButtonElement>(
        `[data-match-id="${lastMatch.current}"]`
      )
      const target = button ?? workspace.current
      target?.focus()
      lastMatch.current = null
    }
  }, [selectedId])

  function closeInspection() {
    if (busy) return
    if ((remarks.trim() || acknowledged) &&
        !window.confirm('Discard this unfinished review?')) return
    setSelectedId(null)
    setInspection(null)
    setRemarks('')
    setAcknowledged(false)
  }

  function openMatch(id: number) {
    if (busy) return

    setInspection(null)
    setDetailError('')
    setRemarks('')
    setAcknowledged(false)
    setMessage('')

    if (id === selectedId) {
      setRevision(value => value + 1)
    }

    setSelectedId(id)
  }

  function reload() {
    setLoading(true)
    setInspection(null)
    setAcknowledged(false)
    setRevision(value => value + 1)
  }

  async function review(decision: Decision) {
    if (!inspection || busy || !canManage || !remarks.trim()) return

    if (
      decision === 'CONFIRMED' &&
      (
        !acknowledged ||
        inspection.detail.match_level === 'CONFLICT' ||
        inspection.evidence.results.length === 0 ||
        inspection.evidence.count !== inspection.evidence.results.length ||
        inspection.detail.notice_status !== 'APPROVED' ||
        inspection.detail.monitoring_status !== 'ACTIVE'
      )
    ) return

    setBusy(true)
    setDetailError('')
    setMessage('')

    try {
      const result = await apiRequest<ReviewResult>(
        `${BASE}${inspection.detail.id}/review/`,
        {
          method: 'POST',
          body: JSON.stringify({
            decision,
            expected_status: inspection.detail.review_status,
            remarks: remarks.trim(),
            confirm: acknowledged,
          }),
        },
      )

      setMessage(
        result.alert_id
          ? `Match confirmed. Company alert #${result.alert_id} created.`
          : `Review saved: ${result.review_status.replaceAll('_', ' ')}.`,
      )

      setRemarks('')
      setAcknowledged(false)
      reload()

    } catch (error) {
      setDetailError(errorMessage(error))
    } finally {
      setBusy(false)
    }
  }

  const detail = inspection?.detail

  const reviewable =
    canManage &&
    detail !== undefined &&
    ['PENDING_REVIEW', 'NEEDS_INFORMATION'].includes(detail.review_status)

  const eligibleForConfirmation =
    detail?.match_level !== 'CONFLICT' &&
    detail?.notice_status === 'APPROVED' &&
    detail?.monitoring_status === 'ACTIVE' &&
    inspection !== null &&
    inspection.evidence.results.length > 0 &&
    inspection.evidence.count === inspection.evidence.results.length

  return (
    <section className="mw-workspace" ref={workspace} tabIndex={-1} aria-label="Property matches">
      <div className="mw-card" hidden={selectedId !== null}>
        <div className="mw-heading">
          <h2>Match records</h2>
          {canManage && (
            <button type="button" className="mw-primary" aria-expanded={showRun} disabled={showRun} onClick={() => setShowRun(true)}>
              <GitCompareArrows size={17} /> Run matching
            </button>
          )}
          {!loading && !listError && records && (
            <span className="mw-count">{records.count} {records.count === 1 ? 'match' : 'matches'}</span>
          )}
        </div>

        {canManage && showRun && <RunMatching
          onComplete={() => {
            setSearch(''); setQuery(''); setLevel(''); setStatus(''); setPage(1); reload()
          }}
          onInspect={openMatch}
        />}

        <form
          className="mw-filters"
          onSubmit={event => {
            event.preventDefault()
            setLoading(true)
            setPage(1)
            setQuery(search.trim())
            setRevision(value => value + 1)
          }}
        >
          <input
            value={search}
            onChange={event => setSearch(event.target.value)}
            placeholder="Search property, company or notice"
            aria-label="Search matches"
          />

          <select
            value={status}
            aria-label="Review status"
            onChange={event => {
              setLoading(true)
              setPage(1)
              setStatus(event.target.value)
            }}
          >
            <option value="">All review statuses</option>
            <option value="PENDING_REVIEW">Pending review</option>
            <option value="CONFIRMED">Confirmed</option>
            <option value="REJECTED">Rejected</option>
            <option value="NEEDS_INFORMATION">Needs information</option>
          </select>

          <select
            value={level}
            aria-label="Match level"
            onChange={event => {
              setLoading(true)
              setPage(1)
              setLevel(event.target.value)
            }}
          >
            <option value="">All match levels</option>
            <option value="STRONG">Strong</option>
            <option value="POTENTIAL">Potential</option>
            <option value="CONFLICT">Conflict</option>
          </select>

          <button className="mw-primary" type="submit">
            <Search size={17} /> Search
          </button>
        </form>

        {listError && !loading ? (
          <div className="mw-error" role="alert">
            {listError}
            <button className="mw-link" onClick={reload}>Try again</button>
          </div>
        ) : loading ? (
          <div className="mw-empty">Loading property matches…</div>
        ) : !records?.results.length ? (
          <div className="mw-empty">
            <GitCompareArrows size={35} />
            <strong>No property matches found</strong>
            {query || status || level ? (
              <button className="mw-link" onClick={() => {
                setSearch('')
                setQuery('')
                setStatus('')
                setLevel('')
                setPage(1)
                setLoading(true)
                setRevision(value => value + 1)
              }}>Clear filters</button>
            ) : <span>Matches will appear here after monitoring finds candidates.</span>}
          </div>
        ) : (
          <div className="eg-table-scroll">
            <table className="eg-table">
              <thead>
                <tr>
                  <th>Property</th>
                  <th>Company</th>
                  <th>Notice</th>
                  <th>Match score</th>
                  <th>Review status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {records.results.map(item => (
                  <tr key={item.id}>
                    <td>
                      <strong>{item.property_code}</strong>
                      <small>{item.project_name}</small>
                    </td>
                    <td>{item.company_name}</td>
                    <td>{item.notice_title}</td>
                    <td>
                      <strong>{item.match_score}%</strong>
                      <div className="mw-score-track">
                        <div style={{
                          width: `${Math.min(100, item.match_score)}%`,
                        }} />
                      </div>
                      <Status value={item.match_level} />
                    </td>
                    <td><Status value={item.review_status} /></td>
                    <td>
                      <button
                        className="mw-link"
                        data-match-id={item.id}
                        aria-label={`Inspect ${item.property_code}, notice ${item.notice_id}`}
                        onClick={() => openMatch(item.id)}
                        disabled={busy}
                      >
                        Inspect
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="mw-pagination" hidden={Boolean(listError) || !(records?.next || records?.previous)}>
          <button
            className="mw-button"
            disabled={!records?.previous || loading}
            onClick={() => {
              setLoading(true)
              setPage(value => value - 1)
            }}
          >
            <ChevronLeft size={16} /> Previous
          </button>
          <span>Page {page}</span>
          <button
            className="mw-button"
            disabled={!records?.next || loading}
            onClick={() => {
              setLoading(true)
              setPage(value => value + 1)
            }}
          >
            Next <ChevronRight size={16} />
          </button>
        </div>
      </div>

      {selectedId !== null && (
        <div className="mw-card mw-inspection">
          <div className="mw-heading">
            <button className="mw-link" disabled={busy} onClick={closeInspection}>
              <ArrowLeft size={16} aria-hidden="true" /> Back to matches
            </button>
            <span className="mw-count">Match #{selectedId}</span>
          </div>
          <h2 tabIndex={-1}>{detail?.property_code || 'Match inspection'}</h2>
          {detail && <p className="mw-meta">{detail.company_name} · Notice #{detail.notice_id}</p>}

          {message && <div className="mw-success" role="status">{message}</div>}
          {detailError && (
            <div className="mw-error" role="alert">
              {detailError}
              <button className="mw-link" disabled={busy} onClick={() => {
                setDetailError('')
                reload()
              }}>
                <RefreshCw size={16} aria-hidden="true" /> Reload evidence
              </button>
            </div>
          )}

          {!inspection || !detail ? (
            !detailError && <div className="mw-empty">Loading evidence…</div>
          ) : (
            <>
              <div className="mw-stats">
                <div><span>Match score</span><strong>{detail.match_score}%</strong></div>
                <div><span>Match level</span><Status value={detail.match_level} /></div>
                <div><span>Review status</span><Status value={detail.review_status} /></div>
              </div>

              <div className="mw-section">
                <h3>Registered property</h3>

                <div className="mw-details">
                  {Object.entries({
                    'Property code': detail.property_code,
                    'Company': detail.company_name,
                    'Project': detail.project_name,
                    ...detail.property,
                    'Monitoring': detail.monitoring_status,
                  }).map(([key, value]) => (
                    <div key={key}>
                      <span>{key.replaceAll('_', ' ')}</span>
                      <strong>{display(value)}</strong>
                    </div>
                  ))}
                </div>
              </div>

              <div className="mw-section">
                <h3>Match summary</h3>
                <p>{detail.match_summary || 'No summary recorded.'}</p>
              </div>

              <div className="mw-section">
                <h3>Notice evidence</h3>

                <div className="mw-comparison">
                  <div className="mw-notice-image">
                    <h4>Original notice</h4>
                    {inspection.noticePages.results.length ? (
                      inspection.noticePages.results.map(row => (
                        <img
                          key={display(row.id)}
                          src={`/api/v1/internal/notices/${detail.notice_id}/pages/${row.id}/crop/`}
                          alt="Original extracted newspaper notice"
                        />
                      ))
                    ) : (
                      <p>No original notice image available.</p>
                    )}
                  </div>

                  <div className="mw-notice-text">
                    <h4>Extracted text</h4>
                    <strong>{detail.notice_title}</strong>
                    <p>{detail.notice.notice_text || 'No extracted text.'}</p>
                  </div>
                </div>
              </div>

              <div className="mw-section">
                <h3>Field comparison</h3>

                <div className="eg-table-scroll">
                  <table className="eg-table">
                    <thead>
                      <tr>
                        <th>Field</th>
                        <th>Registered value</th>
                        <th>Extracted value</th>
                        <th>Result</th>
                        <th>Explanation</th>
                      </tr>
                    </thead>
                    <tbody>
                      {inspection.evidence.results.map(row => (
                        <tr key={display(row.id)}>
                          <td>{display(row.field_name)}</td>
                          <td>{display(row.registered_value)}</td>
                          <td>{display(row.extracted_value)}</td>
                          <td><Status value={display(row.comparison_status)} /></td>
                          <td>{display(row.explanation)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {!inspection.evidence.results.length && (
                  <p>No comparison evidence recorded.</p>
                )}

                {inspection.evidence.next && (
                  <div className="mw-error">
                    Evidence exceeds the current inspection limit. Confirmation is disabled.
                  </div>
                )}
              </div>

              {reviewable && (
                <div className="mw-section">
                  <h3>Review decision</h3>

                  <label htmlFor="mw-remarks">Review remarks</label>
                  <textarea
                    id="mw-remarks"
                    value={remarks}
                    onChange={event => setRemarks(event.target.value)}
                    maxLength={2000}
                    placeholder="Record the reason for your decision"
                    disabled={busy}
                  />

                  <label className="mw-checkbox">
                    <input
                      type="checkbox"
                      checked={acknowledged}
                      onChange={event => setAcknowledged(event.target.checked)}
                      disabled={busy}
                    />
                    I have inspected the property and notice evidence.
                  </label>

                  {!eligibleForConfirmation && (
                    <p className="mw-warning">
                      Resolve conflicting information before confirmation. An approved notice, active property and comparison evidence are required.
                    </p>
                  )}

                  <div className="mw-actions">
                    <button
                      className="mw-danger"
                      disabled={busy || !remarks.trim()}
                      onClick={() => void review('REJECTED')}
                    >
                      <XCircle size={17} /> Reject match
                    </button>

                    <button
                      className="mw-button"
                      disabled={busy || !remarks.trim()}
                      onClick={() => void review('NEEDS_INFORMATION')}
                    >
                      <MessageSquare size={17} /> Needs information
                    </button>

                    <button
                      className="mw-primary"
                      disabled={
                        busy ||
                        !acknowledged ||
                        !remarks.trim() ||
                        !eligibleForConfirmation
                      }
                      onClick={() => void review('CONFIRMED')}
                    >
                      <CheckCircle2 size={17} /> Confirm match
                    </button>
                  </div>
                </div>
              )}

              <div className="mw-section">
                <h3>Verification history</h3>

                {inspection.history.results.length ? (
                  inspection.history.results.map(row => (
                    <div className="mw-history" key={display(row.id)}>
                      <strong>{display(row.administrator__username)}</strong>
                      <div className="mw-transition">
                        <Status value={display(row.previous_status)} />
                        <span aria-hidden="true">→</span>
                        <Status value={display(row.new_status)} />
                      </div>
                      <p>{display(row.remarks)}</p>
                    </div>
                  ))
                ) : (
                  <p>No review history yet.</p>
                )}

                {inspection.history.next && (
                  <p>Showing the latest 100 reviews.</p>
                )}
              </div>
            </>
          )}
        </div>
      )}
    </section>
  )
}
