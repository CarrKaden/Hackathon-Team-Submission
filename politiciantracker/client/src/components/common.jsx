import { Link, useLocation, useNavigate } from 'react-router-dom'

export function hostname(url) {
  try { return new URL(url).hostname.replace(/^www\./, '') } catch { return url }
}

export function Sources({ urls, empty = 'No verified source.' }) {
  if (!urls?.length) return <span className="small warn">{empty}</span>
  return (
    <span className="sources">
      {urls.map((url) => (
        <a key={url} href={url} target="_blank" rel="noreferrer">{hostname(url)} ↗</a>
      ))}
    </span>
  )
}

export function Loading({ title, detail }) {
  return (
    <div className="empty">
      <div className="spinner" />
      <h2>{title}</h2>
      <p>{detail}</p>
    </div>
  )
}

export function ErrorBox({ message, onRetry }) {
  return (
    <div className="empty">
      <h2>Something went wrong</h2>
      <p className="warn">{message}</p>
      {onRetry && <button onClick={onRetry}>Try again</button>}
    </div>
  )
}

export function LookupMeta({ data, onRefresh }) {
  const when = new Date(data.retrieved.replace(/([+-]\d{2})(\d{2})$/, '$1:$2'))
  const db = data.storage || 'database'
  return (
    <footer className="meta">
      {data.cached ? (
        <span className="cache-badge hit" title="No Claude or Tavily calls were made for this answer">
          ⚡ Served from {db} cache
        </span>
      ) : (
        <span className="cache-badge miss" title="Claude and Tavily ran, and the answer is now saved">
          🔎 Live lookup · saved to {db}
        </span>
      )}
      <span>
        {data.cached ? 'Originally looked up' : 'Looked up'} {when.toLocaleString()}
        {!data.cached && ` in ${data.seconds}s`} · {data.model}
      </span>
      <Link to="/database" className="link-small">Database</Link>
      <button className="link" onClick={onRefresh}>Look up again</button>
    </footer>
  )
}

const PARTY_CLASS = { republican: 'rep', democratic: 'dem', democrat: 'dem' }

export function PartyBadge({ party }) {
  const cls = PARTY_CLASS[party?.toLowerCase()] || (party?.toLowerCase() === 'nonpartisan' ? 'nonpartisan' : 'other')
  return <span className={`party ${cls}`}>{party || 'Unknown'}</span>
}

/** "Back" that returns to the page the user came from. Falls back to a fixed link when the page
 *  was opened directly (shared link), since there is no in-app history then. */
export function BackLink({ fallback, children }) {
  const navigate = useNavigate()
  const location = useLocation()
  const hasHistory = location.key !== 'default'
  return (
    <Link
      to={fallback}
      className="back"
      onClick={(e) => { if (hasHistory) { e.preventDefault(); navigate(-1) } }}
    >
      {children}
    </Link>
  )
}
