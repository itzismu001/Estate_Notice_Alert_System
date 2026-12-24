import { apiRequest, ApiError } from './client'

const BASE = '/api/monitoring'

export interface MonitoringDashboard {
  total_properties: number
  active_properties: number
  paused_properties: number
  draft_properties: number
  archived_properties: number
  monitoring_results: number
  candidate_results: number
  incomplete_results: number
  failed_results: number
  total_alerts: number
  unread_alerts: number
  disclaimer: string
}

export interface CompanyAlert {
  id: number
  company_id: number
  match_id: number
  title: string
  message: string
  status: string
  is_read: boolean
  created_at: string
}

export const monitoringApi = {
  dashboard() {
    return apiRequest<MonitoringDashboard>(
      `${BASE}/dashboard/`
    )
  },

  alerts() {
    return apiRequest<CompanyAlert[]>(
      `${BASE}/alerts/`
    )
  },

  markRead(id: number) {
    return apiRequest(
      `${BASE}/alerts/${id}/read/`,
      { method: 'POST' }
    )
  },

  markUnread(id: number) {
    return apiRequest(
      `${BASE}/alerts/${id}/unread/`,
      { method: 'POST' }
    )
  },

  async downloadReport(
    format: 'csv' | 'pdf',
    startDate?: string,
    endDate?: string,
  ) {
    const params = new URLSearchParams()

    if (startDate) params.set('start_date', startDate)
    if (endDate) params.set('end_date', endDate)

    const response = await fetch(
      `${BASE}/reports/${format}/?${params}`,
      {
        credentials: 'same-origin',
        cache: 'no-store',
      }
    )

    if (!response.ok) {
      throw new ApiError(
        response.status,
        await response.text()
      )
    }

    const contentType =
      response.headers.get('content-type') ?? ''

    const expected = format === 'pdf'
      ? 'application/pdf'
      : 'text/csv'

    if (!contentType.includes(expected)) {
      throw new Error('Unexpected report format')
    }

    const blob = await response.blob()
    const url = URL.createObjectURL(blob)

    const link = document.createElement('a')
    link.href = url
    link.download = `monitoring-report.${format}`

    document.body.appendChild(link)
    link.click()
    link.remove()

    window.setTimeout(
      () => URL.revokeObjectURL(url),
      1000
    )
  },
}
