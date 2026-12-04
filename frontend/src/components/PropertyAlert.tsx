import { useEffect, useRef } from 'react'
import {
  TriangleAlert,
  ShieldCheck,
  ArrowRight,
  X,
} from 'lucide-react'

interface PropertyAlertProps {
  identifier: string
  identifierType: string
  location?: string
  count: number
  onClose: () => void
}

export default function PropertyAlert({
  identifier,
  identifierType,
  location,
  count,
  onClose,
}: PropertyAlertProps) {

  const dialogRef = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const dialog = dialogRef.current

    if (dialog && !dialog.open) {
      dialog.showModal()
    }
  }, [])

  function closeAlert() {
    dialogRef.current?.close()
  }

  function viewResults() {
    closeAlert()

    requestAnimationFrame(() => {
      const results = document.getElementById(
        'property-search-results'
      )

      results?.focus({ preventScroll: true })

      results?.scrollIntoView({
        behavior: 'smooth',
        block: 'start',
      })
    })
  }

  return (
    <dialog
      ref={dialogRef}
      onClose={onClose}
      aria-labelledby="property-alert-title"
      className="fixed inset-0 m-auto max-h-[90vh]
        w-[calc(100%-2rem)] max-w-lg overflow-y-auto
        rounded-3xl border-0 bg-white p-0
        text-slate-900 shadow-2xl
        backdrop:bg-slate-950/70"
    >
      <div className="bg-amber-50 p-6">

        <div className="flex items-start justify-between">

          <div className="rounded-2xl bg-amber-100
            p-4 text-amber-700">
            <TriangleAlert size={32} />
          </div>

          <button
            type="button"
            onClick={closeAlert}
            aria-label="Close property alert"
            className="rounded-lg p-2 text-slate-500
              hover:bg-amber-100"
          >
            <X size={23} />
          </button>

        </div>

        <p className="mt-5 text-xs font-bold uppercase
          tracking-widest text-amber-700">
          Property Intelligence Alert
        </p>

        <h2
          id="property-alert-title"
          className="mt-2 text-2xl font-bold text-slate-900"
        >
          Potential Legal Notice Found
        </h2>

        <p className="mt-3 text-sm leading-6 text-slate-600">
          One or more reviewed newspaper notices match
          the property details you searched for.
        </p>

      </div>

      <div className="space-y-5 p-6">

        <dl className="divide-y divide-slate-100
          rounded-xl border border-slate-200 px-4">

          <div className="py-4">
            <dt className="text-xs text-slate-500">
              {identifierType}
            </dt>
            <dd className="mt-1 break-words text-lg font-bold">
              {identifier}
            </dd>
          </div>

          {location && (
            <div className="py-4">
              <dt className="text-xs text-slate-500">
                Searched location
              </dt>
              <dd className="mt-1 break-words font-semibold">
                {location}
              </dd>
            </div>
          )}

          <div className="flex items-center
            justify-between py-4">
            <dt className="text-sm text-slate-500">
              Matching notices
            </dt>
            <dd className="text-2xl font-bold text-amber-700">
              {count}
            </dd>
          </div>

          <div className="flex items-center
            justify-between py-4">
            <dt className="text-sm text-slate-500">
              Record review
            </dt>
            <dd className="flex items-center gap-2
              text-sm font-semibold text-emerald-700">
              <ShieldCheck size={17} />
              Approved
            </dd>
          </div>

        </dl>

        <div className="rounded-xl border border-amber-200
          bg-amber-50 p-4 text-sm leading-6 text-amber-900">
          <strong>Independent verification required.</strong>
          <p className="mt-1">
            A matching notice does not establish property
            ownership, a confirmed dispute or legal status.
            Verify the original records before proceeding
            with a property transaction.
          </p>
        </div>

        <button
          type="button"
          onClick={viewResults}
          className="flex w-full items-center justify-center
            gap-3 rounded-xl bg-blue-600 px-5 py-3
            font-semibold text-white hover:bg-blue-700"
        >
          View Matching Notices
          <ArrowRight size={19} />
        </button>

        <button
          type="button"
          onClick={closeAlert}
          className="w-full rounded-xl border border-slate-200
            py-3 text-sm font-medium hover:bg-slate-50"
        >
          Dismiss Alert
        </button>

      </div>
    </dialog>
  )
}
