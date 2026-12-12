import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { fetchZips, urls, useLookup } from '../api'
import { ErrorBox, Loading, LookupMeta, Sources } from '../components/common'
import ZipMap from '../components/ZipMap'

const KIND_LABELS = {
  primary: 'Primary', primary_runoff: 'Primary runoff', general: 'General',
  runoff: 'Runoff', special: 'Special', local: 'Local', other: 'Election',
}

export function daysUntil(isoDate) {
  if (!isoDate) return null
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const days = Math.round((new Date(`${isoDate}T00:00:00`) - today) / 86400000)
  if (days === 0) return 'Today'
  if (days === 1) return 'Tomorrow'
  return days > 0 ? `In ${days} days` : null
}

export function formatDate(isoDate) {
  if (!isoDate) return 'Date not set yet'
  return new Date(`${isoDate}T00:00:00`).toLocaleDateString(undefined, {
    weekday: 'short', month: 'short', day: 'numeric', year: 'numeric',
  })
}

function ElectionCard({ election }) {
  const countdown = daysUntil(election.date)
  return (
    <article className="card">
      <Link to={`/election/${election.id}`} className="card-link">
        <div className="card-top">
          <span className="tag">{KIND_LABELS[election.kind] || 'Election'}</span>
          <span className="tag muted">{election.level}</span>
          {countdown && <span className={`countdown ${countdown === 'Today' ? 'today' : ''}`}>{countdown}</span>}
        </div>
        <h3>{election.name}</h3>
        <p className="date">{formatDate(election.date)}</p>
        {election.early_voting && <p className="small">Early voting: {election.early_voting}</p>}
        {election.races.length > 0 && (
          <>
            <h4>On the ballot</h4>
            <ul className="races">
              {election.races.map((race) => <li key={race}>{race}</li>)}
            </ul>
          </>
        )}
        <span className="cta">See candidates →</span>
      </Link>
      <div className="card-sources"><Sources urls={election.source_urls} empty="No verified source. Check votetravis.gov." /></div>
    </article>
  )
}

function ElectionsPanel({ zip }) {
  const { data, loading, error, refresh } = useLookup(zip ? urls.elections(zip) : null)

  if (!zip) {
    return (
      <div className="empty">
        <h2>Pick your zip code</h2>
        <p>Click a zip on the map, or type it above, to see upcoming elections.</p>
      </div>
    )
  }
  if (loading) {
    return <Loading title={`Searching for elections in ${zip}…`}
      detail="Claude is checking Travis County and City of Austin sources with Tavily. The first lookup for a zip takes about 15 seconds." />
  }
  if (error) return <ErrorBox message={error} onRetry={refresh} />
  if (!data) return null

  return (
    <div className="results">
      <header className="results-head">
        <h2>Upcoming elections · {zip}</h2>
        <p>{data.summary}</p>
      </header>
      {data.elections.length === 0 && <p className="small">No upcoming elections found.</p>}
      {data.elections.map((e) => <ElectionCard key={e.id} election={e} />)}
      {data.district_note && (
        <aside className="note"><strong>About your districts:</strong> {data.district_note}</aside>
      )}
      <LookupMeta data={data} onRefresh={refresh} />
    </div>
  )
}

export default function HomePage() {
  const [params, setParams] = useSearchParams()
  const zip = params.get('zip')
  const [zips, setZips] = useState(null)
  const [mapError, setMapError] = useState(null)
  const panelRef = useRef(null)

  useEffect(() => {
    fetchZips().then(setZips).catch((e) => setMapError(`Could not load the map: ${e.message}`))
  }, [])

  const onSelect = (z) => {
    setParams({ zip: z })
    // On phones the results sit below the map, so bring them into view.
    if (window.matchMedia('(max-width: 800px)').matches) {
      setTimeout(() => panelRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50)
    }
  }

  return (
    <main className="layout">
      <section className="map-wrap">
        {mapError && <div className="map-error">{mapError}</div>}
        <ZipMap zips={zips} selectedZip={zip} onSelect={onSelect} />
      </section>
      <section className="panel" ref={panelRef}>
        <ElectionsPanel zip={zip} />
      </section>
    </main>
  )
}
