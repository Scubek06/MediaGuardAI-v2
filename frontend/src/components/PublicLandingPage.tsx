import { useRef, useState } from 'react'
import {
  ArrowRight,
  BookOpen,
  ChartNoAxesCombined,
  Clapperboard,
  FileText,
  FolderKanban,
  Menu,
  ShieldCheck,
  X,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { useSession } from './useSession'

const features = [
  {
    title: 'Intelligent Rights Verification',
    description:
      'Surface potential conflicts and organize supporting evidence for reviewer follow-up.',
    icon: ShieldCheck,
  },
  {
    title: 'Contract and License Analysis',
    description:
      'Help teams inspect relevant terms, obligations, and usage limits across project documents.',
    icon: FileText,
  },
  {
    title: 'Media Intelligence',
    description:
      'Review available media metadata and analysis outputs together in a project workspace.',
    icon: Clapperboard,
  },
  {
    title: 'Audience Sentiment Insights',
    description:
      'Explore sentiment and discussion patterns from imported audience feedback.',
    icon: ChartNoAxesCombined,
  },
  {
    title: 'RAG-powered Knowledge Retrieval',
    description:
      'Ask questions against project materials and inspect retrieved source context.',
    icon: BookOpen,
  },
  {
    title: 'AI-generated Reports',
    description:
      'Bring project findings into structured summaries for review and sharing.',
    icon: FolderKanban,
  },
]

export function PublicLandingPage() {
  const { user } = useSession()
  const [menuOpen, setMenuOpen] = useState(false)
  const menuButtonRef = useRef<HTMLButtonElement>(null)

  function closeMenu() {
    setMenuOpen(false)
  }

  return (
    <div className="landing-page" onKeyDown={(event) => {
      if (event.key === 'Escape' && menuOpen) {
        closeMenu()
        menuButtonRef.current?.focus()
      }
    }}>
      <header className="landing-header">
        <div className="landing-container landing-nav">
          <Link className="landing-brand" to="/" aria-label="MediaGuardAI home" onClick={closeMenu}>
            <span className="brand-symbol">M</span>
            <span>MediaGuard<strong>AI</strong></span>
          </Link>
          <button
            ref={menuButtonRef}
            className="landing-menu-toggle"
            type="button"
            aria-label={menuOpen ? 'Close navigation menu' : 'Open navigation menu'}
            aria-expanded={menuOpen}
            aria-controls="landing-navigation"
            onClick={() => setMenuOpen((open) => !open)}
          >
            {menuOpen ? <X size={21} /> : <Menu size={21} />}
          </button>
          <nav
            id="landing-navigation"
            className={`landing-navigation${menuOpen ? ' is-open' : ''}`}
            aria-label="Primary navigation"
          >
            <div className="landing-nav-links">
              <a href="#top" onClick={closeMenu}>Home</a>
              <a href="#features" onClick={closeMenu}>Features</a>
              <a href="#about" onClick={closeMenu}>About</a>
            </div>
            <div className="landing-nav-actions">
              {user && (
                <Link className="landing-dashboard-link" to="/dashboard" onClick={closeMenu}>
                  Dashboard
                </Link>
              )}
              {!user && <Link className="landing-login-link" to="/login" onClick={closeMenu}>Login</Link>}
              {!user && <Link className="button button-primary landing-signup-link" to="/register" onClick={closeMenu}>Sign Up</Link>}
            </div>
          </nav>
        </div>
      </header>

      <main>
        <section className="landing-hero" id="top" aria-labelledby="landing-heading">
          <div className="landing-container landing-hero-grid">
            <div className="landing-hero-copy">
              <p className="landing-eyebrow"><span /> MEDIA RIGHTS &amp; AUDIENCE INTELLIGENCE</p>
              <h1 id="landing-heading">
                Protect Your Content. <span>Understand Your Audience.</span>
              </h1>
              <p className="landing-hero-description">
                MediaGuardAI helps content creators and media organizations identify potential
                media rights conflicts and understand audience responses through intelligent
                AI-powered analysis.
              </p>
              <div className="landing-hero-actions">
                {user ? (
                  <Link className="button button-primary" to="/dashboard">
                    Open dashboard <ArrowRight size={17} />
                  </Link>
                ) : (
                  <>
                    <Link className="button button-primary" to="/login">
                      Login <ArrowRight size={17} />
                    </Link>
                    <Link className="button landing-secondary-cta" to="/register">
                      Get Started <ArrowRight size={17} />
                    </Link>
                  </>
                )}
              </div>
              <p className="landing-human-review">
                <ShieldCheck size={17} />
                AI insights support human review; they are not legal advice.
              </p>
            </div>

            <div className="landing-visual" aria-hidden="true">
              <div className="landing-visual-orbit landing-visual-orbit-one" />
              <div className="landing-visual-orbit landing-visual-orbit-two" />
              <div className="landing-visual-core"><ShieldCheck size={58} strokeWidth={1.5} /></div>
              <div className="landing-visual-tag landing-visual-tag-top">
                <span className="landing-visual-dot" /> Rights context
              </div>
              <div className="landing-visual-tag landing-visual-tag-bottom">
                <span className="landing-visual-dot landing-visual-dot-light" /> Audience signals
              </div>
              <div className="landing-visual-line landing-visual-line-one" />
              <div className="landing-visual-line landing-visual-line-two" />
            </div>
          </div>
        </section>

        <section className="landing-features landing-container" id="features" aria-labelledby="features-heading">
          <div className="landing-section-heading">
            <p className="eyebrow">ONE PROJECT WORKSPACE</p>
            <h2 id="features-heading">Tools for clearer media decisions</h2>
            <p>
              Explore capabilities designed to support rights review, media understanding, and
              audience analysis.
            </p>
          </div>
          <div className="landing-feature-grid">
            {features.map(({ title, description, icon: Icon }) => (
              <article className="landing-feature-card" key={title}>
                <span className="landing-feature-icon"><Icon size={21} /></span>
                <h3>{title}</h3>
                <p>{description}</p>
              </article>
            ))}
          </div>
          <p className="landing-capability-note">
            Available functionality depends on deployment and enabled services. AI-generated
            outputs are indicators for human review, not proof of infringement or ownership.
          </p>
        </section>

        <section className="landing-about" id="about" aria-labelledby="about-heading">
          <div className="landing-container landing-about-inner">
            <div>
              <p className="eyebrow">ABOUT MEDIAGUARDAI</p>
              <h2 id="about-heading">Built for reviewable decisions.</h2>
            </div>
            <div className="landing-about-copy">
              <p>
                MediaGuardAI brings project media, rights context, and audience analysis into a
                shared workspace for content teams.
              </p>
              <p>
                AI-generated outputs provide context and indicators to inform human review. They
                do not replace professional judgment or legal advice.
              </p>
              <Link className="landing-about-link" to={user ? '/dashboard' : '/register'}>
                {user ? 'Open the workspace' : 'Explore the workspace'} <ArrowRight size={16} />
              </Link>
            </div>
          </div>
        </section>
      </main>

      <footer className="landing-footer">
        <div className="landing-container landing-footer-inner">
          <Link className="landing-brand" to="/" aria-label="MediaGuardAI home">
            <span className="brand-symbol">M</span>
            <span>MediaGuard<strong>AI</strong></span>
          </Link>
          <span>Thoughtful analysis. Human-led decisions.</span>
          <div>
            {user ? <Link to="/dashboard">Dashboard</Link> : <><Link to="/login">Login</Link><Link to="/register">Sign Up</Link></>}
          </div>
        </div>
      </footer>
    </div>
  )
}
