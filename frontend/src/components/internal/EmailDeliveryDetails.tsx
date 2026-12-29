import { useEffect, useState } from 'react'
import { Mail, FileText, History, X } from 'lucide-react'
import { apiRequest } from '../../api/client'

type HistoryEntry = {
  id: number
  action: string
  previous_status: string
  new_status: string
  created_at: string
}

type DeliveryDetails = {
  id: number
  alert_id: number
  status: string
  recipient_registered: boolean
  recipient_email: string
  provider_reference_present: boolean
  attempt_count: number
  max_attempts: number
  next_retry_at: string | null
  sent_at: string | null
  delivered_at: string | null
  failure_recorded: boolean
  history_count: number
  history: HistoryEntry[]
}

type EmailPreview = {
  subject: string
  text: string
  synthetic: boolean
}

type Props = {
  companyId: number
  deliveryId?: number
  onClose: () => void
}

function formatDate(value: string | null) {
  return value ? new Date(value).toLocaleString() : '—'
}

function readable(value: string) {
  return value.replaceAll('_', ' ').toLowerCase()
}

export default function EmailDeliveryDetails({
  companyId,
  deliveryId,
  onClose,
}: Props) {
  const [preview, setPreview] = useState<EmailPreview | null>(null)
  const [details, setDetails] = useState<DeliveryDetails | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()

    const base =
      `/api/monitoring/internal/companies/${companyId}/deliveries/?channel=EMAIL`

    if (deliveryId !== undefined) {
      apiRequest<DeliveryDetails>(
        `${base}&delivery_id=${deliveryId}`,
        { signal: controller.signal },
      )
        .then(data => {
          if (!controller.signal.aborted) setDetails(data)
        })
        .catch(() => {
          if (!controller.signal.aborted) {
            setError('Unable to load email delivery details.')
          }
        })
    } else {
      apiRequest<EmailPreview>(
        `${base}&preview=1`,
        { signal: controller.signal },
      )
        .then(data => {
          if (!controller.signal.aborted) setPreview(data)
        })
        .catch(() => {
          if (!controller.signal.aborted) {
            setError('Unable to load email preview.')
          }
        })
    }

    return () => controller.abort()
  }, [companyId, deliveryId])

  return (
    <section className="aw-email-details" aria-label="Email details">
      <div className="aw-email-details-heading">
        <h3>
          {deliveryId === undefined
            ? 'Email template preview'
            : `Email delivery #${deliveryId}`}
        </h3>

        <button
          type="button"
          className="mon-button"
          onClick={onClose}
          aria-label="Close email details"
        >
          <X size={16} />
          Close
        </button>
      </div>

      {error && <p className="mon-error" role="alert">{error}</p>}

      {!error && !preview && !details && (
        <p role="status">Loading email information…</p>
      )}

      {preview && (
        <div className="aw-email-preview">
          <header>
            <Mail size={24} />
            <h2>EstateGuard</h2>
            <small>Intelligent Property Protection</small>
          </header>

          <div className="aw-email-preview-body">
            <p className="aw-email-warning">
              Synthetic test email — not an actual legal notice.
            </p>

            <h3><FileText size={16} /> Subject</h3>
            <p>{preview.subject}</p>

            <h3>Message</h3>
            <pre>{preview.text}</pre>
          </div>

          <footer>EstateGuard | Property Monitoring System</footer>
        </div>
      )}

      {details && (
        <>
          <div className="aw-email-grid">
            {[
              ['Delivery status', readable(details.status)],
              ['Alert reference', `#${details.alert_id}`],
              ['Recipient email', details.recipient_email || 'Not assigned'],
              ['Provider reference', details.provider_reference_present ? 'Recorded' : 'Not recorded'],
              ['Attempts', `${details.attempt_count} / ${details.max_attempts}`],
              ['Next retry', formatDate(details.next_retry_at)],
              ['Recorded sent time', formatDate(details.sent_at)],
              ['Recorded delivered time', formatDate(details.delivered_at)],
            ].map(([label, value]) => (
              <div key={label}>
                <small>{label}</small>
                <strong>{value}</strong>
              </div>
            ))}
          </div>

          {details.failure_recorded && (
            <p className="aw-email-warning">
              A delivery error was recorded. Contact the System Owner
              for restricted diagnostic information.
            </p>
          )}

          {details.status === 'UNKNOWN' && (
            <p className="aw-email-warning">
              Provider outcome is unknown. Do not resend until
              the previous submission has been reconciled.
            </p>
          )}

          <h3 className="aw-history-heading">
            <History size={18} />
            Delivery history ({details.history_count})
          </h3>

          {details.history.length === 0 ? (
            <p>No delivery history recorded.</p>
          ) : (
            <div className="mon-table-scroll">
              <table className="mon-table">
                <thead>
                  <tr>
                    <th>Action</th>
                    <th>Previous status</th>
                    <th>New status</th>
                    <th>Recorded time</th>
                  </tr>
                </thead>
                <tbody>
                  {details.history.map(item => (
                    <tr key={item.id}>
                      <td>{readable(item.action)}</td>
                      <td>{readable(item.previous_status) || '—'}</td>
                      <td>{readable(item.new_status)}</td>
                      <td>{formatDate(item.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {details.history_count > details.history.length && (
            <p>Showing the latest 100 history entries.</p>
          )}
        </>
      )}

      <p className="mon-muted">
        Read-only workspace. External email sending is disabled.
      </p>
    </section>
  )
}
