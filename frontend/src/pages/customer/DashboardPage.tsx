import { useState } from 'react'
import type { FormEvent } from 'react'
import {
  ShieldCheck,
  LayoutDashboard,
  Search,
  LogOut,
  FileSearch,
  FileText,
  MapPin,
  ChevronLeft,
  ChevronRight,
  ArrowRight,
  Database,
  Info,
  Loader2,
  X,
  Menu,
  UserCircle,
} from 'lucide-react'

import CompanyMonitoring from '../../components/CompanyMonitoring'
import PropertyAlert from '../../components/PropertyAlert'
import { useAuth } from '../../hooks/useAuth'
import { propertySearchApi } from '../../api/propertySearch'

import type {
  SearchField,
  SearchCriterion,
  SearchResponse,
  CustomerNotice,
} from '../../api/propertySearch'

const fields: { value: SearchField; label: string }[] = [
  { value: 'PROPERTY_NUMBER', label: 'Property / Site Number' },
  { value: 'SURVEY_NUMBER', label: 'Survey Number' },
  { value: 'SUBDIVISION_NUMBER', label: 'Subdivision Number' },
  { value: 'PLOT_NUMBER', label: 'Plot Number' },
  { value: 'TP_NUMBER', label: 'TP Number' },
]

const inputStyle =
  'w-full rounded-xl border border-slate-200 bg-white px-4 py-3 ' +
  'text-sm outline-none transition focus:border-blue-500 ' +
  'focus:ring-4 focus:ring-blue-50'

function formatDate(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? 'Unavailable'
    : date.toLocaleDateString('en-IN', {
        day: 'numeric',
        month: 'short',
        year: 'numeric',
      })
}

export default function DashboardPage() {
  const { user, logout } = useAuth()

  const [view, setView] = useState<'overview' | 'search' | 'monitoring'>('overview')
  const [mobileMenu, setMobileMenu] = useState(false)

  const [field, setField] =
    useState<SearchField>('SURVEY_NUMBER')

  const [identifier, setIdentifier] = useState('')
  const [location, setLocation] = useState('')

  const [criteria, setCriteria] =
    useState<SearchCriterion[]>([])

  const [result, setResult] =
    useState<SearchResponse | null>(null)

  const [selected, setSelected] =
    useState<CustomerNotice | null>(null)

  const [propertyAlert, setPropertyAlert] = useState<{
    identifier: string
    identifierType: string
    location?: string
    count: number
  } | null>(null)

  const [loading, setLoading] = useState(false)
  const [detailLoading, setDetailLoading] = useState(false)
  const [signingOut, setSigningOut] = useState(false)
  const [error, setError] = useState('')

  function navigateTo(next: 'overview' | 'search' | 'monitoring') {
    setView(next)
    setPropertyAlert(null)
    setMobileMenu(false)
    setError('')
  }

  async function runSearch(
    searchCriteria: SearchCriterion[],
    page = 1,
    showAlert = false,
  ) {
    setLoading(true)
    setPropertyAlert(null)
    setError('')
    setResult(null)
    setSelected(null)

    try {
      const response = await propertySearchApi.search(
        searchCriteria,
        page,
      )

      setResult(response)

      if (showAlert && response.count > 0) {
        const identifierCriterion = searchCriteria.find(
          (item) => item.field_type !== 'LOCATION'
        )

        const locationCriterion = searchCriteria.find(
          (item) => item.field_type === 'LOCATION'
        )

        if (identifierCriterion) {
          setPropertyAlert({
            identifier: identifierCriterion.search_value,
            identifierType:
              fields.find(
                (item) =>
                  item.value === identifierCriterion.field_type
              )?.label || 'Property identifier',
            location: locationCriterion?.search_value,
            count: response.count,
          })
        }
      }
    } catch (err) {
      const status = (err as { status?: number })?.status

      if (status === 429) {
        setError('Too many requests. Please try again later.')
      } else if (status === 401 || status === 403) {
        setError('Access denied or session expired. Please sign in again.')
      } else if (status === 400) {
        setError('Invalid search criteria. Check the property identifier.')
      } else {
        setError('Unable to search notices. Check the backend connection.')
      }
    } finally {
      setLoading(false)
    }
  }

  async function handleSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (!identifier.trim()) {
      setError('Enter a property identifier.')
      return
    }

    const nextCriteria: SearchCriterion[] = [
      {
        field_type: field,
        search_value: identifier.trim(),
        match_type: 'EXACT',
      },
    ]

    if (location.trim()) {
      nextCriteria.push({
        field_type: 'LOCATION',
        search_value: location.trim(),
        match_type: 'CONTAINS',
      })
    }

    setCriteria(nextCriteria)
    await runSearch(nextCriteria, 1, true)
  }

  async function openNotice(id: number) {
    setDetailLoading(true)
    setError('')
    setSelected(null)

    try {
      const notice = await propertySearchApi.detail(id)
      setSelected(notice)
    } catch {
      setError('Unable to retrieve notice details.')
    } finally {
      setDetailLoading(false)
    }
  }

  async function handleLogout() {
    setSigningOut(true)
    setError('')

    try {
      await logout()
    } catch {
      setError('Sign out failed. Please try again.')
    } finally {
      setSigningOut(false)
    }
  }

  const navStyle = (active: boolean) =>
    `flex w-full items-center gap-3 rounded-xl px-4 py-3
     text-left text-sm font-medium transition ${
       active
         ? 'bg-blue-600 text-white'
         : 'text-slate-300 hover:bg-slate-800 hover:text-white'
     }`

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">

      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-64
          flex-col bg-slate-950 p-5 text-white
          transition-transform lg:translate-x-0 ${
            mobileMenu ? 'translate-x-0' : '-translate-x-full'
          }`}
      >
        <div className="mb-12 flex items-center gap-3">
          <div className="rounded-xl bg-blue-600 p-3">
            <ShieldCheck size={25} />
          </div>

          <div>
            <h1 className="text-lg font-bold">Estate Notice</h1>
            <p className="text-xs text-slate-400">
              Property Intelligence
            </p>
          </div>

          <button
            onClick={() => setMobileMenu(false)}
            aria-label="Close navigation"
            className="lg:hidden"
          >
            <X size={20} />
          </button>
        </div>

        <p className="mb-3 px-4 text-xs font-semibold
          tracking-widest text-slate-500">
          WORKSPACE
        </p>

        <nav className="space-y-2">
          <button
            className={navStyle(view === 'overview')}
            onClick={() => navigateTo('overview')}
          >
            <LayoutDashboard size={19} />
            Overview
          </button>

          <button
            className={navStyle(view === 'search')}
            onClick={() => navigateTo('search')}
          >
            <Search size={19} />
            Property Search
          </button>

          <button
            className={navStyle(view === 'monitoring')}
            onClick={() => navigateTo('monitoring')}
          >
            <ShieldCheck size={19} />
            Company Monitoring
          </button>
        </nav>

        <div className="mt-auto">
          <div className="mb-5 rounded-xl border
            border-slate-800 p-4">
            <div className="mb-2 flex items-center gap-2">
              <ShieldCheck size={17} className="text-blue-400" />
              <span className="text-sm font-medium">
                Customer Portal
              </span>
            </div>
            <p className="text-xs leading-5 text-slate-400">
              Property-related notice discovery and verification support.
            </p>
          </div>

          <button
            onClick={handleLogout}
            disabled={signingOut}
            className={navStyle(false)}
          >
            <LogOut size={19} />
            {signingOut ? 'Signing out...' : 'Sign out'}
          </button>
        </div>
      </aside>

      {mobileMenu && (
        <button
          aria-label="Close navigation overlay"
          onClick={() => setMobileMenu(false)}
          className="fixed inset-0 z-30 bg-black/40 lg:hidden"
        />
      )}

      <div className="lg:ml-64">

        {/* Header */}
        <header className="sticky top-0 z-20 flex items-center
          justify-between border-b border-slate-200 bg-white
          px-5 py-4 lg:px-8">

          <div className="flex items-center gap-3">
            <button
              onClick={() => setMobileMenu(true)}
              aria-label="Open navigation"
              className="lg:hidden"
            >
              <Menu size={23} />
            </button>

            <div>
              <p className="text-xs text-slate-500">
                Customer Portal
              </p>
              <h2 className="font-semibold">
                {view === 'overview'
                  ? 'Overview'
                  : view === 'monitoring'
                    ? 'Company Monitoring'
                    : 'Property Search'}
              </h2>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <UserCircle size={35} className="text-slate-500" />
            <div className="hidden sm:block">
              <p className="text-sm font-semibold">
                {user?.username}
              </p>
              <p className="text-xs text-slate-500">
                Customer account
              </p>
            </div>
          </div>
        </header>

        <main className="mx-auto max-w-7xl space-y-7 p-5 lg:p-8">

          {error && (
            <div role="alert"
              className="rounded-xl border border-red-200
                bg-red-50 p-4 text-sm text-red-700">
              {error}
            </div>
          )}

          {/* Overview */}
          {view === 'overview' && (
            <>
              <section className="overflow-hidden rounded-3xl
                bg-gradient-to-br from-slate-950 via-blue-950
                to-blue-800 p-8 text-white lg:p-12">

                <div className="max-w-2xl">
                  <div className="mb-5 inline-flex items-center
                    gap-2 rounded-full border border-white/20
                    bg-white/10 px-4 py-2 text-xs">
                    <ShieldCheck size={15} />
                    Property Intelligence Platform
                  </div>

                  <h2 className="text-3xl font-bold leading-tight
                    lg:text-5xl">
                    Make informed property decisions.
                  </h2>

                  <p className="mt-5 max-w-xl text-sm
                    leading-7 text-blue-100 lg:text-base">
                    Discover property-related legal and public
                    notices collected from newspaper records.
                    Search by property identifiers and location.
                  </p>

                  <button
                    onClick={() => navigateTo('search')}
                    className="mt-7 inline-flex items-center gap-3
                      rounded-xl bg-white px-6 py-3
                      font-semibold text-blue-900
                      hover:bg-blue-50"
                  >
                    Search a property
                    <ArrowRight size={19} />
                  </button>
                </div>
              </section>

              <section>
                <h3 className="mb-4 text-xl font-bold">
                  Platform capabilities
                </h3>

                <div className="grid gap-5 md:grid-cols-3">
                  {[
                    {
                      icon: Search,
                      title: 'Property Search',
                      description:
                        'Search approved notices using survey, site, plot and other property identifiers.',
                    },
                    {
                      icon: Database,
                      title: 'Newspaper Records',
                      description:
                        'Search information extracted from collected and processed newspaper documents.',
                    },
                    {
                      icon: FileText,
                      title: 'Legal Notice Discovery',
                      description:
                        'Access available notice metadata for further independent verification.',
                    },
                  ].map((item) => (
                    <article
                      key={item.title}
                      className="rounded-2xl border border-slate-200
                        bg-white p-6 shadow-sm"
                    >
                      <div className="mb-5 inline-flex rounded-xl
                        bg-blue-50 p-3 text-blue-600">
                        <item.icon size={25} />
                      </div>
                      <h4 className="mb-2 font-bold">{item.title}</h4>
                      <p className="text-sm leading-6 text-slate-500">
                        {item.description}
                      </p>
                    </article>
                  ))}
                </div>
              </section>

              <section className="rounded-2xl border
                border-slate-200 bg-white p-6">
                <h3 className="mb-5 text-lg font-bold">
                  How it works
                </h3>

                <div className="grid gap-6 md:grid-cols-3">
                  {[
                    ['01', 'Enter property details',
                      'Provide a property identifier and optional location.'],
                    ['02', 'Search collected notices',
                      'The system searches approved notice records.'],
                    ['03', 'Review potential matches',
                      'Inspect available results and verify independently.'],
                  ].map(([number, title, description]) => (
                    <div key={number} className="flex gap-4">
                      <span className="flex h-10 w-10 shrink-0
                        items-center justify-center rounded-xl
                        bg-slate-100 font-bold text-blue-700">
                        {number}
                      </span>
                      <div>
                        <h4 className="font-semibold">{title}</h4>
                        <p className="mt-1 text-sm leading-6
                          text-slate-500">
                          {description}
                        </p>
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            </>
          )}

          {view === 'monitoring' && (
            <CompanyMonitoring />
          )}

          {/* Property search */}
          {view === 'search' && (
            <>
              <section>
                <h2 className="text-3xl font-bold tracking-tight">
                  Property Verification
                </h2>
                <p className="mt-2 text-sm text-slate-500">
                  Search for potential property-related legal notices.
                </p>
              </section>

              <form
                onSubmit={handleSearch}
                className="rounded-2xl border border-slate-200
                  bg-white p-6 shadow-sm lg:p-8"
              >
                <div className="mb-6 flex items-center gap-3">
                  <div className="rounded-xl bg-blue-50
                    p-3 text-blue-600">
                    <Search size={23} />
                  </div>
                  <div>
                    <h3 className="text-lg font-bold">
                      Search property records
                    </h3>
                    <p className="text-xs text-slate-500">
                      Enter the identifier as recorded in the property documents.
                    </p>
                  </div>
                </div>

                <fieldset disabled={loading}>
                  <div className="grid gap-5 md:grid-cols-2">
                    <label className="space-y-2">
                      <span className="text-sm font-medium">
                        Identifier type
                      </span>
                      <select
                        value={field}
                        onChange={(event) =>
                          setField(event.target.value as SearchField)
                        }
                        className={inputStyle}
                      >
                        {fields.map((item) => (
                          <option key={item.value} value={item.value}>
                            {item.label}
                          </option>
                        ))}
                      </select>
                    </label>

                    <label className="space-y-2">
                      <span className="text-sm font-medium">
                        Property identifier *
                      </span>
                      <input
                        value={identifier}
                        onChange={(event) =>
                          setIdentifier(event.target.value)
                        }
                        required
                        maxLength={500}
                        placeholder="e.g. 125/2"
                        className={inputStyle}
                      />
                    </label>

                    <label className="space-y-2">
                      <span className="flex items-center gap-2
                        text-sm font-medium">
                        <MapPin size={15} />
                        Village / locality (optional)
                      </span>
                      <input
                        value={location}
                        onChange={(event) =>
                          setLocation(event.target.value)
                        }
                        maxLength={500}
                        placeholder="Enter village or locality"
                        className={inputStyle}
                      />
                    </label>

                    <div className="space-y-2">
                      <p className="text-sm font-medium">Match policy</p>
                      <div className="rounded-xl border border-slate-200
                        bg-slate-50 px-4 py-3 text-sm text-slate-600">
                        Exact property identifier
                      </div>
                    </div>
                  </div>

                  <div className="mt-6 flex flex-wrap gap-3">
                    <button
                      type="submit"
                      className="inline-flex items-center gap-2
                        rounded-xl bg-blue-600 px-6 py-3
                        text-sm font-semibold text-white
                        hover:bg-blue-700 disabled:opacity-60"
                    >
                      {loading
                        ? <Loader2 size={18} className="animate-spin" />
                        : <Search size={18} />}
                      {loading ? 'Searching...' : 'Search legal notices'}
                    </button>

                    <button
                      type="button"
                      onClick={() => {
                        setIdentifier('')
                        setLocation('')
                        setResult(null)
                        setCriteria([])
                        setPropertyAlert(null)
                        setSelected(null)
                        setError('')
                      }}
                      className="rounded-xl border border-slate-200
                        px-5 py-3 text-sm font-medium
                        hover:bg-slate-50"
                    >
                      Clear
                    </button>
                  </div>
                </fieldset>
              </form>

              {/* Search results */}
              <section
                id="property-search-results"
                tabIndex={-1}
                className="overflow-hidden rounded-2xl
                border border-slate-200 bg-white shadow-sm">

                <div className="flex items-center justify-between
                  border-b border-slate-100 p-6">
                  <h3 className="text-lg font-bold">Search results</h3>

                  {result && (
                    <span className="rounded-full bg-blue-50
                      px-3 py-1 text-xs font-semibold text-blue-700">
                      {result.count} matches
                    </span>
                  )}
                </div>

                {loading ? (
                  <div className="flex flex-col items-center gap-4 p-14">
                    <Loader2 className="animate-spin text-blue-600"
                      size={35} />
                    <p className="text-sm text-slate-500">
                      Searching approved notice records...
                    </p>
                  </div>
                ) : !result ? (
                  <div className="flex flex-col items-center
                    gap-3 p-14 text-center">
                    <FileSearch size={48} className="text-slate-300" />
                    <h4 className="font-semibold">Start your search</h4>
                    <p className="text-sm text-slate-500">
                      Enter property details to find matching notices.
                    </p>
                  </div>
                ) : result.results.length === 0 ? (
                  <div className="flex flex-col items-center
                    gap-3 p-14 text-center">
                    <FileSearch size={48} className="text-slate-300" />
                    <h4 className="font-semibold">No matching notices</h4>
                    <p className="max-w-md text-sm text-slate-500">
                      No approved notices matched the supplied criteria.
                      This does not establish clear property title.
                    </p>
                  </div>
                ) : (
                  <div className="divide-y divide-slate-100">
                    {result.results.map((notice) => (
                      <article
                        key={notice.id}
                        className="flex flex-wrap items-center
                          gap-4 p-6 hover:bg-slate-50"
                      >
                        <div className="rounded-xl bg-blue-50
                          p-3 text-blue-600">
                          <FileText size={25} />
                        </div>

                        <div className="min-w-0 flex-1">
                          <p className="text-xs text-slate-400">
                            Notice #{notice.id}
                          </p>
                          <h4 className="mt-1 font-semibold">
                            {notice.notice_type || 'Property-related notice'}
                          </h4>
                          <p className="mt-1 text-xs text-slate-500">
                            Record created: {formatDate(notice.created_at)}
                          </p>
                          <span className="mt-2 inline-block rounded-md
                            bg-amber-50 px-2 py-1 text-xs text-amber-800">
                            Potential match — verification required
                          </span>
                        </div>

                        <button
                          disabled={detailLoading}
                          onClick={() => openNotice(notice.id)}
                          className="inline-flex items-center gap-2
                            rounded-lg border border-slate-200
                            px-4 py-2 text-sm font-medium text-blue-700
                            hover:bg-blue-50 disabled:opacity-50"
                        >
                          View details
                          <ArrowRight size={15} />
                        </button>
                      </article>
                    ))}
                  </div>
                )}

                {detailLoading && (
                  <p className="p-4 text-center text-sm text-slate-500">
                    Loading notice details...
                  </p>
                )}

                {result && result.total_pages > 1 && (
                  <div className="flex items-center justify-between
                    border-t border-slate-100 p-5">
                    <button
                      disabled={!result.has_previous || loading}
                      onClick={() => runSearch(criteria, result.page - 1)}
                      className="flex items-center gap-1 text-sm
                        font-medium disabled:opacity-30"
                    >
                      <ChevronLeft size={18} /> Previous
                    </button>
                    <span className="text-xs text-slate-500">
                      Page {result.page} of {result.total_pages}
                    </span>
                    <button
                      disabled={!result.has_next || loading}
                      onClick={() => runSearch(criteria, result.page + 1)}
                      className="flex items-center gap-1 text-sm
                        font-medium disabled:opacity-30"
                    >
                      Next <ChevronRight size={18} />
                    </button>
                  </div>
                )}

                {result?.disclaimer && (
                  <p className="border-t border-slate-100
                    p-5 text-xs leading-6 text-slate-500">
                    {result.disclaimer}
                  </p>
                )}
              </section>
            </>
          )}

          <footer className="flex items-start gap-3 rounded-xl
            border border-slate-200 bg-white p-5">
            <Info size={19} className="mt-1 shrink-0 text-slate-500" />
            <div>
              <p className="text-sm font-semibold">
                Important information
              </p>
              <p className="mt-1 text-xs leading-6 text-slate-500">
                This platform assists in discovering property-related
                notices. Results do not establish ownership, clear
                title or verified legal status. Independent legal
                verification is required.
              </p>
            </div>
          </footer>
        </main>
      </div>

      {/* Property match alert */}
      {propertyAlert && view === 'search' && (
        <PropertyAlert
          {...propertyAlert}
          onClose={() => setPropertyAlert(null)}
        />
      )}

      {/* Notice details */}
      {selected && (
        <div className="fixed inset-0 z-50 flex items-center
          justify-center bg-slate-950/60 p-4">

          <section
            role="dialog"
            aria-modal="true"
            aria-labelledby="notice-detail-title"
            className="max-h-[90vh] w-full max-w-xl overflow-y-auto
              rounded-2xl bg-white shadow-2xl"
          >
            <header className="flex items-center justify-between
              border-b border-slate-100 p-6">
              <div>
                <p className="text-xs text-slate-500">
                  Notice #{selected.id}
                </p>
                <h3 id="notice-detail-title"
                  className="text-xl font-bold">
                  Notice details
                </h3>
              </div>

              <button
                aria-label="Close notice details"
                onClick={() => setSelected(null)}
                className="rounded-lg p-2 hover:bg-slate-100"
              >
                <X size={23} />
              </button>
            </header>

            <div className="space-y-5 p-6">
              <div className="rounded-xl bg-amber-50 p-4
                text-sm text-amber-800">
                Potential property-related match.
                Independent verification is required.
              </div>

              <dl className="divide-y divide-slate-100">
                {[
                  ['Notice reference', `#${selected.id}`],
                  ['Notice type', selected.notice_type || 'Not specified'],
                  ['Record created', formatDate(selected.created_at)],
                  ['Property identity', 'Not verified'],
                ].map(([label, value]) => (
                  <div key={label} className="flex justify-between
                    gap-4 py-4 text-sm">
                    <dt className="text-slate-500">{label}</dt>
                    <dd className="text-right font-medium">{value}</dd>
                  </div>
                ))}
              </dl>

              <p className="text-sm leading-6 text-slate-500">
                {selected.disclaimer}
              </p>

              <button
                onClick={() => setSelected(null)}
                className="w-full rounded-xl bg-slate-900
                  py-3 text-sm font-semibold text-white"
              >
                Close details
              </button>
            </div>
          </section>
        </div>
      )}
    </div>
  )
}
