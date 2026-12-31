import { Component, ReactNode } from 'react'
import { didNotDownload } from '../utils/download'

interface Props {
  children: ReactNode
  fallback?: ReactNode
}

interface State {
  hasError: boolean
  error: Error | null
}

class ErrorBoundary extends Component<Props, State> {
  constructor(props: Props) {
    super(props)
    this.state = { hasError: false, error: null }
  }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error }
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    console.error('ErrorBoundary caught:', error, info.componentStack)
  }

  render() {
    if (this.state.hasError) {
      if (this.props.fallback) return this.props.fallback
      return (
        <div className="min-h-screen flex items-center justify-center bg-midnight-base">
          <div className="text-center p-8 max-w-md">
            <div className="text-6xl mb-4">⚠</div>
            <h1 className="text-xl font-bold text-white mb-2">Something went wrong</h1>
            <p className="text-gray-400 mb-6">
              An unexpected error occurred. Please refresh the page to continue.
            </p>
            <button
              onClick={() => window.location.reload()}
              className="px-6 py-2 bg-accent-primary hover:bg-accent-primary/80 text-white rounded-lg transition-colors"
            >
              Refresh Page
            </button>
          </div>
        </div>
      )
    }
    return this.props.children
  }
}

interface SectionProps {
  children: ReactNode
  sectionName?: string
  /** What is shown in place of the block below, where it does not fit. It has a way to try again too. */
  fallback?: (retry: () => void) => ReactNode
}

/**
 * Lightweight error boundary for dashboard sections.
 * Shows inline recovery UI instead of full-page error.
 */
class SectionErrorBoundary extends Component<SectionProps, State> {
  constructor(props: SectionProps) {
    super(props)
    this.state = { hasError: false, error: null }
  }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error }
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    console.error(`SectionErrorBoundary [${this.props.sectionName ?? 'unknown'}]:`, error, info.componentStack)
  }

  // React and the browser keep a download that failed, so only loading the page again asks for that file again.
  retry = () => {
    if (didNotDownload(this.state.error)) window.location.reload()
    else this.setState({ hasError: false, error: null })
  }

  render() {
    if (this.state.hasError) {
      if (this.props.fallback) return this.props.fallback(this.retry)
      return (
        <div className="flex flex-col items-center justify-center p-8 rounded-xl bg-midnight-elevated border border-red-500/20">
          <p className="text-sm text-red-400 mb-3">
            {this.props.sectionName ? `${this.props.sectionName} failed to load` : 'This section failed to load'}
          </p>
          <button
            onClick={this.retry}
            className="px-4 py-1.5 text-sm bg-midnight-card hover:bg-midnight-card/80 text-gray-300 rounded-lg transition-colors"
          >
            Retry
          </button>
        </div>
      )
    }
    return this.props.children
  }
}

export default ErrorBoundary
export { SectionErrorBoundary }
