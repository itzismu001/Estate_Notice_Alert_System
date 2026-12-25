const API_BASE = '/api/v1'

let csrfToken: string | null = null

export class ApiError extends Error {
  status: number
  data: unknown

  constructor(status: number, data: unknown) {
    super(`API request failed (${status})`)
    this.name = 'ApiError'
    this.status = status
    this.data = data
  }
}

export function setCSRFToken(token: string | null) {
  csrfToken = token
}

export async function initializeCSRF(endpoint = '/customer/auth/csrf/'): Promise<string> {
  const response = await fetch(
    `${API_BASE}${endpoint}`,
    {
      credentials: 'same-origin',
      cache: 'no-store',
    },
  )

  if (!response.ok) {
    throw new ApiError(
      response.status,
      await response.text(),
    )
  }

  const data = await response.json()

  if (typeof data.csrf_token !== 'string') {
    throw new Error('Invalid CSRF response')
  }

  csrfToken = data.csrf_token

  return data.csrf_token
}

export async function apiRequest<T>(
  endpoint: string,
  options: RequestInit = {},
): Promise<T> {
  const method = (options.method ?? 'GET').toUpperCase()

  const headers = new Headers(options.headers)

  headers.set('Accept', 'application/json')

  if (options.body && !(options.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }

  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    const internal =
      endpoint.startsWith('/internal/') ||
      endpoint.startsWith('/api/v1/internal/')

    const token = csrfToken ?? await initializeCSRF(
      internal
        ? '/internal/auth/csrf/'
        : '/customer/auth/csrf/',
    )
    headers.set('X-CSRFToken', token)
  }

  const response = await fetch(
    endpoint.startsWith('/api/') ? endpoint : `${API_BASE}${endpoint}`,
    {
      ...options,
      method,
      headers,
      credentials: 'same-origin',
      cache: 'no-store',
    },
  )

  const contentType =
    response.headers.get('content-type') ?? ''

  const data = response.status === 204
    ? undefined
    : contentType.includes('application/json')
      ? await response.json()
      : await response.text()

  if (!response.ok) {
    throw new ApiError(response.status, data)
  }

  return data as T
}
