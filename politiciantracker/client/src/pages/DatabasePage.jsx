import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ErrorBox, Loading } from '../components/common'

const KIND = {
  elections: { label: 'Elections', link: (key) => `/?zip=${key}` },
  candidates: { label: 'Candidates', link: (key) => `/election/${key}` },
  track_record: { label: 'Track record', link: (key) => `/politician/${key}` },
}

function ago(seconds) {
  const mins = Math.round((Date.now() / 1000 - seconds) / 60)
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins} min ago`
  const hours = Math.round(mins / 60)
  return hours < 24 ? `${hours} h ago` : `${Math.round(hours / 24)} d ago`
}

function kb(bytes) {
  return bytes > 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.round(bytes / 1024)} KB`
}

function describeCall(call) {
  if (call.tool === 'tavily_search') {
    const domains = call.args.include_domains?.length ? ` (on ${call.args.include_domains.join(', ')})` : ''
    return `Search: "${call.args.query}"${domains}`
  }
  return `Extract: ${call.args.urls?.join(', ')}`
}

export default function DatabasePage() {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)

  const load = useCallback(() => {
    fetch('/api/database')
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`Request failed (${r.status})`))))
      .then((d) => { setData(d); setError(null) })
      .catch((e) => setError(e.message))
  }, [])

  useEffect(() => { load() }, [load])

  if (error) return <main className="page"><ErrorBox message={error} onRetry={load} /></main>
  if (!data) return <main className="page"><Loading title="Reading the database…" detail="" /></main>

  const c = data.since_server_start
  const lookupsTotal = c.lookup_hits + c.lookup_misses
  const tavilyTotal = c.tavily_hits + c.tavily_misses

  return (
    <main className="page">
      <Link to="/" className="back">← Back to the map</Link>

      <header className="page-head">
        <h2>Database</h2>
        <p>
          Every answer is saved, so the same question never calls Claude or Tavily twice.
          Repeat requests are answered from the database in milliseconds.
        </p>
      </header>

      <section className="db-current">
        <div>
          <span className="small">Current database</span>
          <strong className="db-engine">🗄️ {data.engine} {data.version}</strong>
        </div>
        <div><span className="small">File</span><code>{data.file}</code></div>
        <div><span className="small">Size</span><strong>{kb(data.size_bytes)}</strong></div>
        <button className="link" onClick={load}>Reload</button>
      </section>

      <section className="stats">
        <div className="stat"><b>{data.tables.lookups}</b><span>Saved answers</span></div>
        <div className="stat"><b>{data.tables.tavily_calls}</b><span>Saved Tavily calls</span></div>
        <div className="stat"><b>{data.tables.elections}</b><span>Elections</span></div>
        <div className="stat"><b>{data.tables.politicians}</b><span>Politicians</span></div>
      </section>

      <section className="section">
        <h3>Since the server started</h3>
        <p className="small">
          Answers: <strong>{c.lookup_hits}</strong> from the cache, <strong>{c.lookup_misses}</strong> looked up live
          {lookupsTotal > 0 && ` (${Math.round((100 * c.lookup_hits) / lookupsTotal)}% cache hits)`}.
          {' '}Tavily calls: <strong>{c.tavily_hits}</strong> reused, <strong>{c.tavily_misses}</strong> made
          {tavilyTotal > 0 && ` (${Math.round((100 * c.tavily_hits) / tavilyTotal)}% reused)`}.
        </p>
        <p className="small">
          Answers are kept for 6 hours (elections, candidates) or 7 days (track records). Tavily results are kept for 24 hours.
        </p>
      </section>

      <section className="section">
        <h3>Saved answers</h3>
        {data.lookups.length === 0 ? (
          <p className="small">Nothing saved yet. Click a zip on the map to start.</p>
        ) : (
          <table className="record">
            <thead><tr><th>Type</th><th>What</th><th>Saved</th></tr></thead>
            <tbody>
              {data.lookups.map((l) => (
                <tr key={l.kind + l.key}>
                  <td className="nowrap"><span className="tag muted">{KIND[l.kind]?.label || l.kind}</span></td>
                  <td>{KIND[l.kind] ? <Link to={KIND[l.kind].link(l.key)}>{l.label}</Link> : l.label}</td>
                  <td className="nowrap small">{ago(l.saved_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="section">
        <h3>Latest saved Tavily calls</h3>
        <ul className="plain calls">
          {data.recent_tavily_calls.map((call, i) => (
            <li key={i}><span>{describeCall(call)}</span><span className="small">{ago(call.saved_at)}</span></li>
          ))}
        </ul>
      </section>
    </main>
  )
}
