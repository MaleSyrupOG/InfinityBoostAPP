import { Component, ReactNode } from 'react'
import { AlertTriangle } from 'lucide-react'
import { didNotDownload } from '../utils/download'
import QueryError from './ui/QueryError'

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
        <div className="min-h-screen flex items-center justify-center bg-wow-bg">
          <div className="text-center p-8 max-w-md">
            <AlertTriangle size={48} className="mx-auto mb-4 text-red-400" />
            <h1 className="text-xl font-bold text-white mb-2">Something went wrong</h1>
            <p className="text-gray-400 mb-6">
              An unexpected error occurred. Please refresh the page to continue.
            </p>
            <button type="button" onClick={() => window.location.reload()} className="btn-primary">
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
  /** For the console. */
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
      return <QueryError error={this.state.error} onRetry={this.retry} what="this page" />
    }
    return this.props.children
  }
}

export default ErrorBoundary
export { SectionErrorBoundary }
