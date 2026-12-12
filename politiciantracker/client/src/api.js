import { useCallback, useEffect, useRef, useState } from 'react'

async function getJson(url) {
  const res = await fetch(url)
  const body = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(body.detail || `Request failed (${res.status})`)
  return body
}

export const fetchZips = () => getJson('/api/zips')

export const urls = {
  elections: (zip) => `/api/elections?zip=${encodeURIComponent(zip)}`,
  candidates: (electionId) => `/api/elections/${electionId}/candidates`,
  trackRecord: (politicianId) => `/api/politicians/${politicianId}/track-record`,
}

/** Load a lookup URL. Returns { data, loading, error, refresh }. Pass null to load nothing. */
export function useLookup(url) {
  const [state, setState] = useState({ data: null, loading: false, error: null })
  const latest = useRef(null) // ignore answers for a URL the user already moved away from

  const load = useCallback(async (target, refresh = false) => {
    latest.current = target
    if (!target) return setState({ data: null, loading: false, error: null })
    setState({ data: null, loading: true, error: null })
    try {
      const sep = target.includes('?') ? '&' : '?'
      const data = await getJson(refresh ? `${target}${sep}refresh=true` : target)
      if (latest.current === target) setState({ data, loading: false, error: null })
    } catch (e) {
      if (latest.current === target) setState({ data: null, loading: false, error: e.message })
    }
  }, [])

  useEffect(() => { load(url) }, [url, load])

  return { ...state, refresh: () => load(url, true) }
}

