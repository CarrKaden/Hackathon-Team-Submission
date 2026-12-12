import { useEffect, useState } from 'react'
import { BrowserRouter, Link, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import DatabasePage from './pages/DatabasePage'
import ElectionPage from './pages/ElectionPage'
import HomePage from './pages/HomePage'
import PoliticianPage from './pages/PoliticianPage'
import './App.css'

/** Top-bar chip naming the database in use, with how many answers it holds. */
function DbChip() {
  const location = useLocation()
  const [info, setInfo] = useState(null)
  useEffect(() => {
    fetch('/api/health').then((r) => r.json()).then(setInfo).catch(() => setInfo(null))
  }, [location])
  const saved = info ? Object.values(info.database.lookups).reduce((a, b) => a + b, 0) : null
  return (
    <Link to="/database" className="db-chip" title="Every answer is cached in this database">
      🗄️ SQLite cache{saved !== null && <span className="db-count"> · {saved} saved</span>}
    </Link>
  )
}

function TopBar() {
  const navigate = useNavigate()
  const [zipInput, setZipInput] = useState('')
  const [formError, setFormError] = useState(null)

  const onSubmit = (e) => {
    e.preventDefault()
    const zip = zipInput.trim()
    if (!/^\d{5}$/.test(zip)) return setFormError('Enter a 5-digit zip code.')
    setFormError(null)
    navigate(`/?zip=${zip}`)
  }

  return (
    <header className="topbar">
      <Link to="/" className="brand">
        <h1><span className="r">Politician</span><span className="b">Tracker</span><span className="atx">ATX</span></h1>
      </Link>
      <span className="tagline">Austin elections, candidates and track records</span>
      <DbChip />
      <form onSubmit={onSubmit} className="zip-form">
        <input
          value={zipInput}
          onChange={(e) => setZipInput(e.target.value)}
          placeholder="Zip code, e.g. 78704"
          inputMode="numeric"
          maxLength={5}
        />
        <button type="submit">Search</button>
        {formError && <span className="form-error">{formError}</span>}
      </form>
    </header>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <div className="app">
        <TopBar />
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/election/:id" element={<ElectionPage />} />
          <Route path="/politician/:id" element={<PoliticianPage />} />
          <Route path="/database" element={<DatabasePage />} />
        </Routes>
      </div>
    </BrowserRouter>
  )
}
