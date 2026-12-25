import { useEffect, useState } from 'react'

import {
  Bell,
  Send,
  Search,
  RefreshCw,
  ChevronLeft,
  ChevronRight,
} from 'lucide-react'

import { apiRequest, ApiError } from '../../api/client'
import type { StaffUser } from '../../api/staffAuth'

import './MonitoringWorkspace.css'
import './AlertWorkspace.css'

const BASE = '/api/monitoring/internal/'
const LIMIT = 20

type Company = {
  id: number
  company_code: string
  name: string
}

type CompanyPage = {
  count: number
  next: string | null
  previous: string | null
  results: Company[]
}

type RecordRow = Record<string, unknown>

type ReportPage = {
  count: number
  results: RecordRow[]
}

type Load<T> = {
  key: string
  data?: T
  error?: string
}

function errorMessage(error: unknown) {
  return error instanceof ApiError
    ? `Unable to load records (HTTP ${error.status}).`
    : 'Unable to connect to the backend.'
}

function display(value: unknown) {
  if (value === null || value === undefined || value === '') {
    return '—'
  }

  return String(value)
}

function dateTime(value: unknown) {
  if (!value) return '—'

  const date = new Date(String(value))

  return Number.isNaN(date.getTime())
    ? String(value)
    : date.toLocaleString()
}

function Status({ value }: { value: unknown }) {
  const status = display(value)

  return (
    <span className={`mon-status mon-${status.toLowerCase()}`}>
      {status.replaceAll('_', ' ')}
    </span>
  )
}

export default function AlertWorkspace({
  role,
  refreshKey = 0,
}: {
  role: StaffUser['role']
  refreshKey?: number
}) {
  const canViewDeliveries =
    role === 'OWNER' || role === 'MANAGER'

  const [tab, setTab] = useState<'alerts' | 'deliveries'>('alerts')

  const mode = canViewDeliveries ? tab : 'alerts'

  const [search, setSearch] = useState('')
  const [query, setQuery] = useState('')
  const [companyPage, setCompanyPage] = useState(1)
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [offset, setOffset] = useState(0)
  const [revision, setRevision] = useState(0)

  const [companies, setCompanies] =
    useState<Load<CompanyPage> | null>(null)

  const [records, setRecords] =
    useState<Load<ReportPage> | null>(null)

  const companyKey =
    `${query}:${companyPage}:${refreshKey}:${revision}`

  const companyResult =
    companies?.key === companyKey ? companies : null

  const companyList = companyResult?.data?.results ?? []

  const company =
    companyList.find(item => item.id === selectedId)
    ?? companyList[0]

  const companyId = company?.id

  const reportKey =
    `${companyId}:${mode}:${offset}:${refreshKey}:${revision}`

  const reportResult =
    records?.key === reportKey ? records : null

  const page = reportResult?.data

  useEffect(() => {
    const controller = new AbortController()

    apiRequest<CompanyPage>(
      `/internal/companies/?page=${companyPage}&page_size=25&search=${encodeURIComponent(query)}`,
      { signal: controller.signal },
    )
      .then(data => {
        if (!controller.signal.aborted) {
          setCompanies({ key: companyKey, data })
        }
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setCompanies({
            key: companyKey,
            error: errorMessage(error),
          })
        }
      })

    return () => controller.abort()
  }, [companyKey, companyPage, query])

  useEffect(() => {
    if (!companyId) return

    const controller = new AbortController()

    apiRequest<ReportPage>(
      `${BASE}companies/${companyId}/${mode}/?limit=${LIMIT}&offset=${offset}`,
      { signal: controller.signal },
    )
      .then(data => {
        if (!controller.signal.aborted) {
          setRecords({ key: reportKey, data })
        }
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setRecords({
            key: reportKey,
            error: errorMessage(error),
          })
        }
      })

    return () => controller.abort()
  }, [companyId, mode, offset, reportKey])

  function selectTab(next: 'alerts' | 'deliveries') {
    if (next === 'deliveries' && !canViewDeliveries) return

    setTab(next)
    setOffset(0)
  }

  return (
    <div className="mon-workspace">

      <div className="mon-heading">
        <h2>Company alerts</h2>

        <button
          type="button"
          className="mon-button"
          onClick={() => setRevision(value => value + 1)}
        >
          <RefreshCw size={17} />
          Refresh
        </button>
      </div>

      <section className="mon-card">

        <h3>Select company</h3>

        <form
          className="aw-search"
          onSubmit={event => {
            event.preventDefault()
            setQuery(search)
            setCompanyPage(1)
            setSelectedId(null)
            setOffset(0)
          }}
        >
          <input
            value={search}
            onChange={event => setSearch(event.target.value)}
            placeholder="Search company name or code"
            aria-label="Search company"
          />

          <button className="mon-button" type="submit">
            <Search size={17} />
            Search
          </button>
        </form>

        {companyResult?.error ? (
          <div className="mon-error">
            {companyResult.error}
          </div>
        ) : !companyResult ? (
          <p className="mon-muted">Loading companies...</p>
        ) : companyList.length === 0 ? (
          <p className="mon-muted">No companies found.</p>
        ) : (
          <>
            <select
              className="aw-select"
              aria-label="Select company"
              value={companyId ?? ''}
              onChange={event => {
                setSelectedId(Number(event.target.value))
                setOffset(0)
              }}
            >
              {companyList.map(item => (
                <option key={item.id} value={item.id}>
                  {item.company_code} — {item.name}
                </option>
              ))}
            </select>

            <div className="mon-pagination">
              <button
                type="button"
                className="mon-button"
                disabled={!companyResult.data?.previous}
                onClick={() => {
                  setCompanyPage(value => value - 1)
                  setSelectedId(null)
                  setOffset(0)
                }}
              >
                <ChevronLeft size={16} />
                Previous
              </button>

              <span>Company page {companyPage}</span>

              <button
                type="button"
                className="mon-button"
                disabled={!companyResult.data?.next}
                onClick={() => {
                  setCompanyPage(value => value + 1)
                  setSelectedId(null)
                  setOffset(0)
                }}
              >
                Next
                <ChevronRight size={16} />
              </button>
            </div>
          </>
        )}

      </section>

      {company && (
        <section className="mon-card">

          <div className="mon-tabs">
            <button
              type="button"
              className={mode === 'alerts' ? 'active' : ''}
              aria-pressed={mode === 'alerts'}
              onClick={() => selectTab('alerts')}
            >
              <Bell size={18} />
              Company alerts
            </button>

            {canViewDeliveries && (
              <button
                type="button"
                className={mode === 'deliveries' ? 'active' : ''}
                aria-pressed={mode === 'deliveries'}
                onClick={() => selectTab('deliveries')}
              >
                <Send size={18} />
                Notification delivery
              </button>
            )}
          </div>

          <div className="mon-heading">
            <h3>{company.name}</h3>

            {page && (
              <span className="mon-muted">
                {page.count} records
              </span>
            )}
          </div>

          {mode === 'deliveries' && (
            <p className="mon-info">
              Mock delivery records do not establish actual
              external WhatsApp or email delivery.
            </p>
          )}

          {!reportResult ? (
            <p className="mon-empty">Loading records...</p>
          ) : reportResult.error ? (
            <p className="mon-error">{reportResult.error}</p>
          ) : page?.results.length === 0 ? (
            <div className="mon-empty">
              <Bell size={32} />
              <h3>
                {mode === 'alerts'
                  ? 'No company alerts'
                  : 'No notification deliveries'}
              </h3>

              <p>
                {mode === 'alerts'
                  ? 'No alerts have been recorded for this company.'
                  : 'No delivery records have been created for this company.'}
              </p>
            </div>
          ) : page && mode === 'alerts' ? (
            <div className="mon-table-scroll aw-table">
              <table className="mon-table">
                <thead>
                  <tr>
                    <th>Alert</th>
                    <th>Property</th>
                    <th>Match ID</th>
                    <th>Status</th>
                    <th>Created</th>
                  </tr>
                </thead>

                <tbody>
                  {page.results.map(row => (
                    <tr key={display(row.id)}>
                      <td>
                        <strong>{display(row.title)}</strong>

                        <details className="aw-details">
                          <summary>View message</summary>
                          <p>{display(row.message)}</p>
                        </details>
                      </td>

                      <td>
                        {display(row.match__property__property_code)}
                      </td>

                      <td>{display(row.match_id)}</td>
                      <td><Status value={row.status} /></td>
                      <td>{dateTime(row.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : page ? (
            <div className="mon-table-scroll aw-table">
              <table className="mon-table">
                <thead>
                  <tr>
                    <th>Alert ID</th>
                    <th>Channel</th>
                    <th>Status</th>
                    <th>Attempts</th>
                    <th>Next retry</th>
                    <th>Recorded sent time</th>
                  </tr>
                </thead>

                <tbody>
                  {page.results.map(row => (
                    <tr key={display(row.id)}>
                      <td>{display(row.alert_id)}</td>
                      <td>{display(row.channel)}</td>
                      <td><Status value={row.status} /></td>

                      <td>
                        {display(row.attempt_count)}
                        {' / '}
                        {display(row.max_attempts)}
                      </td>

                      <td>{dateTime(row.next_retry_at)}</td>
                      <td>{dateTime(row.sent_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}

          {page && (
            <div className="mon-pagination">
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

              <span>Page {Math.floor(offset / LIMIT) + 1}</span>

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
          )}

        </section>
      )}

      <div className="mon-info">
        Absence of alerts does not establish legal clearance.
      </div>

    </div>
  )
}
