// Sign-in. When the API reports auth_mode "cognito", the app signs in through the
// Amazon Cognito Hosted UI (authorization code flow with PKCE, no client secret in the
// browser) and sends the ID token as a bearer token. In "demo" mode (local only) a role
// switcher stands in for sign-in.

export interface ClientConfig {
  auth_mode: 'demo' | 'cognito'
  cognito: { region: string; domain: string; client_id: string } | null
  llm_model: string
  llm_provider: string
}

export interface SignedInUser {
  username: string
  role: string
}

const TOKEN = 'id_token'
const VERIFIER = 'pkce_verifier'
const STATE = 'pkce_state'
const GROUP_PRIORITY = ['ap_supervisor', 'auditor', 'procurement_manager', 'ap_clerk']

let config: ClientConfig | null = null
export const clientConfig = () => config

function b64url(bytes: ArrayBuffer | Uint8Array) {
  const arr = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes)
  return btoa(String.fromCharCode(...arr)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

function randomString(n = 48) {
  return b64url(crypto.getRandomValues(new Uint8Array(n)))
}

function claims(token: string): Record<string, unknown> {
  const part = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
  return JSON.parse(decodeURIComponent(escape(atob(part))))
}

export function idToken(): string | null {
  const t = sessionStorage.getItem(TOKEN)
  if (!t) return null
  const exp = Number(claims(t).exp ?? 0)
  if (exp * 1000 < Date.now() + 30_000) {
    sessionStorage.removeItem(TOKEN)
    return null
  }
  return t
}

export function signedInUser(): SignedInUser | null {
  const t = idToken()
  if (!t) return null
  const c = claims(t)
  const groups = (c['cognito:groups'] as string[] | undefined) ?? []
  return {
    username: String(c.email ?? c['cognito:username'] ?? c.sub),
    role: GROUP_PRIORITY.find((g) => groups.includes(g)) ?? 'none',
  }
}

const redirectUri = () => `${window.location.origin}/`

async function redirectToSignIn(c: NonNullable<ClientConfig['cognito']>) {
  const verifier = randomString()
  const state = randomString(16)
  sessionStorage.setItem(VERIFIER, verifier)
  sessionStorage.setItem(STATE, state)
  sessionStorage.setItem('after_sign_in', window.location.pathname + window.location.search)
  const challenge = b64url(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier)))
  const params = new URLSearchParams({
    response_type: 'code', client_id: c.client_id, redirect_uri: redirectUri(),
    scope: 'openid email profile', code_challenge: challenge, code_challenge_method: 'S256', state,
  })
  window.location.assign(`https://${c.domain}/oauth2/authorize?${params}`)
}

async function exchangeCode(c: NonNullable<ClientConfig['cognito']>, code: string, state: string) {
  if (state !== sessionStorage.getItem(STATE)) throw new Error('Sign-in state did not match. Please try again.')
  const res = await fetch(`https://${c.domain}/oauth2/token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({
      grant_type: 'authorization_code', client_id: c.client_id, code, redirect_uri: redirectUri(),
      code_verifier: sessionStorage.getItem(VERIFIER) ?? '',
    }),
  })
  if (!res.ok) throw new Error(`Sign-in failed (${res.status}).`)
  const body = await res.json()
  sessionStorage.setItem(TOKEN, body.id_token)
  sessionStorage.removeItem(VERIFIER)
  sessionStorage.removeItem(STATE)
  const back = sessionStorage.getItem('after_sign_in') ?? '/'
  sessionStorage.removeItem('after_sign_in')
  window.history.replaceState({}, '', back)
}

/** Runs before the app renders. Resolves once the user may use the app. */
export async function bootstrapAuth(): Promise<ClientConfig> {
  const res = await fetch('/api/config')
  if (!res.ok) throw new Error(`The API is not reachable (${res.status}).`)
  config = (await res.json()) as ClientConfig
  if (config.auth_mode !== 'cognito' || !config.cognito) return config
  const url = new URL(window.location.href)
  const code = url.searchParams.get('code')
  if (code) {
    await exchangeCode(config.cognito, code, url.searchParams.get('state') ?? '')
  } else if (!idToken()) {
    await redirectToSignIn(config.cognito)
    await new Promise(() => {}) // the browser is leaving for the Hosted UI
  }
  return config
}

export function signOut() {
  sessionStorage.removeItem(TOKEN)
  const c = config?.cognito
  if (c) {
    const params = new URLSearchParams({ client_id: c.client_id, logout_uri: redirectUri() })
    window.location.assign(`https://${c.domain}/logout?${params}`)
  } else {
    window.location.assign('/')
  }
}
