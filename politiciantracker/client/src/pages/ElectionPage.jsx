import { Link, useParams } from 'react-router-dom'
import { urls, useLookup } from '../api'
import { BackLink, ErrorBox, Loading, LookupMeta, PartyBadge, Sources } from '../components/common'
import { daysUntil, formatDate } from './HomePage'

function CandidateCard({ person }) {
  return (
    <Link to={`/politician/${person.id}`} className="candidate">
      <div className="candidate-top">
        <h4>{person.name}</h4>
        <PartyBadge party={person.party} />
      </div>
      {person.incumbent && <span className="tag">Incumbent</span>}
      {person.current_role && <p className="small">{person.current_role}</p>}
      <span className="cta">Track record →</span>
    </Link>
  )
}

export default function ElectionPage() {
  const { id } = useParams()
  const { data, loading, error, refresh } = useLookup(urls.candidates(id))
  const election = data?.election

  return (
    <main className="page">
      <BackLink fallback={election ? `/?zip=${election.zip}` : '/'}>← Back to elections</BackLink>

      {loading && <Loading title="Finding the candidates…"
        detail="Claude is searching ballots, the County Clerk and local news with Tavily. The first lookup for an election takes about 15 seconds." />}
      {error && <ErrorBox message={error} onRetry={refresh} />}

      {data && (
        <>
          <header className="page-head">
            <div className="card-top">
              <span className="tag muted">Zip {election.zip}</span>
              {daysUntil(election.date) && <span className="countdown">{daysUntil(election.date)}</span>}
            </div>
            <h2>{election.name}</h2>
            <p className="date">{formatDate(election.date)}</p>
            <p>{data.summary}</p>
          </header>

          {data.races.length === 0 && <p className="small">No candidates listed yet.</p>}
          {data.races.map((race) => (
            <section key={race.race} className="race">
              <h3>
                {race.race}
                {!race.partisan && <span className="tag muted">Nonpartisan race</span>}
              </h3>
              <div className="candidates">
                {race.candidates.map((p) => <CandidateCard key={p.id} person={p} />)}
              </div>
              <div className="card-sources">
                <Sources urls={[...new Set(race.candidates.flatMap((p) => p.source_urls))]} />
              </div>
            </section>
          ))}

          {data.note && <aside className="note"><strong>Note:</strong> {data.note}</aside>}
          <LookupMeta data={data} onRefresh={refresh} />
        </>
      )}
    </main>
  )
}
