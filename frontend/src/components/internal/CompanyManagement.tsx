import { useState } from 'react'
import type { FormEvent } from 'react'

import {
  Plus,
  Pencil,
  X,
  Building2,
  Power,
  PowerOff,
} from 'lucide-react'

import { apiRequest } from '../../api/client'

import './CompanyManagement.css'

type CompanyRecord = Record<string, unknown>

type CompanyForm = {
  company_code: string
  name: string
  registration_number: string
  contact_person: string
  email: string
  phone: string
  address: string
  city: string
  state: string
  postal_code: string
  notes: string
}

const emptyForm: CompanyForm = {
  company_code: '',
  name: '',
  registration_number: '',
  contact_person: '',
  email: '',
  phone: '',
  address: '',
  city: '',
  state: '',
  postal_code: '',
  notes: '',
}

const fields: {
  key: keyof CompanyForm
  label: string
  required?: boolean
  type?: string
}[] = [
  { key: 'company_code', label: 'Company code', required: true },
  { key: 'name', label: 'Company name', required: true },
  { key: 'registration_number', label: 'Registration number' },
  { key: 'contact_person', label: 'Contact person', required: true },
  { key: 'email', label: 'Email', required: true, type: 'email' },
  { key: 'phone', label: 'Phone', required: true, type: 'tel' },
  { key: 'address', label: 'Office address', required: true },
  { key: 'city', label: 'City', required: true },
  { key: 'state', label: 'State' },
  { key: 'postal_code', label: 'Postal code', required: true },
]

function value(record: CompanyRecord, key: string) {
  const item = record[key]
  return typeof item === 'string' ? item : ''
}

export default function CompanyManagement({
  rows,
  canManage,
  onChanged,
}: {
  rows: CompanyRecord[]
  canManage: boolean
  onChanged: () => void
}) {
  const [open, setOpen] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [form, setForm] = useState<CompanyForm>(emptyForm)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  function createCompany() {
    setEditingId(null)
    setForm({ ...emptyForm })
    setError('')
    setOpen(true)
  }

  function editCompany(record: CompanyRecord) {
    const draft = { ...emptyForm }

    for (const key of Object.keys(draft) as (keyof CompanyForm)[]) {
      draft[key] = value(record, key)
    }

    setEditingId(String(record.id))
    setForm(draft)
    setError('')
    setOpen(true)
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (!canManage || busy) return

    setBusy(true)
    setError('')

    try {
      const payload = Object.fromEntries(
        Object.entries(form).filter(
          ([key, fieldValue]) =>
            editingId !== null ||
            fieldValue !== '' ||
            key === 'company_code' ||
            key === 'name'
        )
      )

      await apiRequest(
        editingId
          ? `/internal/companies/${encodeURIComponent(editingId)}/`
          : '/internal/companies/',
        {
          method: editingId ? 'PATCH' : 'POST',
          body: JSON.stringify(payload),
        }
      )

      setOpen(false)
      onChanged()

    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to save company details.'
      )
    } finally {
      setBusy(false)
    }
  }

  async function changeStatus(record: CompanyRecord) {
    if (!canManage || busy) return

    const nextStatus =
      record.status === 'ACTIVE' ? 'INACTIVE' : 'ACTIVE'

    const action =
      nextStatus === 'INACTIVE' ? 'deactivate' : 'reactivate'

    if (!window.confirm(
      `Do you want to ${action} ${value(record, 'name')}?`
    )) return

    setBusy(true)
    setError('')

    try {
      await apiRequest(
        `/internal/companies/${encodeURIComponent(String(record.id))}/`,
        {
          method: 'PATCH',
          body: JSON.stringify({ status: nextStatus }),
        }
      )

      onChanged()

    } catch {
      setError('Unable to change company status.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="eg-company-management">

      {canManage && (
        <div className="eg-company-toolbar">
          <button
            className="eg-primary-action"
            onClick={createCompany}
            disabled={busy}
          >
            <Plus size={19} />
            Register company
          </button>
        </div>
      )}

      {error && (
        <div className="eg-error" role="alert">
          {error}
        </div>
      )}

      {open && canManage && (
        <section className="eg-company-form">
          <div className="eg-company-form-heading">
            <div>
              <h3>
                {editingId ? 'Edit company' : 'Register company'}
              </h3>
              <p>Enter the company and authorized contact details.</p>
            </div>

            <button
              type="button"
              className="eg-icon-action"
              aria-label="Close form"
              onClick={() => setOpen(false)}
              disabled={busy}
            >
              <X size={20} />
            </button>
          </div>

          <form onSubmit={save}>
            <div className="eg-form-grid">

              {fields.map(field => (
                <label key={field.key}>
                  {field.label}
                  {field.required && ' *'}

                  <input
                    type={field.type || 'text'}
                    value={form[field.key]}
                    required={field.required}
                    disabled={busy}
                    onChange={event =>
                      setForm(previous => ({
                        ...previous,
                        [field.key]: event.target.value,
                      }))
                    }
                  />
                </label>
              ))}

              <label className="eg-full-field">
                Notes
                <textarea
                  value={form.notes}
                  disabled={busy}
                  onChange={event =>
                    setForm(previous => ({
                      ...previous,
                      notes: event.target.value,
                    }))
                  }
                />
              </label>
            </div>

            <div className="eg-form-actions">
              <button
                className="eg-secondary-action"
                type="button"
                disabled={busy}
                onClick={() => setOpen(false)}
              >
                Cancel
              </button>

              <button
                type="submit"
                className="eg-primary-action"
                disabled={busy}
              >
                {busy ? 'Saving…' : 'Save company'}
              </button>
            </div>
          </form>
        </section>
      )}

      <div className="eg-table-scroll">
        {rows.length ? (
          <table className="eg-table">
            <thead>
              <tr>
                <th>Company code</th>
                <th>Company</th>
                <th>City</th>
                <th>Status</th>
                {canManage && <th>Actions</th>}
              </tr>
            </thead>

            <tbody>
              {rows.map(record => (
                <tr key={String(record.id)}>
                  <td>{value(record, 'company_code')}</td>

                  <td>
                    <div className="eg-company-name">
                      <Building2 size={20} />
                      <strong>{value(record, 'name')}</strong>
                    </div>
                  </td>

                  <td>{value(record, 'city') || '—'}</td>

                  <td>
                    <span className="eg-record-status">
                      {value(record, 'status')}
                    </span>
                  </td>

                  {canManage && (
                    <td>
                      <div className="eg-row-actions">
                        <button
                          className="eg-icon-action"
                          aria-label="Edit company"
                          title="Edit company"
                          disabled={busy}
                          onClick={() => editCompany(record)}
                        >
                          <Pencil size={17} />
                        </button>

                        {['ACTIVE', 'INACTIVE'].includes(
                          value(record, 'status')
                        ) && (
                          <button
                            className="eg-icon-action"
                            title={
                              record.status === 'ACTIVE'
                                ? 'Deactivate'
                                : 'Reactivate'
                            }
                            aria-label={
                              record.status === 'ACTIVE'
                                ? 'Deactivate company'
                                : 'Reactivate company'
                            }
                            disabled={busy}
                            onClick={() => void changeStatus(record)}
                          >
                            {record.status === 'ACTIVE'
                              ? <PowerOff size={17} />
                              : <Power size={17} />}
                          </button>
                        )}
                      </div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <div className="eg-empty">
            <Building2 size={34} />
            <p>No companies registered yet.</p>
          </div>
        )}
      </div>
    </div>
  )
}
