import { useEffect, useState } from 'react'

import {
  Bell,
  Send,
  Mail,
  Search,
  RefreshCw,
  ChevronLeft,
  ChevronRight,
} from 'lucide-react'

import { apiRequest, ApiError } from '../../api/client'
import type { StaffUser } from '../../api/staffAuth'

import './MonitoringWorkspace.css'
import './AlertWorkspace.css'
import EmailDeliveryDetails from './EmailDeliveryDetails'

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
  if (status === '—') return <span className="mon-muted">—</span>
  const readable = status.replaceAll('_', ' ').toLowerCase()

  return (
    <span className={`mon-status mon-${status.toLowerCase()}`}>
      {readable.charAt(0).toUpperCase() + readable.slice(1)}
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

  const [tab, setTab] = useState<'alerts' | 'deliveries' | 'email'>('alerts')

  const mode = canViewDeliveries ? tab : 'alerts'
  const endpoint = mode === 'email' ? 'deliveries' : mode
  const channelFilter = mode === 'email' ? '&channel=EMAIL' : ''

  const [search, setSearch] = useState('')
  const [query, setQuery] = useState('')
  const [companyPage, setCompanyPage] = useState(1)
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [offset, setOffset] = useState(0)
  const [revision, setRevision] = useState(0)
  const [emailDetails, setEmailDetails] = useState<{
    companyId: number
    deliveryId?: number
  } | null>(null)

  const [companies, setCompanies] =
    useState<Load<CompanyPage> | null>(null)

  const [records, setRecords] =
    useState<Load<ReportPage> | null>(null)

  const companyKey =
    `${role}:${query}:${companyPage}:${refreshKey}:${revision}`

  const companyResult =
    companies?.key === companyKey ? companies : null

  const companyList = companyResult?.data?.results ?? []

  const company =
    companyList.find(item => item.id === selectedId)
    ?? companyList[0]

  const companyId = company?.id

  const reportKey =
    `${role}:${companyId}:${mode}:${offset}:${refreshKey}:${revision}`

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
      `${BASE}companies/${companyId}/${endpoint}/?limit=${LIMIT}&offset=${offset}${channelFilter}`,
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
  }, [companyId, endpoint, channelFilter, offset, reportKey])

  function selectTab(next: 'alerts' | 'deliveries' | 'email') {
    if (next !== 'alerts' && !canViewDeliveries) return

    setEmailDetails(null)
    setTab(next)
    setOffset(0)
  }

  return (
    <div className="mon-workspace aw-workspace">
      <section className="mon-card aw-company-panel" aria-label="Select company">
        <h3>Company</h3>

        <div className="aw-company-controls">
          <form
            className="aw-search"
            onSubmit={event => {
              event.preventDefault()
              setQuery(search.trim())
              setCompanyPage(1)
              setSelectedId(null)
              setOffset(0)
            }}
          >
            <input
              type="search"
              value={search}
              onChange={event => setSearch(event.target.value)}
              placeholder="Search company name or code"
              aria-label="Search company"
            />

            <button className="mon-button" type="submit">
              <Search size={16} strokeWidth={1.5} aria-hidden="true" />
              Search
            </button>
          </form>

          {companyResult?.error ? (
            <div className="mon-error" role="alert">
              <span>{companyResult.error}</span>
              <button type="button" className="mon-button"
                onClick={() => setRevision(value => value + 1)}>
                <RefreshCw size={16} aria-hidden="true" /> Try again
              </button>
            </div>
          ) : !companyResult ? (
            <p className="mon-muted" role="status">Loading companies…</p>
          ) : companyList.length === 0 ? (
            <div className="aw-empty-companies" role="status">
              <p>No companies found.</p>
              {(query || companyPage > 1) && <button type="button" className="mon-button"
                onClick={() => {
                  setSearch('')
                  setQuery('')
                  setCompanyPage(1)
                  setSelectedId(null)
                  setOffset(0)
                }}>Clear search and return to first page</button>}
            </div>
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

              <div className="mon-pagination aw-company-pagination"
                hidden={!companyResult.data?.previous && !companyResult.data?.next}>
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
                  <ChevronLeft size={16} aria-hidden="true" />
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
                  <ChevronRight size={16} aria-hidden="true" />
                </button>
              </div>
            </>
          )}

        </div>
      </section>

      {company && (
        <section className="mon-card mon-reports" aria-label="Company reports">

          <div className="mon-tabs" role="group" aria-label="Report type">
            <button
              type="button"
              className={mode === 'alerts' ? 'active' : ''}
              aria-pressed={mode === 'alerts'}
              onClick={() => selectTab('alerts')}
            >
              <Bell size={16} strokeWidth={1.5} aria-hidden="true" />
              Company alerts
            </button>

            {canViewDeliveries && (
              <button
                type="button"
                className={mode === 'deliveries' ? 'active' : ''}
                aria-pressed={mode === 'deliveries'}
                onClick={() => selectTab('deliveries')}
              >
                <Send size={16} strokeWidth={1.5} aria-hidden="true" />
                Notification delivery
              </button>
            )}

            {canViewDeliveries && (
              <button
                type="button"
                className={mode === 'email' ? 'active' : ''}
                aria-pressed={mode === 'email'}
                onClick={() => selectTab('email')}
              >
                <Mail size={16} strokeWidth={1.5} aria-hidden="true" />
                Email notifications
              </button>
            )}
          </div>

          <div className="aw-report-heading">
            <div>
              <h3>{company.name}</h3>
              <small>{company.company_code}</small>
            </div>

            {page && (
              <span className="mon-muted">
                {page.count.toLocaleString()} {page.count === 1 ? 'record' : 'records'}
              </span>
            )}
          </div>

          {mode === 'deliveries' && (
            <p className="mon-info">
              Mock sent and mock delivered are simulated statuses.
              Recorded timestamps alone do not verify external WhatsApp or email delivery.
            </p>
          )}

          {mode === 'email' && (
            <div className="aw-email-panel">
              <div className="aw-email-heading">
                <Mail size={20} aria-hidden="true" />
                <strong>Email notifications</strong>
              </div>

              <button
                type="button"
                className="mon-button aw-preview-button"
                onClick={() => setEmailDetails({
                  companyId: company.id,
                })}
              >
                <Mail size={16} />
                Preview email template
              </button>

              <div className="aw-email-grid">
                <div>
                  <small>Email provider</small>
                  <strong>Resend</strong>
                </div>
                <div>
                  <small>Environment</small>
                  <strong>Controlled testing</strong>
                </div>
                <div>
                  <small>External sending</small>
                  <strong>Unavailable in this workspace</strong>
                </div>
                <div>
                  <small>WhatsApp</small>
                  <strong>Phase 2</strong>
                </div>
              </div>

              <p>
                Register and verify recipient email consent in Company
                Contacts before notification delivery.
              </p>
              <p>
                Sent means provider acceptance for real email submissions.
                Delivered requires separate provider confirmation.
                Mock statuses are simulated.
              </p>
            </div>
          )}

          {mode === 'email' &&
            emailDetails?.companyId === company.id && (
              <EmailDeliveryDetails
                key={`${company.id}:${emailDetails.deliveryId ?? 'preview'}`}
                companyId={company.id}
                deliveryId={emailDetails.deliveryId}
                onClose={() => setEmailDetails(null)}
              />
          )}

          {!reportResult ? (
            <p className="mon-empty" role="status">Loading {mode === 'alerts' ? 'alerts' : 'deliveries'}…</p>
          ) : reportResult.error ? (
            <div className="mon-error" role="alert">
              <span>{reportResult.error}</span>
              <button type="button" className="mon-button"
                onClick={() => setRevision(value => value + 1)}>
                <RefreshCw size={16} aria-hidden="true" /> Try again
              </button>
            </div>
          ) : page?.results.length === 0 ? (
            <div className="mon-empty" role="status">
              <p>{mode === 'alerts' ? 'No alerts in this report.' : 'No deliveries in this report.'}</p>
              {offset > 0 && <button type="button" className="mon-button"
                onClick={() => setOffset(0)}>Return to first page</button>}
            </div>
          ) : page && mode === 'alerts' ? (
            <div className="mon-table-scroll aw-table">
              <table className="mon-table" aria-label={mode === 'alerts' ? 'Company alerts' : 'Notification delivery records'}>
                <thead>
                  <tr>
                    <th scope="col">Alert</th>
                    <th scope="col">Property</th>
                    <th scope="col">Match ID</th>
                    <th scope="col">Status</th>
                    <th scope="col">Created</th>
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
              <table className="mon-table" aria-label={mode === 'alerts' ? 'Company alerts' : 'Notification delivery records'}>
                <thead>
                  <tr>
                    <th scope="col">Delivery / Alert ID</th>
                    <th scope="col">Channel</th>
                    <th scope="col">Status</th>
                    <th scope="col">Attempts</th>
                    <th scope="col">Next retry</th>
                    <th scope="col">Recorded sent time</th>
                    <th scope="col">Recorded delivered time</th>
                  </tr>
                </thead>

                <tbody>
                  {page.results.map(row => (
                    <tr key={display(row.id)}>
                      <td>
                        <strong>#{display(row.id)}</strong>
                        <small className="aw-secondary">Alert #{display(row.alert_id)}</small>

                        {mode === 'email' && (
                          <button
                            type="button"
                            className="mon-button aw-view-details"
                            onClick={() => setEmailDetails({
                              companyId: company.id,
                              deliveryId: Number(row.id),
                            })}
                          >
                            View details
                          </button>
                        )}
                      </td>
                      <td>{row.channel === 'WHATSAPP' ? 'WhatsApp'
                        : row.channel === 'EMAIL' ? 'Email' : display(row.channel)}</td>
                      <td><Status value={row.status} /></td>

                      <td>
                        {display(row.attempt_count)}
                        {' / '}
                        {display(row.max_attempts)}
                      </td>

                      <td>{dateTime(row.next_retry_at)}</td>
                      <td>{dateTime(row.sent_at)}</td>
                      <td>{dateTime(row.delivered_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}

          {page && page.results.length > 0 && (
            <div className="mon-pagination" hidden={page.count <= LIMIT && offset === 0}>
              <button
                type="button"
                className="mon-button"
                disabled={offset === 0}
                onClick={() =>
                  setOffset(value => Math.max(0, value - LIMIT))
                }
              >
                <ChevronLeft size={16} aria-hidden="true" />
                Previous
              </button>

              <span>{offset + 1}–{Math.min(offset + page.results.length, page.count)} of {page.count}</span>

              <button
                type="button"
                className="mon-button"
                disabled={offset + LIMIT >= page.count}
                onClick={() => setOffset(value => value + LIMIT)}
              >
                Next
                <ChevronRight size={16} aria-hidden="true" />
              </button>
            </div>
          )}

        </section>
      )}

      <p className="mon-disclaimer">
        Absence of alerts does not establish legal clearance.
      </p>

    </div>
  )
}
