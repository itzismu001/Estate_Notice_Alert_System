import { useCallback, useEffect, useState } from 'react'

import {
  Building2,
  ShieldCheck,
  Bell,
  FileText,
  Download,
  RefreshCw,
  TriangleAlert,
  Clock,
} from 'lucide-react'

import { monitoringApi } from '../api/monitoring'

import type {
  MonitoringDashboard,
  CompanyAlert,
} from '../api/monitoring'

export default function CompanyMonitoring() {
  const [dashboard, setDashboard] =
    useState<MonitoringDashboard | null>(null)

  const [alerts, setAlerts] =
    useState<CompanyAlert[]>([])

  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    setDashboard(null)
    setAlerts([])

    try {
      const [summary, records] = await Promise.all([
        monitoringApi.dashboard(),
        monitoringApi.alerts(),
      ])

      setDashboard(summary)
      setAlerts(records)
    } catch {
      setError(
        'Unable to load monitoring data. Check your session and backend connection.'
      )
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true

    Promise.all([
      monitoringApi.dashboard(),
      monitoringApi.alerts(),
    ])
      .then(([summary, records]) => {
        if (!active) return

        setDashboard(summary)
        setAlerts(records)
      })
      .catch(() => {
        if (!active) return

        setError(
          'Unable to load monitoring data. Check your session and backend connection.'
        )
      })
      .finally(() => {
        if (active) {
          setLoading(false)
        }
      })

    return () => {
      active = false
    }
  }, [])

  async function toggleRead(alert: CompanyAlert) {
    setBusy(true)
    setError('')

    try {
      if (alert.is_read) {
        await monitoringApi.markUnread(alert.id)
      } else {
        await monitoringApi.markRead(alert.id)
      }

      await load()
    } catch {
      setError('Unable to update alert status.')
    } finally {
      setBusy(false)
    }
  }

  async function download(format: 'csv' | 'pdf') {
    setError('')

    if (startDate && endDate && startDate > endDate) {
      setError('Start date must not be after end date.')
      return
    }

    setBusy(true)

    try {
      await monitoringApi.downloadReport(
        format,
        startDate,
        endDate
      )
    } catch {
      setError('Unable to download the report.')
    } finally {
      setBusy(false)
    }
  }

  const buttonStyle =
    'inline-flex items-center gap-2 rounded-xl border ' +
    'border-slate-200 px-4 py-3 text-sm font-semibold ' +
    'hover:bg-slate-50 disabled:opacity-50'

  return (
    <div className="space-y-7">

      <section className="flex flex-wrap items-center
        justify-between gap-4">

        <div>
          <h2 className="text-3xl font-bold">
            Company Monitoring
          </h2>

          <p className="mt-2 text-sm text-slate-500">
            Track registered properties, monitoring results
            and verified notice alerts.
          </p>
        </div>

        <button
          onClick={() => void load()}
          disabled={loading || busy}
          className={buttonStyle}
        >
          <RefreshCw size={17} />
          Refresh
        </button>
      </section>

      {error && (
        <div role="alert"
          className="rounded-xl bg-red-50 p-4
            text-sm text-red-700">
          {error}
        </div>
      )}

      {loading && (
        <p role="status" className="p-8 text-center">
          Loading monitoring data...
        </p>
      )}

      {!loading && dashboard && (
        <>
          <section className="grid gap-4
            sm:grid-cols-2 xl:grid-cols-4">

            {[
              {
                label: 'Registered properties',
                value: dashboard.total_properties,
                icon: Building2,
              },
              {
                label: 'Active properties',
                value: dashboard.active_properties,
                icon: ShieldCheck,
              },
              {
                label: 'Confirmed alerts',
                value: dashboard.total_alerts,
                icon: Bell,
              },
              {
                label: 'Unread alerts',
                value: dashboard.unread_alerts,
                icon: Bell,
              },
              {
                label: 'Monitoring results',
                value: dashboard.monitoring_results,
                icon: FileText,
              },
              {
                label: 'Candidate results',
                value: dashboard.candidate_results,
                icon: FileText,
              },
              {
                label: 'Incomplete results',
                value: dashboard.incomplete_results,
                icon: Clock,
              },
              {
                label: 'Failed results',
                value: dashboard.failed_results,
                icon: TriangleAlert,
              },
            ].map(item => (
              <article key={item.label}
                className="rounded-2xl border
                  border-slate-200 bg-white p-5 shadow-sm">

                <item.icon size={23}
                  className="mb-4 text-blue-600" />

                <p className="text-sm text-slate-500">
                  {item.label}
                </p>

                <p className="mt-2 text-3xl font-bold">
                  {item.value}
                </p>
              </article>
            ))}
          </section>

          <section className="rounded-2xl border
            border-slate-200 bg-white p-6">

            <h3 className="mb-5 text-xl font-bold">
              Property status
            </h3>

            <div className="grid grid-cols-2 gap-4
              md:grid-cols-4">

              {[
                ['Active', dashboard.active_properties],
                ['Paused', dashboard.paused_properties],
                ['Draft', dashboard.draft_properties],
                ['Archived', dashboard.archived_properties],
              ].map(([label, value]) => (
                <div key={label}
                  className="rounded-xl bg-slate-50 p-4">

                  <p className="text-sm text-slate-500">
                    {label}
                  </p>

                  <p className="mt-2 text-xl font-bold">
                    {value}
                  </p>
                </div>
              ))}
            </div>
          </section>

          <section className="rounded-2xl border
            border-slate-200 bg-white p-6">

            <h3 className="mb-5 text-xl font-bold">
              Company Alerts
            </h3>

            {alerts.length === 0 ? (
              <div className="rounded-xl bg-slate-50
                p-8 text-center">

                <Bell size={30}
                  className="mx-auto mb-3 text-slate-400" />

                <p className="font-semibold">
                  No confirmed alerts available
                </p>

                <p className="mt-2 text-sm text-slate-500">
                  This does not establish legal clearance.
                </p>
              </div>
            ) : (
              <div className="space-y-4">

                {alerts.map(alert => (
                  <article key={alert.id}
                    className="rounded-xl border
                      border-slate-200 p-5">

                    <div className="flex flex-wrap
                      items-center justify-between gap-3">

                      <h4 className="font-bold">
                        {alert.title}
                      </h4>

                      <span className="rounded-lg
                        bg-slate-100 px-3 py-1 text-xs">

                        {alert.is_read ? 'Read' : 'Unread'}
                      </span>
                    </div>

                    <p className="mt-3 text-sm
                      leading-6 text-slate-600">

                      {alert.message}
                    </p>

                    <p className="mt-3 text-xs
                      text-slate-500">

                      {new Date(alert.created_at)
                        .toLocaleString('en-IN')}
                    </p>

                    <button
                      disabled={busy}
                      onClick={() => void toggleRead(alert)}
                      className={`${buttonStyle} mt-4`}
                    >
                      {alert.is_read
                        ? 'Mark as unread'
                        : 'Mark as read'}
                    </button>
                  </article>
                ))}
              </div>
            )}
          </section>

          <section className="rounded-2xl border
            border-slate-200 bg-white p-6">

            <h3 className="text-xl font-bold">
              Monitoring Reports
            </h3>

            <p className="mt-2 text-sm text-slate-500">
              Download company monitoring history.
              Leave dates empty for all available records.
            </p>

            <div className="mt-5 grid gap-4 sm:grid-cols-2">

              <label className="text-sm font-medium">
                Start date

                <input
                  type="date"
                  value={startDate}
                  onChange={e => setStartDate(e.target.value)}
                  className="mt-2 block w-full rounded-xl
                    border border-slate-200 p-3"
                />
              </label>

              <label className="text-sm font-medium">
                End date

                <input
                  type="date"
                  value={endDate}
                  onChange={e => setEndDate(e.target.value)}
                  className="mt-2 block w-full rounded-xl
                    border border-slate-200 p-3"
                />
              </label>
            </div>

            <div className="mt-5 flex flex-wrap gap-3">

              <button
                disabled={busy}
                onClick={() => void download('csv')}
                className={buttonStyle}
              >
                <Download size={18} />
                Download CSV
              </button>

              <button
                disabled={busy}
                onClick={() => void download('pdf')}
                className={buttonStyle}
              >
                <Download size={18} />
                Download PDF
              </button>
            </div>
          </section>

          <div className="flex items-start gap-3
            rounded-xl border border-amber-200
            bg-amber-50 p-5 text-sm text-amber-900">

            <TriangleAlert size={20}
              className="shrink-0" />

            <p>{dashboard.disclaimer}</p>
          </div>
        </>
      )}
    </div>
  )
}
