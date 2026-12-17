import { Component, type ErrorInfo, type ReactNode } from 'react'
import { getTranslations } from './i18n'
import type { Language } from './types'

interface Props {
  children: ReactNode
}

interface State {
  hasError: boolean
}

function currentLanguage(): Language {
  try {
    return window.localStorage.getItem('meeting-notes:language') === 'en' ? 'en' : 'ru'
  } catch {
    return 'ru'
  }
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false }

  static getDerivedStateFromError(): State {
    return { hasError: true }
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error('Unhandled UI error', error, info)
  }

  render(): ReactNode {
    if (!this.state.hasError) return this.props.children
    const t = getTranslations(currentLanguage())
    return (
      <div className="fatal-screen" role="alert">
        <div className="fatal-card">
          <h1>{t.errorBoundaryTitle}</h1>
          <p>{t.errorBoundaryText}</p>
          <button type="button" className="btn btn-primary" onClick={() => window.location.reload()}>
            {t.errorBoundaryReload}
          </button>
        </div>
      </div>
    )
  }
}
