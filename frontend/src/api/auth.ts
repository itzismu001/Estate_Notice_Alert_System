import {
  apiRequest,
  setCSRFToken,
  initializeCSRF,
} from './client'

export interface Customer {
  id: number
  username: string
  email: string
}

export interface LoginCredentials {
  username: string
  password: string
}

export interface RegistrationData {
  username: string
  email: string
  password: string
  confirm_password: string
}

interface LoginResponse {
  message: string
  user: Customer
  csrf_token: string
}

interface RegistrationResponse {
  message: string
  user: Customer
}

export const authApi = {
  async register(data: RegistrationData) {
    await initializeCSRF()

    return apiRequest<RegistrationResponse>(
      '/customer/auth/register/',
      {
        method: 'POST',
        body: JSON.stringify(data),
      },
    )
  },

  async login(credentials: LoginCredentials) {
    await initializeCSRF()

    const response = await apiRequest<LoginResponse>(
      '/customer/auth/login/',
      {
        method: 'POST',
        body: JSON.stringify(credentials),
      },
    )

    setCSRFToken(response.csrf_token)

    return response.user
  },

  async profile() {
    return apiRequest<Customer>(
      '/customer/auth/me/',
    )
  },

  async logout() {
    await initializeCSRF()

    await apiRequest(
      '/customer/auth/logout/',
      {
        method: 'POST',
      },
    )

    setCSRFToken(null)
  },
}
