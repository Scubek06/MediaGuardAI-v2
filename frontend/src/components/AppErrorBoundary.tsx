import { Component, type ErrorInfo, type ReactNode } from 'react'

interface AppErrorBoundaryProps {
  children: ReactNode
}

interface AppErrorBoundaryState {
  failed: boolean
}

export class AppErrorBoundary extends Component<AppErrorBoundaryProps, AppErrorBoundaryState> {
  state: AppErrorBoundaryState = { failed: false }

  static getDerivedStateFromError(): AppErrorBoundaryState {
    return { failed: true }
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error('MediaGuard AI encountered a render error.', error, info)
  }

  render(): ReactNode {
    if (this.state.failed) {
      return (
        <main className="standalone-page">
          <section className="standalone-card" role="alert">
            <h1>MediaGuard AI is temporarily unavailable</h1>
            <p className="muted">The interface encountered an unexpected error. Reload to try again.</p>
            <button className="button button-primary" type="button" onClick={() => window.location.reload()}>
              Reload application
            </button>
          </section>
        </main>
      )
    }
    return this.props.children
  }
}
