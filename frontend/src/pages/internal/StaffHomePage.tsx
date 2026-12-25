import { useEffect, useState } from 'react'

import {
  LayoutDashboard,
  Building2,
  MapPinned,
  UsersRound,
  Newspaper,
  FileCheck2,
  RefreshCw,
  LogOut,
  ShieldCheck,
  ChevronLeft,
  ChevronRight,
} from 'lucide-react'

import { apiRequest } from '../../api/client'
import { staffAuthApi } from '../../api/staffAuth'
import type { StaffUser } from '../../api/staffAuth'
import { PROPERTY_LIST_PATH } from '../../api/internalPortfolioPath'

import logo from '../../assets/estateguard-logo.png'

import CompanyWorkflow from '../../components/internal/CompanyWorkflow'
import PropertyWorkflow from '../../components/internal/PropertyWorkflow'
import ContactManagement from '../../components/internal/ContactManagement'
import NewspaperWorkspace from '../../components/internal/NewspaperWorkspace'
import AlertWorkspace from '../../components/internal/AlertWorkspace'
import { Bell as AlertIcon } from 'lucide-react'
import MonitoringWorkspace from '../../components/internal/MonitoringWorkspace'
import { Activity as MonitoringIcon } from 'lucide-react'
import MatchingWorkspace from '../../components/internal/MatchingWorkspace'
import { GitCompareArrows as MatchIcon } from 'lucide-react'
import CompanyManagement from '../../components/internal/CompanyManagement'

import './StaffHomePage.css'

type RecordRow = Record<string, unknown>

type PageData = {
  count: number
  next: string | null
  previous: string | null
  results: RecordRow[]
}

type Section = 'overview' | 'companies' | 'properties' | 'contacts' | 'newspapers' | 'notices' | 'matches' | 'monitoring' | 'alerts'

type Snapshot = {
  user: StaffUser
  companies: PageData
  properties: PageData
  contacts: PageData
}

const navigation = [
  { key: 'overview', label: 'Overview', icon: LayoutDashboard },
  { key: 'companies', label: 'Companies', icon: Building2 },
  { key: 'properties', label: 'Properties', icon: MapPinned },
  { key: 'contacts', label: 'Company Contacts', icon: UsersRound },
  { key: 'newspapers', label: 'Newspapers', icon: Newspaper },
  { key: 'matches', label: 'Property Matches', icon: MatchIcon },
  { key: 'monitoring', label: 'Monitoring', icon: MonitoringIcon },
  { key: 'alerts', label: 'Company Alerts', icon: AlertIcon },
  { key: 'notices', label: 'Notices', icon: FileCheck2 },
] as const

const roleLabels = {
  OWNER: 'System Owner',
  MANAGER: 'Manager',
  EMPLOYEE: 'Employee',
}

function display(value: unknown) {
  if (value === true) return 'Active'
  if (value === false) return 'Inactive'
  if (typeof value === 'number') return String(value)
  if (typeof value === 'string' && value) return value
  return '—'
}

function RecordsTable({
  rows,
  columns,
}: {
  rows: RecordRow[]
  columns: [string, string][]
}) {
  if (!rows.length) {
    return <div className="eg-empty">No records found.</div>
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
          {rows.map((record, index) => (
            <tr key={String(record.id ?? index)}>
              {columns.map(([key]) => (
                <td key={key}>
                  {key === 'status' || key === 'monitoring_status' ? (
                    <span className="eg-record-status">
                      {display(record[key])}
                    </span>
                  ) : (
                    display(record[key])
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

const companyColumns: [string, string][] = [
  ['company_code', 'Company code'],
  ['name', 'Company'],
  ['city', 'City'],
  ['status', 'Status'],
]

const propertyColumns: [string, string][] = [
  ['property_code', 'Property code'],
  ['project_name', 'Project'],
  ['village', 'Village'],
  ['monitoring_status', 'Monitoring'],
]

const contactColumns: [string, string][] = [
  ['name', 'Contact'],
  ['designation', 'Designation'],
  ['email', 'Email'],
  ['phone_number', 'Phone'],
  ['is_active', 'Status'],
]

export default function StaffHomePage() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null)
  const [section, setSection] = useState<Section>('overview')
  const [page, setPage] = useState(1)
  const [revision, setRevision] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [loggingOut, setLoggingOut] = useState(false)

  useEffect(() => {
    let active = true

    const companyPage = section === 'companies' ? page : 1
    const propertyPage = section === 'properties' ? page : 1
    const contactPage = section === 'contacts' ? page : 1

    Promise.all([
      staffAuthApi.profile(),
      apiRequest<PageData>(
        `/internal/companies/?page=${companyPage}`
      ),
      apiRequest<PageData>(
        `${PROPERTY_LIST_PATH}?page=${propertyPage}`
      ),
      apiRequest<PageData>(
        `/internal/contacts/?page=${contactPage}`
      ),
    ])
      .then(([user, companies, properties, contacts]) => {
        if (!active) return

        setSnapshot({
          user,
          companies,
          properties,
          contacts,
        })

        setError('')
      })
      .catch(() => {
        if (!active) return

        setError(
          'Unable to load workspace data. Check your session and backend connection.'
        )
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => {
      active = false
    }
  }, [section, page, revision])

  function navigate(next: Section) {
    if (section === next && page === 1) return

    setLoading(true)
    setPage(1)
    setSection(next)
  }

  function refresh() {
    setLoading(true)
    setRevision(previous => previous + 1)
  }

  function changePage(next: number) {
    setLoading(true)
    setPage(next)
  }

  async function logout() {
    setLoggingOut(true)

    try {
      await staffAuthApi.logout()
      window.location.assign('/login')
    } catch {
      setError('Unable to sign out. Please try again.')
      setLoggingOut(false)
    }
  }

  const name = snapshot
    ? snapshot.user.first_name || snapshot.user.username
    : 'EstateGuard'

  const currentData = (
    section === 'companies' ||
    section === 'properties' ||
    section === 'contacts'
  )
    ? snapshot?.[section]
    : null

  const columns = section === 'companies'
    ? companyColumns
    : section === 'properties'
      ? propertyColumns
      : contactColumns

  return (
    <div className="eg-workspace">

      <aside className="eg-sidebar">
        <img
          src={logo}
          alt="EstateGuard"
          className="eg-logo"
        />

        <nav className="eg-navigation" aria-label="Workspace">
          {navigation.map(item => (
            <button
              key={item.key}
              onClick={() => navigate(item.key)}
              className={section === item.key ? 'active' : ''}
              aria-current={section === item.key ? 'page' : undefined}
            >
              <item.icon size={20} />
              <span>{item.label}</span>
            </button>
          ))}
        </nav>

        <div className="eg-sidebar-user">
          <div className="eg-avatar">
            {name.charAt(0).toUpperCase()}
          </div>

          <div>
            <strong>{name}</strong>
            <small>
              {snapshot
                ? roleLabels[snapshot.user.role]
                : 'Loading account'}
            </small>
          </div>
        </div>

        <button
          className="eg-logout"
          onClick={() => void logout()}
          disabled={loggingOut}
        >
          <LogOut size={18} />
          {loggingOut ? 'Signing out…' : 'Sign out'}
        </button>
      </aside>

      <main className="eg-main">

        <header className="eg-topbar">
          <div>
            <h1>
              {section === 'overview'
                ? 'Overview'
                : navigation.find(item => item.key === section)?.label}
            </h1>
            <span>EstateGuard internal workspace</span>
          </div>

          <button
            className="eg-refresh"
            disabled={loading}
            onClick={refresh}
          >
            <RefreshCw size={17} />
            Refresh
          </button>
        </header>

        <div className="eg-content">

          {error && (
            <div className="eg-error" role="alert">
              {error}
            </div>
          )}

          {loading && (
            <div className="eg-loading" role="status">
              Loading workspace data…
            </div>
          )}

          {!loading && !error && snapshot && section === 'overview' && (
            <>
              <div className="eg-welcome">
                <div>
                  <h2>Welcome, {name}.</h2>
                  <p>Manage your registered property portfolio.</p>
                </div>

                <span className="eg-role">
                  <ShieldCheck size={17} />
                  {roleLabels[snapshot.user.role]}
                </span>
              </div>

              <div className="eg-stat-grid">
                {[
                  {
                    label: 'Registered Companies',
                    count: snapshot.companies.count,
                    icon: Building2,
                    destination: 'companies' as const,
                  },
                  {
                    label: 'Registered Properties',
                    count: snapshot.properties.count,
                    icon: MapPinned,
                    destination: 'properties' as const,
                  },
                  {
                    label: 'Company Contacts',
                    count: snapshot.contacts.count,
                    icon: UsersRound,
                    destination: 'contacts' as const,
                  },
                ].map(item => (
                  <button
                    className="eg-stat"
                    key={item.label}
                    onClick={() => navigate(item.destination)}
                  >
                    <div className="eg-stat-icon">
                      <item.icon size={23} />
                    </div>
                    <span>{item.label}</span>
                    <strong>{item.count}</strong>
                  </button>
                ))}
              </div>

              <section className="eg-panel">
                <div className="eg-panel-heading">
                  <h2>Companies</h2>
                  <button onClick={() => navigate('companies')}>
                    View all
                  </button>
                </div>

                <RecordsTable
                  rows={snapshot.companies.results.slice(0, 5)}
                  columns={companyColumns}
                />
              </section>

              <section className="eg-panel">
                <div className="eg-panel-heading">
                  <h2>Recent Properties</h2>
                  <button onClick={() => navigate('properties')}>
                    View all
                  </button>
                </div>

                <RecordsTable
                  rows={snapshot.properties.results.slice(0, 5)}
                  columns={propertyColumns}
                />
              </section>
            </>
          )}

          {!loading && !error && snapshot && section === 'companies' && (
            <CompanyWorkflow
              canManage={
                snapshot.user.role === 'OWNER' ||
                snapshot.user.role === 'MANAGER'
              }
              onChanged={refresh}
            />
          )}

          {!error && snapshot && section === 'properties' && (
            <PropertyWorkflow
              user={snapshot.user}
              onChanged={refresh}
              refreshKey={revision}
            />
          )}

          {!error && snapshot && (
            section === 'newspapers' || section === 'notices'
          ) && (
            <NewspaperWorkspace
              key={section}
              mode={section}
              canManage={
                snapshot.user.role === 'OWNER' ||
                snapshot.user.role === 'MANAGER'
              }
              refreshKey={revision}
            />
          )}

          {!error && snapshot && section === 'alerts' && (
            <AlertWorkspace
              role={snapshot.user.role}
              refreshKey={revision}
            />
          )}

          {!error && snapshot && section === 'monitoring' && (
            <MonitoringWorkspace
              role={snapshot.user.role}
              refreshKey={revision}
            />
          )}

          {!error && snapshot && section === 'matches' && (
            <MatchingWorkspace
              role={snapshot.user.role}
              refreshKey={revision}
            />
          )}

          {!error && snapshot && section === 'contacts' && (
            <ContactManagement
              canManage={
                snapshot.user.role === 'OWNER' ||
                snapshot.user.role === 'MANAGER'
              }
              onChanged={refresh}
              refreshKey={revision}
            />
          )}

          {!loading && !error && currentData && section !== 'contacts' && (
            <section className="eg-panel">
              <div className="eg-panel-heading">
                <h2>{currentData.count} records</h2>
              </div>

              {section === 'companies' && snapshot ? (
                <CompanyManagement
                  rows={currentData.results}
                  canManage={
                    snapshot.user.role === 'OWNER' ||
                    snapshot.user.role === 'MANAGER'
                  }
                  onChanged={refresh}
                />
              ) : (
                <RecordsTable
                  rows={currentData.results}
                  columns={columns}
                />
              )}

              <div className="eg-pagination">
                <button
                  disabled={!currentData.previous}
                  onClick={() => changePage(page - 1)}
                >
                  <ChevronLeft size={18} /> Previous
                </button>

                <span>Page {page}</span>

                <button
                  disabled={!currentData.next}
                  onClick={() => changePage(page + 1)}
                >
                  Next <ChevronRight size={18} />
                </button>
              </div>
            </section>
          )}

        </div>
      </main>
    </div>
  )
}
