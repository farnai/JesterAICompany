import React, { useState } from 'react'
import type { RepositoryProject, AgyModelOption } from '../types/company'
import { splitProjectName } from './presentation'
import { useI18n } from '../i18n'

interface FloorProjectHeaderProps {
  project: RepositoryProject | null
  projects?: RepositoryProject[]
  onSelectProject?: (projectId: string) => void
  availableModels?: AgyModelOption[]
  selectedModel?: string
  onSelectModel?: (modelId: string) => Promise<any> | void
}

/**
 * Strong project identity for the first screen of the Company Floor.
 * Conceptually:
 *   JESTER ▾
 *   People Discovery & Relationship Intelligence
 *   repo_jester • main   GUARD ACTIVE
 *   AI Workforce assigned to this project
 */
export const FloorProjectHeader: React.FC<FloorProjectHeaderProps> = ({
  project,
  projects = [],
  onSelectProject,
  availableModels = [],
  selectedModel = '',
  onSelectModel,
}) => {
  const [dropdownOpen, setDropdownOpen] = useState(false)
  const [savingModel, setSavingModel] = useState(false)
  const { lang, toggleLanguage, t } = useI18n()

  const handleModelChange = async (e: React.ChangeEvent<HTMLSelectElement>) => {
    if (!onSelectModel) return
    const nextModel = e.target.value
    setSavingModel(true)
    try {
      await onSelectModel(nextModel)
    } finally {
      setSavingModel(false)
    }
  }

  if (!project) {
    return (
      <header className="fl-project-header" data-testid="floor-project-context">
        <div className="fl-project-main">
          <div className="fl-project-switch">
            <h1 className="fl-project-name fl-project-name-empty">{t('no_project_connected')}</h1>
          </div>
          <p className="fl-project-tagline">{t('register_repo_hint')}</p>
        </div>
        <div className="fl-project-side">
          <button
            type="button"
            onClick={toggleLanguage}
            data-testid="language-switcher-btn"
            style={{
              padding: '4px 10px',
              borderRadius: '999px',
              border: '1px solid var(--border-subtle, #e2e8f0)',
              background: 'var(--bg-surface, #ffffff)',
              fontSize: '12px',
              fontWeight: 700,
              cursor: 'pointer',
            }}
          >
            🌐 {lang === 'ka' ? 'ქარ · ENG' : 'ENG · ქარ'}
          </button>
        </div>
      </header>
    )
  }

  const { title, tagline } = splitProjectName(project.name, project.description)
  const displayTitle = title || project.project_id
  const displayTagline = tagline || 'People Discovery & Relationship Intelligence'
  const verification = project.verification
  const branch = verification?.branch || project.repository?.target_branch || 'main'
  const repoId = project.repository?.repository_id || 'repo_jester'
  const guardKnown = verification !== undefined && verification !== null
  const guardOk = Boolean(verification?.is_valid)

  return (
    <header className="fl-project-header" data-testid="floor-project-context">
      <div className="fl-project-main">
        <div className="fl-project-switch-container">
          <div
            className="fl-project-switch"
            role="button"
            tabIndex={0}
            onClick={() => projects.length > 1 && setDropdownOpen(!dropdownOpen)}
            aria-label="Active project selector"
            data-testid="floor-project-selector"
          >
            <h1 className="fl-project-name">{displayTitle}</h1>
            <span className="fl-project-chevron" aria-hidden="true">
              ▾
            </span>
          </div>

          {dropdownOpen && projects.length > 1 && (
            <div className="fl-project-dropdown-menu">
              {projects.map((p) => {
                const pTitle = splitProjectName(p.name, p.description).title || p.project_id
                const isSelected = p.project_id === project.project_id
                return (
                  <button
                    key={p.project_id}
                    className={`fl-project-dropdown-item ${isSelected ? 'selected' : ''}`}
                    onClick={() => {
                      onSelectProject?.(p.project_id)
                      setDropdownOpen(false)
                    }}
                    type="button"
                  >
                    <strong>{pTitle}</strong>
                    <small>{p.repository?.repository_id} · {p.project_id}</small>
                  </button>
                )
              })}
            </div>
          )}
        </div>
        {displayTagline && <p className="fl-project-tagline">{displayTagline}</p>}
      </div>

      <div className="fl-project-side">
        <div className="fl-project-meta">
          <span className="fl-repo-chip" title={project.repository?.root_path}>
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z" />
            </svg>
            <span>{repoId}</span>
            <span className="meta-bullet">•</span>
            <span>{branch}</span>
          </span>
          {guardKnown && (
            <span
              className={`fl-guard-chip ${guardOk ? 'guard-ok' : 'guard-warn'}`}
              data-testid="floor-guard-badge"
            >
              <span className="fl-guard-dot" />
              {guardOk ? t('guard_active') : t('guard_check')}
            </span>
          )}
          {onSelectModel && (
            <label
              className="fl-model-chip"
              title="Active agy AI model for all agents (override individual roles in Settings)"
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: '6px',
                padding: '3px 8px',
                borderRadius: '999px',
                border: '1px solid var(--border-subtle, #e2e8f0)',
                background: 'var(--bg-surface, #ffffff)',
                fontSize: '12px',
              }}
            >
              <span style={{ opacity: 0.7, fontWeight: 600 }}>{t('model_label')}</span>
              <select
                data-testid="model-selector"
                aria-label="Active AI model"
                value={selectedModel}
                disabled={savingModel}
                onChange={handleModelChange}
                style={{
                  border: 'none',
                  background: 'transparent',
                  color: 'inherit',
                  fontSize: '12px',
                  fontWeight: 600,
                  cursor: 'pointer',
                  outline: 'none',
                  maxWidth: '200px',
                }}
              >
                <option value="">{t('model_auto')}</option>
                {availableModels.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                  </option>
                ))}
              </select>
            </label>
          )}
          <button
            type="button"
            onClick={toggleLanguage}
            data-testid="language-switcher-btn"
            title={lang === 'ka' ? 'გადართვა ინგლისურზე (Switch to English)' : 'Switch to Georgian (ქართულზე გადართვა)'}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '5px',
              padding: '3px 10px',
              borderRadius: '999px',
              border: '1px solid var(--border-subtle, #e2e8f0)',
              background: lang === 'ka' ? '#fff7ed' : 'var(--bg-surface, #ffffff)',
              color: lang === 'ka' ? '#c2410c' : 'inherit',
              fontSize: '12px',
              fontWeight: 700,
              cursor: 'pointer',
            }}
          >
            <span>🌐</span>
            <span>{lang === 'ka' ? 'ქარ' : 'ENG'}</span>
          </button>
        </div>
        <p className="fl-project-workforce">{t('ai_workforce_assigned')}</p>
      </div>
    </header>
  )
}
