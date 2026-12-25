import { useEffect, useState } from 'react'
import {
  Newspaper, Search, FileText, Check, X,
  RefreshCw, ChevronLeft, ChevronRight,
} from 'lucide-react'

import { apiRequest, ApiError } from '../../api/client'

import './CompanyWorkflow.css'
import ScheduleAssociations from './ScheduleAssociations'

import './NewspaperWorkspace.css'

const BASE = '/internal/'

type Row = Record<string, unknown>

type Page<T> = {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}

type NewspaperRecord = {
  id: number
  title: string
  publication_date: string
  document_type: string
  status: string
  page_count?: number
  notice_count?: number
  page_status_counts?: {
    processing_status: string
    total: number
  }[]
}

type NewspaperPage = {
  id: number
  page_number: number
  page_type: string
  processing_status: string
  extracted_text?: string
  ocr_text?: string
}

type Notice = {
  id: number
  title: string
  notice_type: string
  confidence: string
  status: string
  updated_at: string
  notice_text?: string
  summary?: string
}

type NoticePage = {
  id: number
  document_page__page_number: number
  page_sequence: number
  extracted_text: string
}

function display(value: unknown) {
  if (value === null || value === undefined || value === '') {
    return '—'
  }

  if (typeof value === 'object') {
    return JSON.stringify(value)
  }

  return String(value)
}

function errorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 409) {
      return 'Notice changed or was already reviewed. Reload the record.'
    }

    return typeof error.data === 'string'
      ? `Request failed (${error.status}).`
      : JSON.stringify(error.data)
  }

  return error instanceof Error
    ? error.message
    : 'Unable to load inspection data.'
}

async function allPages<T>(path: string): Promise<T[]> {
  const rows: T[] = []
  const separator = path.includes('?') ? '&' : '?'

  for (let page = 1; page <= 100; page++) {
    const result = await apiRequest<Page<T>>(
      `${path}${separator}page=${page}&page_size=100`
    )

    rows.push(...result.results)

    if (!result.next) return rows
  }

  throw new Error('Too many records. Narrow the inspection scope.')
}

function DataTable({
  rows,
  columns,
}: {
  rows: Row[]
  columns: [string, string][]
}) {
  if (!rows.length) {
    return <p className="nw-help">No records available.</p>
  }

  return (
    <div className="eg-table-scroll">
      <table className="eg-table">
        <thead>
          <tr>
            {columns.map(([key, label]) => (
              <th key={key}>{label}</th>
            ))}
          </tr>
        </thead>

        <tbody>
          {rows.map((row, index) => (
            <tr key={String(row.id ?? index)}>
              {columns.map(([key]) => (
                <td key={key}>{display(row[key])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function NoticeCrop({
  noticeId,
  pageId,
  onLoaded,
}: {
  noticeId: number
  pageId: number
  onLoaded: (loaded: boolean) => void
}) {
  const [failed, setFailed] = useState(false)

  return failed ? (
    <div className="nw-image-unavailable">
      Original notice crop is unavailable.
    </div>
  ) : (
    <img
      className="nw-crop"
      alt="Original property notice"
      src={`/api/v1/internal/notices/${noticeId}/pages/${pageId}/crop/`}
      loading="lazy"
      onLoad={() => onLoaded(true)}
      onError={() => {
        setFailed(true)
        onLoaded(false)
      }}
    />
  )
}

export default function NewspaperWorkspace({
  mode,
  canManage,
  refreshKey,
}: {
  mode: 'newspapers' | 'notices'
  canManage: boolean
  refreshKey: number
}) {
  const [records, setRecords] = useState<
    Page<NewspaperRecord | Notice> | null
  >(null)

  const [runs, setRuns] = useState<Row[]>([])
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')
  const [confidence, setConfidence] = useState('')
  const [publicationDate, setPublicationDate] = useState('')
  const [page, setPage] = useState(1)
  const [version, setVersion] = useState(0)

  const [document, setDocument] = useState<NewspaperRecord | null>(null)
  const [documentPages, setDocumentPages] = useState<NewspaperPage[]>([])
  const [currentPage, setCurrentPage] = useState<NewspaperPage | null>(null)
  const [jobs, setJobs] = useState<Row[]>([])
  const [documentNotices, setDocumentNotices] = useState<Notice[]>([])

  const [notice, setNotice] = useState<Notice | null>(null)
  const [noticePages, setNoticePages] = useState<NoticePage[]>([])
  const [entities, setEntities] = useState<Row[]>([])
  const [evidence, setEvidence] = useState<Row[]>([])
  const [history, setHistory] = useState<Row[]>([])
  const [loadedCrops, setLoadedCrops] = useState<number[]>([])
  const [imageVersion, setImageVersion] = useState(0)

  const [comments, setComments] = useState('')
  const [reviewConfirmed, setReviewConfirmed] = useState(false)

  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  useEffect(() => {
    let active = true

    const params = new URLSearchParams({
      page: String(page),
      page_size: '20',
    })

    if (search) params.set('search', search)
    if (status) params.set('status', status)

    if (mode === 'newspapers' && publicationDate) {
      params.set('publication_date', publicationDate)
    }

    if (mode === 'notices' && confidence) {
      params.set('confidence', confidence)
    }

    apiRequest<Page<NewspaperRecord | Notice>>(
      `${BASE}${mode}/?${params}`
    )
      .then(result => {
        if (active) setRecords(result)
      })
      .catch(error => {
        if (active) setError(errorMessage(error))
      })

    if (mode === 'newspapers') {
      apiRequest<Page<Row>>(
        `${BASE}collection-runs/?page_size=5`
      )
        .then(result => {
          if (active) setRuns(result.results)
        })
        .catch(error => {
          if (active) setError(errorMessage(error))
        })
    }

    return () => { active = false }

  }, [
    mode, search, status, confidence,
    publicationDate, page, refreshKey, version,
  ])

  async function run(task: () => Promise<void>) {
    setBusy(true)
    setError('')
    setMessage('')

    try {
      await task()
    } catch (error) {
      setError(errorMessage(error))
    } finally {
      setBusy(false)
    }
  }

  async function openDocument(id: number) {
    await run(async () => {
      const path = `${BASE}newspapers/${id}/`

      const [record, pages, processing, notices] = await Promise.all([
        apiRequest<NewspaperRecord>(path),
        allPages<NewspaperPage>(`${path}pages/`),
        allPages<Row>(`${path}jobs/`),
        allPages<Notice>(`${BASE}notices/?document_id=${id}`),
      ])

      setDocument(record)
      setDocumentPages(pages)
      setJobs(processing)
      setDocumentNotices(notices)
      setCurrentPage(null)
      setNotice(null)
    })
  }

  async function openPage(id: number) {
    if (!document) return

    await run(async () => {
      const record = await apiRequest<NewspaperPage>(
        `${BASE}newspapers/${document.id}/pages/${id}/`
      )

      setCurrentPage(record)
    })
  }

  async function loadNotice(id: number) {
    const path = `${BASE}notices/${id}/`

    const [record, pages, extracted, supporting, audit] =
      await Promise.all([
        apiRequest<Notice>(path),
        allPages<NoticePage>(`${path}pages/`),
        allPages<Row>(`${path}entities/`),
        allPages<Row>(`${path}evidence/`),
        allPages<Row>(`${path}history/`),
      ])

    setNotice(record)
    setNoticePages(pages)
    setEntities(extracted)
    setEvidence(supporting)
    setHistory(audit)
    setLoadedCrops([])
    setImageVersion(previous => previous + 1)
    setReviewConfirmed(false)
    setComments('')
  }

  async function openNotice(id: number) {
    await run(() => loadNotice(id))
  }

  const allCropsLoaded =
    noticePages.length > 0 &&
    noticePages.every(item => loadedCrops.includes(item.id))

  async function review(decision: 'APPROVED' | 'REJECTED') {
    if (!notice || !canManage) return

    if (!comments.trim()) {
      setError('Enter review comments.')
      return
    }

    if (
      decision === 'APPROVED' &&
      (!allCropsLoaded || !reviewConfirmed)
    ) {
      setError('Inspect all available original notice crops before approval.')
      return
    }

    if (!window.confirm(
      `Confirm notice ${decision.toLowerCase()}?`
    )) return

    await run(async () => {
      await apiRequest(
        `${BASE}notices/${notice.id}/review/`,
        {
          method: 'POST',
          body: JSON.stringify({
            new_status: decision,
            comments: comments.trim(),
            expected_updated_at: notice.updated_at,
          }),
        }
      )

      setDocumentNotices(previous =>
        previous.map(item =>
          item.id === notice.id
            ? { ...item, status: decision }
            : item
        )
      )

      setVersion(previous => previous + 1)

      await loadNotice(notice.id)

      setMessage(`Notice ${decision.toLowerCase()} successfully.`)
    })
  }

  function noticeTable(items: Notice[]) {
    return items.length === 0 ? (
      <p className="nw-help">No property notices detected.</p>
    ) : (
      <div className="eg-table-scroll">
        <table className="eg-table">
          <thead>
            <tr>
              <th>Notice</th>
              <th>Type</th>
              <th>Confidence</th>
              <th>Status</th>
              <th>Action</th>
            </tr>
          </thead>

          <tbody>
            {items.map(item => (
              <tr key={item.id}>
                <td><strong>{item.title}</strong></td>
                <td>{item.notice_type.replaceAll('_', ' ')}</td>
                <td>{item.confidence}</td>
                <td>
                  <span className={`cw-status ${item.status}`}>
                    {item.status}
                  </span>
                </td>
                <td>
                  <button
                    className="cw-link"
                    disabled={busy}
                    onClick={() => void openNotice(item.id)}
                  >
                    Inspect
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    )
  }

  const statusChoices = mode === 'newspapers'
    ? ['PENDING', 'DOWNLOADED', 'PROCESSING', 'COMPLETED', 'FAILED']
    : ['NEEDS_REVIEW', 'APPROVED', 'REJECTED']

  return (
    <section className="eg-panel nw-workspace">
      <div className="cw-body">
        <div className="cw-heading">
          <h2>
            {mode === 'newspapers'
              ? 'Collected newspapers'
              : 'Detected property notices'}
          </h2>

          <button
            className="cw-link"
            disabled={busy}
            onClick={() => setVersion(previous => previous + 1)}
          >
            <RefreshCw size={17} /> Refresh
          </button>
        </div>

        <div className="nw-filters">
          <form onSubmit={event => {
            event.preventDefault()
            setPage(1)
            setSearch(searchInput.trim())
          }}>
            <input
              aria-label="Search records"
              placeholder={mode === 'newspapers'
                ? 'Search newspapers'
                : 'Search notices by title or type'}
              value={searchInput}
              onChange={event => setSearchInput(event.target.value)}
            />

            <button className="eg-primary-action" type="submit">
              <Search size={17} /> Search
            </button>
          </form>

          <select
            aria-label="Filter by status"
            value={status}
            onChange={event => {
              setStatus(event.target.value)
              setPage(1)
            }}
          >
            <option value="">All statuses</option>
            {statusChoices.map(value => (
              <option key={value} value={value}>
                {value.replaceAll('_', ' ')}
              </option>
            ))}
          </select>

          {mode === 'newspapers' ? (
            <input
              aria-label="Publication date"
              type="date"
              value={publicationDate}
              onChange={event => {
                setPublicationDate(event.target.value)
                setPage(1)
              }}
            />
          ) : (
            <select
              aria-label="Notice confidence"
              value={confidence}
              onChange={event => {
                setConfidence(event.target.value)
                setPage(1)
              }}
            >
              <option value="">All confidence levels</option>
              <option>HIGH</option>
              <option>MEDIUM</option>
              <option>LOW</option>
            </select>
          )}
        </div>

        {error && (
          <div className="eg-error" role="alert">{error}</div>
        )}

        {message && (
          <div className="cw-success" role="status">{message}</div>
        )}

        {!records ? (
          <div className="eg-empty">Loading inspection records…</div>
        ) : records.count === 0 ? (
          <div className="nw-empty">
            {mode === 'newspapers'
              ? <Newspaper size={35} />
              : <FileText size={35} />}
            <h3>
              {mode === 'newspapers'
                ? 'No newspapers available'
                : 'No detected notices available'}
            </h3>
            <p>Records will appear after newspaper processing.</p>
          </div>
        ) : mode === 'notices' ? (
          noticeTable(records.results as Notice[])
        ) : (
          <div className="eg-table-scroll">
            <table className="eg-table">
              <thead>
                <tr>
                  <th>Newspaper</th>
                  <th>Publication date</th>
                  <th>Type</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>

              <tbody>
                {(records.results as NewspaperRecord[]).map(item => (
                  <tr key={item.id}>
                    <td><strong>{item.title}</strong></td>
                    <td>{item.publication_date}</td>
                    <td>{item.document_type}</td>
                    <td>
                      <span className={`cw-status ${item.status}`}>
                        {item.status}
                      </span>
                    </td>
                    <td>
                      <button
                        className="cw-link"
                        disabled={busy}
                        onClick={() => void openDocument(item.id)}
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

        {records && (
          <div className="eg-pagination">
            <button
              disabled={!records.previous}
              onClick={() => setPage(previous => previous - 1)}
            >
              <ChevronLeft size={18} /> Previous
            </button>

            <span>Page {page} · {records.count} records</span>

            <button
              disabled={!records.next}
              onClick={() => setPage(previous => previous + 1)}
            >
              Next <ChevronRight size={18} />
            </button>
          </div>
        )}
      </div>

      {mode === 'newspapers' && (
        <div className="cw-body">
          <h2>Recent collection runs</h2>

          <DataTable
            rows={runs}
            columns={[
              ['id', 'Run ID'],
              ['started_at', 'Started at'],
              ['status', 'Status'],
              ['total_documents', 'Documents'],
              ['successful_documents', 'Successful'],
              ['failed_documents', 'Failed'],
            ]}
          />
        </div>
      )}

      {document && mode === 'newspapers' && (
        <div className="cw-body">
          <div className="cw-heading">
            <h2>{document.title}</h2>

            <button
              className="cw-link"
              disabled={busy}
              onClick={() => {
                setDocument(null)
                setCurrentPage(null)
                setNotice(null)
              }}
            >
              <X size={18} />
            </button>
          </div>

          <div className="nw-summary">
            <div>
              <span>Publication date</span>
              <strong>{document.publication_date}</strong>
            </div>
            <div>
              <span>Processing status</span>
              <strong>{document.status}</strong>
            </div>
            <div>
              <span>Newspaper pages</span>
              <strong>{document.page_count}</strong>
            </div>
            <div>
              <span>Detected notices</span>
              <strong>{document.notice_count}</strong>
            </div>
          </div>

          <div className="nw-section">
            <h3>Page inspection</h3>

            <select
              aria-label="Select newspaper page"
              value={currentPage?.id ?? ''}
              disabled={busy}
              onChange={event => {
                if (event.target.value) {
                  void openPage(Number(event.target.value))
                } else {
                  setCurrentPage(null)
                }
              }}
            >
              <option value="">Select newspaper page</option>

              {documentPages.map(item => (
                <option key={item.id} value={item.id}>
                  Page {item.page_number} — {item.processing_status}
                </option>
              ))}
            </select>

            {currentPage && (
              <div className="nw-section">
                <h3>Page {currentPage.page_number}</h3>

                <details open>
                  <summary>OCR text</summary>
                  <pre>{currentPage.ocr_text || 'No OCR text available.'}</pre>
                </details>

                <details>
                  <summary>Directly extracted PDF text</summary>
                  <pre>{currentPage.extracted_text || 'No text available.'}</pre>
                </details>
              </div>
            )}
          </div>

          <div className="nw-section">
            <h3>Processing jobs</h3>

            <DataTable
              rows={jobs}
              columns={[
                ['id', 'Job ID'],
                ['job_type', 'Job type'],
                ['status', 'Status'],
                ['retry_count', 'Retries'],
                ['completed_at', 'Completed'],
              ]}
            />
          </div>

          <div className="nw-section">
            <h3>Detected property notices</h3>
            {noticeTable(documentNotices)}
          </div>
        </div>
      )}

      {notice && (
        <div className="cw-body">
          <div className="cw-heading">
            <h2>{notice.title}</h2>

            <button
              className="cw-link"
              disabled={busy}
              onClick={() => setNotice(null)}
            >
              <X size={18} />
            </button>
          </div>

          <div className="nw-summary">
            <div>
              <span>Notice type</span>
              <strong>{notice.notice_type.replaceAll('_', ' ')}</strong>
            </div>

            <div>
              <span>Confidence</span>
              <strong>{notice.confidence}</strong>
            </div>

            <div>
              <span>Review status</span>
              <strong>{notice.status}</strong>
            </div>
          </div>

          <div className="nw-section">
            <h3>Notice summary</h3>
            <p>{notice.summary || 'No summary recorded.'}</p>
          </div>

          <div className="nw-section">
            <h3>Original notice evidence</h3>

            {!noticePages.length && (
              <p className="nw-help">No linked notice pages available.</p>
            )}

            {noticePages.map(item => (
              <div className="nw-notice-grid" key={item.id}>
                <div>
                  <h3>Original image · Page {item.document_page__page_number}</h3>

                  <NoticeCrop
                    key={`${item.id}-${imageVersion}`}
                    noticeId={notice.id}
                    pageId={item.id}
                    onLoaded={loaded => {
                      setLoadedCrops(previous =>
                        loaded
                          ? [...new Set([...previous, item.id])]
                          : previous.filter(id => id !== item.id)
                      )
                    }}
                  />
                </div>

                <div>
                  <h3>Extracted notice text</h3>
                  <pre>{item.extracted_text || 'No extracted text.'}</pre>
                </div>
              </div>
            ))}

            <details>
              <summary>Complete notice text</summary>
              <pre>{notice.notice_text || 'No notice text available.'}</pre>
            </details>
          </div>

          <div className="nw-section">
            <h3>Extracted property entities</h3>

            <DataTable rows={entities} columns={[
              ['entity_type', 'Entity type'],
              ['value', 'Extracted value'],
              ['confidence', 'Confidence'],
              ['source_text', 'Source evidence'],
            ]} />
          </div>

          <div className="nw-section">
            <h3>Extraction evidence records</h3>

            <DataTable rows={evidence} columns={[
              ['id', 'Evidence ID'],
              ['language', 'Language'],
              ['decision', 'Decision'],
              ['notice_category', 'Category'],
              ['pipeline_version', 'Pipeline version'],
            ]} />
          </div>

          {canManage && notice.status === 'NEEDS_REVIEW' && (
            <div className="nw-section">
              <h3>Manager notice review</h3>

              {!allCropsLoaded && (
                <div className="cw-returned">
                  Approval requires the original notice crops
                  to be available in this workspace.
                </div>
              )}

              <label className="nw-confirm">
                <input
                  type="checkbox"
                  checked={reviewConfirmed}
                  disabled={busy || !allCropsLoaded}
                  onChange={event =>
                    setReviewConfirmed(event.target.checked)
                  }
                />

                I have compared the original notice images,
                extracted text and property entities.
              </label>

              <label className="cw-reason">
                Review comments
                <textarea
                  maxLength={5000}
                  value={comments}
                  onChange={event => setComments(event.target.value)}
                  placeholder="Record verification findings and reason for review"
                />
              </label>

              <div className="cw-actions">
                <button
                  className="cw-link"
                  disabled={busy}
                  onClick={() => void openNotice(notice.id)}
                >
                  Reload notice
                </button>

                <button
                  className="cw-reject"
                  disabled={busy || !comments.trim()}
                  onClick={() => void review('REJECTED')}
                >
                  <X size={17} /> Reject notice
                </button>

                <button
                  className="eg-primary-action"
                  disabled={
                    busy ||
                    !reviewConfirmed ||
                    !allCropsLoaded ||
                    !comments.trim()
                  }
                  onClick={() => void review('APPROVED')}
                >
                  <Check size={17} /> Approve notice
                </button>
              </div>
            </div>
          )}

          <ScheduleAssociations
            key={`${notice.id}-${notice.status}`}
            noticeId={notice.id}
          />

          <div className="nw-section">
            <h3>Notice review history</h3>

            <DataTable rows={history} columns={[
              ['action', 'Action'],
              ['previous_status', 'Previous status'],
              ['new_status', 'New status'],
              ['reviewed_by_id', 'Reviewer ID'],
              ['comments', 'Comments'],
              ['created_at', 'Reviewed at'],
            ]} />
          </div>
        </div>
      )}
    </section>
  )
}
