import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'

import { authApi } from '../api/auth'
import type {
  Customer,
  LoginCredentials,
} from '../api/auth'

import { ApiError } from '../api/client'

import { AuthContext } from './auth-context'
import type { AuthStatus } from './auth-context'

export function AuthProvider({
  children,
}: {
  children: ReactNode
}) {
  const [user, setUser] =
    useState<Customer | null>(null)

  const [status, setStatus] =
    useState<AuthStatus>('loading')

  useEffect(() => {
    let active = true

    authApi.profile()
      .then((customer) => {
        if (!active) return

        setUser(customer)
        setStatus('authenticated')
      })
      .catch((error: unknown) => {
        if (!active) return

        setUser(null)

        if (
          error instanceof ApiError &&
          [401, 403].includes(error.status)
        ) {
          setStatus('anonymous')
        } else {
          setStatus('error')
        }
      })

    return () => {
      active = false
    }
  }, [])

  async function login(data: LoginCredentials) {
    const customer = await authApi.login(data)

    setUser(customer)
    setStatus('authenticated')
  }

  async function logout() {
    await authApi.logout()

    setUser(null)
    setStatus('anonymous')
  }

  return (
    <AuthContext.Provider
      value={{ user, status, login, logout }}
    >
      {children}
    </AuthContext.Provider>
  )
}
