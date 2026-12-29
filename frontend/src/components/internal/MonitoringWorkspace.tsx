import { useEffect, useState } from 'react'

import {
  Activity,
  FileCheck,
  MapPin,
  GitCompareArrows,
  RefreshCw,
  ChevronLeft,
  ChevronRight,
} from 'lucide-react'

import { apiRequest, ApiError } from '../../api/client'

import type { StaffUser } from '../../api/staffAuth'

import './MonitoringWorkspace.css'

const BASE = '/api/monitoring/internal/'
const LIMIT = 20

type Counts = Record<string, number>
type Row = Record<string, unknown>

type Summary = {
  monitoring: Counts
  results?: Counts
  coverage?: Counts
  match_reviews?: Counts
  alerts?: Counts
  alert_validation?: {
    configured_enabled: boolean
    initialized: boolean
    completed_cycles: number
    last_checked_at: string | null
    last_batch_status: string | null
    last_batch_checked: number
    last_batch_failed: number
  }
  disclaimer: string
}

type Page = {
  count: number
  limit: number
  offset: number
  results: Row[]
}

const sections = {
  runs: {
    label: 'Run history',
    endpoint: 'runs/',
    columns: [
      ['monitoring_date', 'Date'],
      ['schedule__name', 'Schedule'],
      ['status', 'Status'],
      ['completed_documents', 'Completed documents'],
      ['failed_documents', 'Failed documents'],
      ['processed_properties', 'Property checks'],
      ['total_candidates', 'Candidates'],
    ],
  },
  results: {
    label: 'Property results',
    endpoint: 'results/',
    columns: [
      ['property__property_code', 'Property'],
      ['monitoring_run_id', 'Run ID'],
      ['status', 'Status'],
      ['coverage_status', 'Coverage'],
      ['notices_checked', 'Notices checked'],
      ['candidate_count', 'Candidates'],
      ['processed_at', 'Processed at'],
    ],
  },
  schedules: {
    label: 'Schedules',
    endpoint: 'schedules/',
    columns: [
      ['name', 'Schedule'],
      ['monitoring_time', 'Scheduled time'],
      ['timezone', 'Timezone'],
      ['is_enabled', 'Configured status'],
      ['updated_at', 'Updated'],
    ],
  },
  pending: {
    label: 'Pending reviews',
    endpoint: 'pending-reviews/',
    columns: [
      ['property__property_code', 'Property'],
      ['property__company__name', 'Company'],
      ['notice_id', 'Notice ID'],
      ['match_score', 'Match score'],
      ['match_level', 'Match level'],
      ['review_status', 'Review status'],
    ],
  },
  reevaluations: {
    label: 'Reevaluations',
    endpoint: 'reevaluations/',
    columns: [
      ['monitoring_result__property__property_code', 'Property'],
      ['notice_id', 'Notice ID'],
      ['status', 'Status'],
      ['attempt_count', 'Attempts'],
      ['created_at', 'Created'],
      ['completed_at', 'Completed'],
    ],
  },
}

type Section = keyof typeof sections

type Result = {
  key: string
  summaryKey?: string
  summary?: Summary
  page?: Page
  error?: string
}

function number(value: number | undefined) {
  return value === undefined ? '—' : value.toLocaleString()
}

function format(key: string, value: unknown): string {
  if (value === null || value === undefined || value === '') {
    return '—'
  }

  if (typeof value === 'boolean') {
    return value ? 'Enabled' : 'Disabled'
  }

  if (key.endsWith('_at')) {
    const date = new Date(String(value))
    return Number.isNaN(date.getTime())
      ? String(value)
      : date.toLocaleString()
  }

  if (key === 'match_score') return `${value}%`

  return String(value).replaceAll('_', ' ')
}

function Status({ value }: { value: unknown }) {
  if (value === null || value === undefined || value === '') return <span className="mon-muted">—</span>

  const label = String(value)
  const readable = label.replaceAll('_', ' ').toLowerCase()

  return (
    <span className={`mon-status mon-${label.toLowerCase()}`}>
      {readable.charAt(0).toUpperCase() + readable.slice(1)}
    </span>
  )
}

function Breakdown({
  title,
  values,
}: {
  title: string
  values: Counts
}) {
  return (
    <div className="mon-card mon-breakdown">
      <h3>{title}</h3>

      {Object.keys(values).length === 0 ? (
        <p className="mon-muted">No records yet.</p>
      ) : (
        Object.entries(values).map(([status, count]) => (
          <div className="mon-count-row" key={status}>
            <Status value={status} />
            <strong>{number(count)}</strong>
          </div>
        ))
      )}
    </div>
  )
}

export default function MonitoringWorkspace({
  role,
  refreshKey = 0,
}: {
  role: StaffUser['role']
  refreshKey?: number
}) {
  const canViewSummary = role === 'OWNER' || role === 'MANAGER'

  const [section, setSection] = useState<Section>('runs')
  const [offset, setOffset] = useState(0)
  const [revision, setRevision] = useState(0)
  const [result, setResult] = useState<Result | null>(null)

  const config = sections[section]

  const requestKey =
    `${role}:${section}:${offset}:${revision}:${refreshKey}`

  const current = result?.key === requestKey ? result : null
  const summaryKey = `${role}:${revision}:${refreshKey}`
  const summary = result?.summaryKey === summaryKey ? result?.summary : undefined
  const page = current?.page
  const counts = summary?.monitoring

  useEffect(() => {
    const controller = new AbortController()
    const options = { signal: controller.signal }

    Promise.all([
      canViewSummary
        ? apiRequest<Summary>(`${BASE}summary/`, options)
        : apiRequest<Counts>(`${BASE}overview/`, options)
            .then(monitoring => ({
              monitoring,
              disclaimer: 'Absence of alerts does not establish legal clearance.',
            })),
      apiRequest<Page>(
        `${BASE}${sections[section].endpoint}?limit=${LIMIT}&offset=${offset}`,
        options,
      ),
    ])
      .then(([summaryData, pageData]) => {
        if (!controller.signal.aborted) {
          setResult({
            key: requestKey,
            summaryKey,
            summary: summaryData,
            page: pageData,
          })
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return

        setResult({
          key: requestKey,
          error: error instanceof ApiError
            ? `Unable to load monitoring data (HTTP ${error.status}).`
            : 'Unable to connect to the monitoring backend.',
        })
      })

    return () => controller.abort()
  }, [requestKey, summaryKey, section, offset, canViewSummary])

  const metrics = [
    {
      label: 'Monitoring runs',
      value: counts?.total_runs,
      icon: Activity,
      detail: counts?.completed_runs === undefined ? null : `${number(counts.completed_runs)} completed`,
    },
    {
      label: 'Documents processed',
      value: counts?.completed_documents,
      icon: FileCheck,
      detail: counts?.failed_documents === undefined ? null : `${number(counts.failed_documents)} failed`,
    },
    {
      label: 'Property checks',
      value: counts?.properties,
      icon: MapPin,
      detail: null,
    },
    {
      label: 'Matching candidates',
      value: counts?.candidates,
      icon: GitCompareArrows,
      detail: null,
    },
  ]

  function navigate(next: Section) {
    setSection(next)
    setOffset(0)
  }

  return (
    <div className="mon-workspace">

      <div className="mon-metrics" aria-label="Monitoring totals">
        {metrics.map(metric => (
          <div className="mon-card mon-metric" key={metric.label}>
            <div className="mon-metric-label">
              <metric.icon size={18} strokeWidth={1.5} aria-hidden="true" />
              <span>{metric.label}</span>
            </div>
            <strong>{number(metric.value)}</strong>
            {metric.detail && <small>{metric.detail}</small>}
          </div>
        ))}
      </div>

      {summary && (
        <>
          <div className="mon-card mon-run-status" aria-label="Monitoring runs by status">
            {[
              ['Running', counts?.running_runs],
              ['Pending', counts?.pending_runs],
              ['Completed', counts?.completed_runs],
              ['Partial', counts?.partial_runs],
              ['Failed', counts?.failed_runs],
            ].map(([label, value]) => (
              <div key={label}>
                <small><Status value={label} /></small>
                <strong>{number(value as number | undefined)}</strong>
              </div>
            ))}
          </div>

        </>
      )}

      <section className="mon-card mon-reports" aria-label="Monitoring reports">
        <div className="mon-tabs" role="group" aria-label="Report type">
          {(Object.keys(sections) as Section[]).map(key => (
            <button
              type="button"
              key={key}
              aria-pressed={section === key}
              className={section === key ? 'active' : ''}
              onClick={() => navigate(key)}
            >
              {sections[key].label}
            </button>
          ))}
        </div>

        {section === 'schedules' && (
          <p className="mon-info">
            These are stored schedule settings, not confirmation
            that the scheduler is running.
          </p>
        )}

        {section === 'pending' && (
          <p className="mon-info">
            Use Property Matches to inspect and review candidates.
          </p>
        )}

        {current?.error ? (
          <div className="mon-error" role="alert">
            <span>{current.error}</span>
            <button type="button" className="mon-button"
              onClick={() => setRevision(value => value + 1)}>
              <RefreshCw size={16} aria-hidden="true" /> Try again
            </button>
          </div>
        ) : !current ? (
          <p className="mon-empty" role="status">
            Loading {config.label.toLowerCase()}…
          </p>
        ) : page && page.results.length === 0 ? (
          <div className="mon-empty" role="status">
            <p>No {config.label.toLowerCase()} records.</p>
            {offset > 0 && <button type="button" className="mon-button"
              onClick={() => setOffset(0)}>Return to first page</button>}
          </div>
        ) : page ? (
          <>
            <div className="mon-table-scroll">
              <table className="mon-table" aria-label={config.label}>
                <thead>
                  <tr>
                    {config.columns.map(([key, label]) => (
                      <th key={key} scope="col">{label}</th>
                    ))}
                  </tr>
                </thead>

                <tbody>
                  {page.results.map((row, index) => (
                    <tr key={String(row.id ?? index)}>
                      {config.columns.map(([key]) => (
                        <td key={key}>
                          {key === 'status' ||
                          key === 'coverage_status' ||
                          key === 'review_status' ||
                          key === 'match_level' ? (
                            <Status value={row[key]} />
                          ) : (
                            format(key, row[key])
                          )}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="mon-pagination" hidden={page.count <= LIMIT && offset === 0}>
              <button
                type="button"
                className="mon-button"
                disabled={offset === 0}
                onClick={() =>
                  setOffset(value => Math.max(0, value - LIMIT))
                }
              >
                <ChevronLeft size={16} />
                Previous
              </button>

              <span>
                {offset + 1}–{Math.min(offset + page.results.length, page.count)}
                {' '}of {page.count}
              </span>

              <button
                type="button"
                className="mon-button"
                disabled={offset + LIMIT >= page.count}
                onClick={() => setOffset(value => value + LIMIT)}
              >
                Next
                <ChevronRight size={16} />
              </button>
            </div>
          </>
        ) : null}

      </section>

      {canViewSummary && summary && (
        <div className="mon-breakdowns" aria-label="Detailed monitoring summary">
          <Breakdown title="Monitoring coverage" values={summary.coverage ?? {}} />
          <Breakdown title="Property results" values={summary.results ?? {}} />
          <Breakdown title="Match review status" values={summary.match_reviews ?? {}} />
          <Breakdown title="Company alerts" values={summary.alerts ?? {}} />
        </div>
      )}

      {canViewSummary && summary?.alert_validation && (
        <div className="mon-card mon-breakdown">
          <h3>Alert validation health</h3>

          {[
            ['Automatic validation',
              summary.alert_validation.configured_enabled
                ? 'Configured enabled' : 'Disabled'],
            ['Completed scan cycles',
              summary.alert_validation.completed_cycles],
            ['Last validation',
              summary.alert_validation.last_checked_at
                ? format('checked_at', summary.alert_validation.last_checked_at)
                : 'Not yet executed'],
            ['Last batch status',
              summary.alert_validation.last_batch_status ?? 'Not available'],
            ['Alerts checked',
              summary.alert_validation.last_batch_checked],
            ['Validation failures',
              summary.alert_validation.last_batch_failed],
          ].map(([label, value]) => (
            <div className="mon-count-row" key={String(label)}>
              <span>{label}</span>
              <strong>{value}</strong>
            </div>
          ))}

          <p className="mon-muted">
            Configuration does not confirm that the background
            scheduler is running.
          </p>
        </div>
      )}

      <p className="mon-disclaimer">
        {summary?.disclaimer ?? 'Absence of alerts does not establish legal clearance.'}
      </p>

    </div>
  )
}
