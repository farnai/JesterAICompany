import { describe, it, expect, afterEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import App from '../App'
import { setLanguage } from '../i18n'

describe('Georgian (KA/EN) Localization & Language Switcher', () => {
  afterEach(() => {
    setLanguage('en')
  })

  it('toggles the entire Control Center UI between English and Georgian', () => {
    setLanguage('en')
    render(<App />)

    expect(screen.getByText('Company Floor')).toBeInTheDocument()
    expect(screen.getByText('New Objective')).toBeInTheDocument()

    // Click language switcher in sidebar or header
    const switcher = screen.getByTestId('sidebar-lang-btn')
    fireEvent.click(switcher)

    // Verify Georgian translations appear immediately
    expect(screen.getByText('კომპანიის დარბაზი')).toBeInTheDocument()
    expect(screen.getByText('ახალი დავალება')).toBeInTheDocument()
    expect(screen.getByText('მართვის ცენტრი')).toBeInTheDocument()
    expect(screen.getByText('გაშვებების ისტორია')).toBeInTheDocument()

    // Click again to switch back to English
    fireEvent.click(switcher)
    expect(screen.getByText('Company Floor')).toBeInTheDocument()
  })
})
