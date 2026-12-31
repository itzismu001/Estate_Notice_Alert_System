import { useEffect, useState } from 'react'
import {
  Newspaper, Search, FileText, Check, X,
  RadioTower, CalendarClock, History, RefreshCw, ChevronLeft, ChevronRight, Download,
} from 'lucide-react'

import { apiRequest, ApiError } from '../../api/client'

import './CompanyWorkflow.css'
import ScheduleAssociations from './ScheduleAssociations'
import CandidateReview from './CandidateReview'
import SecondaryOCRPreview from './SecondaryOCRPreview'
import CollectExtract from './CollectExtract'

import './NewspaperWorkspace.css'
import { workspaceDate } from '../../pages/internal/workspacePreferences'
import type { Preferences } from '../../pages/internal/workspacePreferences'

const BASE = '/internal/'

type Row = Record<string, unknown>

type Page<T> = {
  count: number
  beat_configured?: boolean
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

function StatusBadge({ value }: { value: unknown }) {
  const status = display(value).replaceAll('_', ' ').toLowerCase()
  return (
    <span className="nw-badge" data-state={status}>
      {status.charAt(0).toUpperCase() + status.slice(1)}
    </span>
  )
}

function useWorkspacePage<T>(url: string, refreshKey: number, version: number) {
  const key = JSON.stringify([url, refreshKey, version])
  const [response, setResponse] = useState<{
    key: string
    data?: Page<T>
    failure?: string
  } | null>(null)

  useEffect(() => {
    let active = true
    apiRequest<Page<T>>(url)
      .then(data => {
        if (active) setResponse({ key, data })
      })
      .catch(reason => {
        if (active) setResponse({ key, failure: errorMessage(reason) || 'Unable to load records.' })
      })
    return () => { active = false }
  }, [url, key])

  return response?.key === key ? response : null
}

function PageControls({ data, page, onPage, unit }: {
  data: Page<unknown>
  page: number
  onPage: (page: number) => void
  unit: string
}) {
  const total = data.count + ' ' + unit + (data.count === 1 ? '' : 's')
  if (!data.previous && !data.next) {
    return <p className="nw-count" role="status">{total}</p>
  }

  return (
    <div className="eg-pagination">
      <button disabled={!data.previous} onClick={() => onPage(page - 1)}>
        <ChevronLeft size={18} /> Previous
      </button>
      <span role="status">Page {page} · {total}</span>
      <button disabled={!data.next} onClick={() => onPage(page + 1)}>
        Next <ChevronRight size={18} />
      </button>
    </div>
  )
}

function CollectionHistory({ refreshKey, version, page, onPage, preferences }: {
  preferences: Preferences
  refreshKey: number
  version: number
  page: number
  onPage: (page: number) => void
}) {
  const result = useWorkspacePage<Row>(
    BASE + 'collection-runs/?page_size=20&page=' + page, refreshKey, version
  )
  const data = result?.data

  return (
    <div className="cw-body nw-history">
      <p className="nw-help">
        Each run is an attempt to collect newspapers. A run can fail before it collects any files.
      </p>
      {result?.failure ? (
        <div className="eg-error" role="alert">{result.failure}</div>
      ) : !data ? (
        <p role="status">Loading collection history…</p>
      ) : !data.results.length ? (
        <p role="status">No collection runs recorded.</p>
      ) : (
        <>
          <div className="eg-table-scroll">
            <table className="eg-table" aria-label="Collection history">
              <thead><tr>
                <th>Run</th><th>Started ({preferences.zone === 'UTC' ? 'UTC' : preferences.zone === 'Asia/Singapore' ? 'SGT' : 'IST'})</th><th>Run status</th>
                <th>Files collected</th><th>Successful files</th><th>File failures</th>
              </tr></thead>
              <tbody>
                {data.results.map(row => (
                  <tr key={String(row.id)}>
                    <td>#{display(row.id)}</td>
                    <td>{workspaceDate(row.started_at, preferences, true)}</td>
                    <td><StatusBadge value={row.status} /></td>
                    <td>{display(row.total_documents)}</td>
                    <td>{display(row.successful_documents)}</td>
                    <td>{display(row.failed_documents)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <PageControls data={data} page={page} onPage={onPage} unit="run" />
        </>
      )}
      {page > 1 && (result?.failure || (data && !data.results.length)) && (
        <button className="cw-link" onClick={() => onPage(1)}>Back to first page</button>
      )}
    </div>
  )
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

type CatalogKind = 'sources' | 'schedules'

function CollectionCatalog({ kind, refreshKey, version }: {
  kind: CatalogKind
  refreshKey: number
  version: number
}) {
  const [page, setPage] = useState(1)
  const schedules = kind === 'schedules'
  const path = schedules ? 'collection-schedules/' : 'newspaper-sources/'
  const result = useWorkspacePage<Row>(BASE + path + '?page=' + page, refreshKey, version)
  const data = result?.data
  if (result?.failure) return <div className="eg-error" role="alert">{result.failure}</div>
  if (!data) return <p className="eg-loading" role="status">Loading {kind}…</p>
  const rows = data.results.map(row => schedules ? {
    id: row.id, source: row.source__name, provider: row.provider,
    time: String(row.collection_time).slice(0, 5), zone: row.timezone,
    state: !row.is_enabled ? 'Disabled' : row.source__is_active ? 'Enabled' : 'Source inactive',
  } : {
    id: row.id, name: row.name, region: row.region, language: row.language,
    state: row.is_active ? 'Active' : 'Inactive',
  })

  return (
    <div className="cw-body nw-history">
      <p className="nw-help">
        {schedules
          ? data.beat_configured
            ? 'The collection task is configured in Beat settings. Worker and scheduler health are unknown.'
            : 'The scheduled collection task is absent from Beat settings. Times are local to each source.'
          : 'An active source can be used for collection. Automatic downloads require a supported provider and schedule.'}
      </p>
      {rows.length ? (
        <DataTable rows={rows} columns={schedules
          ? [['source', 'Newspaper'], ['provider', 'Provider'], ['time', 'Time'], ['zone', 'Time zone'], ['state', 'Schedule']]
          : [['name', 'Newspaper'], ['region', 'Region'], ['language', 'Language'], ['state', 'Source status']]} />
      ) : (
        <div className="eg-empty" role="status">
          {schedules ? 'No collection schedules configured.' : 'No newspaper sources configured.'}
        </div>
      )}
      <PageControls data={data} page={page} onPage={setPage} unit={schedules ? 'schedule' : 'source'} />
    </div>
  )
}

export default function NewspaperWorkspace({
  isOwner = false,
  preferences,
  mode,
  canManage,
  refreshKey,
}: {
  preferences: Preferences
  isOwner?: boolean
  mode: 'newspapers' | 'notices'
  canManage: boolean
  refreshKey: number
}) {
  const [view, setView] = useState<'library' | 'history' | CatalogKind>('library')
  const currentView = mode === 'notices' || (view === 'schedules' && !isOwner) ? 'library' : view
  const showRuns = currentView === 'history'
  const [runPage, setRunPage] = useState(1)
  const [runVersion, setRunVersion] = useState(0)
  const [collectOpen, setCollectOpen] = useState(false)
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

  const params = new URLSearchParams({ page: String(page), page_size: '20' })
  if (search) params.set('search', search)
  if (status) params.set('status', status)
  if (mode === 'newspapers' && publicationDate) params.set('publication_date', publicationDate)
  if (mode === 'notices' && confidence) params.set('confidence', confidence)

  const library = useWorkspacePage<NewspaperRecord | Notice>(
    BASE + mode + '/?' + params.toString(), refreshKey, version
  )
  const records = library?.data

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

  function noticeLabel(value: string) {
    const text = value.replaceAll('_', ' ').toLowerCase()
    return text.charAt(0).toUpperCase() + text.slice(1)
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
                <td>
                  <strong>{item.title}</strong>
                  {mode === 'notices' && <small className="nr-reference">Notice #{item.id}</small>}
                </td>
                <td>{item.notice_type.replaceAll('_', ' ')}</td>
                <td>{item.confidence}</td>
                <td>
                  <span className={`cw-status ${item.status}`}>
                    {mode === 'notices' ? noticeLabel(item.status) : item.status}
                  </span>
                </td>
                <td>
                  <button
                    className="cw-link"
                    disabled={busy}
                    aria-label={`Inspect notice ${item.id}: ${item.title}`}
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
      <div className="nw-toolbar">
        {mode === 'newspapers' ? (
          <div className="nw-switch" role="group" aria-label="Newspaper views">
            <button type="button" aria-pressed={currentView === 'library'} disabled={busy}
              onClick={() => setView('library')}>
              <Newspaper size={18} aria-hidden="true" /> Newspaper library
            </button>
            <button type="button" aria-pressed={showRuns} disabled={busy}
              onClick={() => setView('history')}>
              <History size={18} aria-hidden="true" /> Collection history
            </button>
            <button type="button" aria-pressed={currentView === 'sources'} disabled={busy}
              onClick={() => setView('sources')}>
              <RadioTower size={18} aria-hidden="true" /> Sources
            </button>
            {isOwner && (
              <button type="button" aria-pressed={currentView === 'schedules'} disabled={busy}
                onClick={() => setView('schedules')}>
                <CalendarClock size={18} aria-hidden="true" /> Schedules
              </button>
            )}
          </div>
        ) : <h2>Notice directory</h2>}
        <div className="nw-toolbar-actions">
        {mode === 'newspapers' && (canManage || isOwner) && (
          <button type="button" className="nw-collect-toggle" disabled={busy}
            aria-expanded={collectOpen} aria-controls="nw-collect-extract"
            onClick={() => setCollectOpen(previous => !previous)}>
            <Download size={17} aria-hidden="true" /> Collect &amp; extract
          </button>
        )}
        <button type="button" className="nw-refresh" disabled={busy}
          onClick={() => {
            if (currentView !== 'library') setRunVersion(previous => previous + 1)
            else setVersion(previous => previous + 1)
          }}>
          <RefreshCw size={16} aria-hidden="true" /> Refresh
        </button>
        </div>
      </div>

      {mode === 'newspapers' && (canManage || isOwner) && collectOpen && (
        <CollectExtract
          onChanged={() => {
            setRunVersion(previous => previous + 1)
            setVersion(previous => previous + 1)
          }}
          onViewNewspapers={() => {
            setView('library')
            setVersion(previous => previous + 1)
            setCollectOpen(false)
          }}
        />
      )}

      {(currentView === 'sources' || currentView === 'schedules') && (
        <CollectionCatalog key={currentView} kind={currentView} refreshKey={refreshKey} version={runVersion} />
      )}
      {showRuns && (
        <CollectionHistory preferences={preferences} refreshKey={refreshKey} version={runVersion}
          page={runPage} onPage={setRunPage} />
      )}

      <div className="nw-library" hidden={currentView !== 'library'}>
      <div className="cw-body">
        <form className="nw-query" onSubmit={event => {
          event.preventDefault()
          setPage(1)
          setSearch(searchInput.trim())
        }}>
          <label>
            {mode === 'newspapers' ? 'Newspaper name' : 'Notice title or type'}
            <input type="search" placeholder={mode === 'newspapers' ? 'Search by name' : 'Search notices'}
              value={searchInput} onChange={event => setSearchInput(event.target.value)} />
          </label>
          <label>
            {mode === 'newspapers' ? 'Processing status' : 'Review status'}
            <select value={status} onChange={event => {
              setStatus(event.target.value)
              setPage(1)
            }}>
              <option value="">All statuses</option>
              {statusChoices.map(value => (
                <option key={value} value={value}>
                  {value.charAt(0) + value.slice(1).replaceAll('_', ' ').toLowerCase()}
                </option>
              ))}
            </select>
          </label>
          {mode === 'newspapers' ? (
            <label>
              Publication date
              <input type="date" value={publicationDate} onChange={event => {
                setPublicationDate(event.target.value)
                setPage(1)
              }} />
            </label>
          ) : (
            <label>
              Notice confidence
              <select value={confidence} onChange={event => {
                setConfidence(event.target.value)
                setPage(1)
              }}>
                <option value="">All confidence levels</option>
                <option value="HIGH">High</option>
                <option value="MEDIUM">Medium</option>
                <option value="LOW">Low</option>
              </select>
            </label>
          )}
          <button type="submit"><Search size={17} aria-hidden="true" /> Search</button>
        </form>

        {error && (
          <div className="eg-error" role="alert">{error}</div>
        )}

        {message && (
          <div className="cw-success" role="status">{message}</div>
        )}

        {library?.failure ? (
          <div className="eg-error" role="alert">
            {library.failure}
            {page > 1 && <button className="cw-link" onClick={() => setPage(1)}>Back to first page</button>}
          </div>
        ) : !records ? (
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
            <p>{search || status || confidence || publicationDate ? 'Try different filters.' : 'Records will appear after newspaper processing.'}</p>
          </div>
        ) : mode === 'notices' ? (
          noticeTable(records.results as Notice[])
        ) : (
          <div className="eg-table-scroll">
            <table className="eg-table">
              <thead>
                <tr>
                  <th>Newspaper</th>
                  <th>Published</th>
                  <th>Processing status</th>
                  <th>Action</th>
                </tr>
              </thead>

              <tbody>
                {(records.results as NewspaperRecord[]).map(item => (
                  <tr key={item.id}>
                    <td className="nw-title">
                      <strong>{item.title}</strong>
                      <small>{item.document_type}</small>
                    </td>
                    <td>{workspaceDate(item.publication_date, preferences)}</td>
                    <td><StatusBadge value={item.status} /></td>
                    <td>
                      <button
                        className="cw-link"
                        disabled={busy}
                        onClick={() => void openDocument(item.id)}
                      >
                        Inspect {item.document_type}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {records && records.count > 0 && (
          <PageControls data={records} page={page} onPage={setPage}
            unit={mode === 'newspapers' ? 'newspaper' : 'notice'} />
        )}
      </div>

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
              <strong>{workspaceDate(document.publication_date, preferences)}</strong>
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
        <div className="cw-body nr-inspection" key={notice.id}
          ref={node => { if (node && mode === 'notices' && !node.hasAttribute('data-opened')) {
            node.setAttribute('data-opened', 'true')
            node.querySelector('h2')?.focus()
          } }}>
          <div className="cw-heading">
            <h2 tabIndex={-1}>{notice.title}</h2>

            <button
              className="cw-link"
              disabled={busy}
              aria-label="Close notice inspection"
              onClick={() => setNotice(null)}
            >
              <X size={16} aria-hidden="true" /> {mode === 'notices' && 'Close'}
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
              <strong>{mode === 'notices' ? noticeLabel(notice.status) : notice.status}</strong>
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

          {(canManage || isOwner) && (
            <SecondaryOCRPreview
              key={`${notice.id}-${imageVersion}-secondary-ocr`}
              noticeId={notice.id}
              updatedAt={notice.updated_at}
              pages={noticePages}
              loadedCrops={loadedCrops}
              disabled={busy}
              onBusyChange={setBusy}
              onPreviewStarted={() => setReviewConfirmed(false)}
              canCorrect={(canManage || isOwner) && notice.status === 'NEEDS_REVIEW'}
              onCorrected={async () => {
                await loadNotice(notice.id)
                setMessage('Identifier corrected. Review the original evidence again before approval.')
              }}
            />
          )}

          {canManage && notice.status === 'NEEDS_REVIEW' && (
            <CandidateReview
              key={`${notice.id}-${imageVersion}`}
              noticeId={notice.id}
              sourceReady={allCropsLoaded}
              disabled={busy}
              onBusyChange={setBusy}
              onSaved={async () => {
                await loadNotice(notice.id)
                setMessage('Candidates saved. Notice and property association still require review.')
              }}
            />
          )}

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
              <h3>Review decision</h3>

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
            key={`${notice.id}-${notice.status}-${imageVersion}`}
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
      </div>
    </section>
  )
}
