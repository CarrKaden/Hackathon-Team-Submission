import { Link, useNavigate, useParams } from 'react-router-dom'
import { urls, useLookup } from '../api'
import { ErrorBox, Loading, LookupMeta, PartyBadge, Sources } from '../components/common'

export default function PoliticianPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { data, loading, error, refresh } = useLookup(urls.trackRecord(id))
  const person = data?.politician

  return (
    <main className="page">
      {person ? (
        <Link to={`/election/${person.election_id}`} className="back">← Back to candidates</Link>
      ) : (
        <button className="link back" onClick={() => navigate(-1)}>← Back</button>
      )}

      {loading && <Loading title="Building the track record…"
        detail="Claude is reading council votes, campaign pages and news with Tavily. The first lookup for a candidate takes about 20–30 seconds." />}
      {error && <ErrorBox message={error} onRetry={refresh} />}

      {data && (
        <>
          <header className="page-head">
            <div className="candidate-top">
              <h2>{person.name}</h2>
              <PartyBadge party={person.party} />
              {person.incumbent && <span className="tag">Incumbent</span>}
            </div>
            <p className="date">Running for {person.race} · {person.election}</p>
            {person.website && (
              <p className="small"><a href={person.website} target="_blank" rel="noreferrer">Campaign website ↗</a></p>
            )}
            <p>{data.summary}</p>
          </header>

          {data.offices_held.length > 0 && (
            <section className="section">
              <h3>Offices held</h3>
              <ul className="plain">
                {data.offices_held.map((o) => (
                  <li key={o.title + o.years}>
                    <strong>{o.title}</strong> <span className="small">{o.years}</span> <Sources urls={o.source_urls} />
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section className="section">
            <h3>Record</h3>
            {data.record.length === 0 ? (
              <p className="small">No votes or official actions found. This is common for first-time candidates.</p>
            ) : (
              <table className="record">
                <thead><tr><th>When</th><th>Action</th><th>What</th><th>Sources</th></tr></thead>
                <tbody>
                  {data.record.map((r, i) => (
                    <tr key={i}>
                      <td className="nowrap">{r.date || '—'}</td>
                      <td className="nowrap"><strong>{r.action}</strong><br /><span className="tag muted">{r.topic}</span></td>
                      <td>{r.item}</td>
                      <td><Sources urls={r.source_urls} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>

          <section className="section">
            <h3>Stated positions</h3>
            {data.positions.length === 0 ? (
              <p className="small">No stated positions found.</p>
            ) : (
              <div className="positions">
                {data.positions.map((p) => (
                  <div key={p.topic} className="position">
                    <h4>{p.topic}</h4>
                    <p>{p.position}</p>
                    <Sources urls={p.source_urls} />
                  </div>
                ))}
              </div>
            )}
          </section>

          {data.note && <aside className="note"><strong>Note:</strong> {data.note}</aside>}
          <p className="small disclaimer">
            Compiled automatically from the linked sources. Every candidate is looked up the same way. Check the sources before relying on any item.
          </p>
          <LookupMeta data={data} onRefresh={refresh} />
        </>
      )}
    </main>
  )
}
