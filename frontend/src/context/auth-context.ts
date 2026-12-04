import { createContext } from 'react'

import type {
  Customer,
  LoginCredentials,
} from '../api/auth'

export type AuthStatus =
  | 'loading'
  | 'authenticated'
  | 'anonymous'
  | 'error'

export interface AuthContextValue {
  user: Customer | null
  status: AuthStatus
  login: (data: LoginCredentials) => Promise<void>
  logout: () => Promise<void>
}

export const AuthContext =
  createContext<AuthContextValue | null>(null)
