import React, { useState } from 'react'
import type { RepositoryProject } from '../types/company'
import { useI18n } from '../i18n'

interface NewObjectiveModalProps {
  isOpen: boolean
  onClose: () => void
  projects: RepositoryProject[]
  activeProject: RepositoryProject | null
  enabledRoles?: string[]
  onSubmit: (data: {
    title: string
    description: string
    project_id: string
    constraints: string[]
    required_roles?: string[]
  }) => Promise<any>
}

const DIRECT_ROLE_OPTIONS = [
  { id: 'developer', icon: '💻', labelKa: 'Developer (კოდი)', labelEn: 'Developer' },
  { id: 'ux', icon: '🎨', labelKa: 'UX დიზაინერი', labelEn: 'UX Designer' },
  { id: 'research', icon: '🔍', labelKa: 'Research (კვლევა)', labelEn: 'Research' },
  { id: 'product', icon: '📋', labelKa: 'Product (PRD)', labelEn: 'Product' },
  { id: 'marketing', icon: '📣', labelKa: 'Marketing', labelEn: 'Marketing' },
]

export const NewObjectiveModal: React.FC<NewObjectiveModalProps> = ({
  isOpen,
  onClose,
  projects,
  activeProject,
  enabledRoles = ['developer', 'ux', 'qa'],
  onSubmit,
}) => {
  const [title, setTitle] = useState<string>('')
  const [description, setDescription] = useState<string>('')
  const [projectId, setProjectId] = useState<string>(activeProject?.project_id || 'prj_jester')
  const [constraintsText, setConstraintsText] = useState<string>('')
  const [pickedRoles, setPickedRoles] = useState<string[]>([])
  const [loading, setLoading] = useState<boolean>(false)
  const [error, setError] = useState<string | null>(null)
  const { lang, t } = useI18n()

  if (!isOpen) return null

  const togglePickedRole = (roleId: string) => {
    setPickedRoles((prev) =>
      prev.includes(roleId) ? prev.filter((r) => r !== roleId) : [...prev, roleId]
    )
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!title.trim()) {
      setError('Objective title is required.')
      return
    }

    const constraints = constraintsText
      .split('\n')
      .map((c) => c.trim())
      .filter(Boolean)

    try {
      setLoading(true)
      setError(null)
      await onSubmit({
        title: title.trim(),
        description: description.trim() || title.trim(),
        project_id: projectId,
        constraints,
        ...(pickedRoles.length > 0 ? { required_roles: pickedRoles } : {}),
      })
      setTitle('')
      setDescription('')
      setPickedRoles([])
      onClose()
    } catch (err: any) {
      setError(err?.message || 'Failed to submit objective')
    } finally {
      setLoading(false)
    }
  }

  const selectedProj = projects.find((p) => p.project_id === projectId) || activeProject

  return (
    <div className="modal-backdrop" data-testid="new-objective-modal" onClick={onClose}>
      <div className="new-objective-card" onClick={(e) => e.stopPropagation()}>
        <div className="objective-modal-header">
          <div className="modal-kicker-row">
            <span className="objective-badge">{t('mission_intent')}</span>
            <button
              type="button"
              className="modal-close-icon-btn"
              onClick={onClose}
              aria-label="Close modal"
              data-testid="modal-close-btn"
            >
              ✕
            </button>
          </div>
          <h2 className="objective-modal-title">{t('formulate_objective_title')}</h2>
          <p className="objective-modal-subtitle">
            {t('formulate_objective_sub')}
          </p>
        </div>

        <form onSubmit={handleSubmit} className="objective-form">
          {error && <div className="form-error-banner">{error}</div>}

          {/* TARGET PROJECT CONTEXT */}
          <div className="target-project-section">
            <div className="target-project-header-row">
              <span className="target-section-title">{t('target_project')}</span>
              {projects.length > 1 && (
                <div className="project-select-wrapper">
                  <select
                    className="project-select-input"
                    value={projectId}
                    onChange={(e) => setProjectId(e.target.value)}
                    data-testid="select-objective-project"
                  >
                    {projects.map((p) => (
                      <option key={p.project_id} value={p.project_id}>
                        {p.name} ({p.repository.target_branch})
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>

            <div className="target-context-box">
              <div className="target-project-primary-line">
                <span className="target-project-name">{selectedProj?.name || 'Jester — People Discovery & Relationship Intelligence Engine'}</span>
                <span className="target-project-id-tag">{selectedProj?.project_id || 'prj_jester'}</span>
              </div>
              <div className="target-context-metadata-grid">
                <div className="metadata-cell">
                  <span className="metadata-label">Repository</span>
                  <code className="metadata-value repo-path" title={selectedProj?.repository?.root_path || ''}>
                    {selectedProj?.repository?.root_path || 'C:\\Users\\fiord\\OneDrive\\Desktop\\Jester'}
                  </code>
                </div>
                <div className="metadata-cell branch-cell">
                  <span className="metadata-label">Branch</span>
                  <span className="metadata-value branch-tag">
                    🌱 {selectedProj?.repository?.target_branch || 'main'}
                  </span>
                </div>
              </div>
            </div>
          </div>

          {/* DIRECT SPECIALIST PICKER (1-Click Frictionless Dispatch) */}
          <div className="form-group">
            <label className="form-label">{t('assign_to_label')}</label>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', marginTop: '4px' }}>
              <button
                type="button"
                data-testid="pick-role-auto"
                onClick={() => setPickedRoles([])}
                style={{
                  padding: '6px 12px',
                  borderRadius: '999px',
                  fontSize: '12px',
                  fontWeight: 600,
                  cursor: 'pointer',
                  border: pickedRoles.length === 0 ? '1.5px solid #ea580c' : '1px solid #e2e8f0',
                  background: pickedRoles.length === 0 ? '#fff7ed' : '#ffffff',
                  color: pickedRoles.length === 0 ? '#c2410c' : '#475569',
                }}
              >
                {t('assign_auto_ceo')}
              </button>
              {DIRECT_ROLE_OPTIONS.map((opt) => {
                const isPicked = pickedRoles.includes(opt.id)
                const isDisabledInRoster = !enabledRoles.includes(opt.id)
                return (
                  <button
                    key={opt.id}
                    type="button"
                    data-testid={`pick-role-${opt.id}`}
                    onClick={() => togglePickedRole(opt.id)}
                    style={{
                      padding: '6px 12px',
                      borderRadius: '999px',
                      fontSize: '12px',
                      fontWeight: 600,
                      cursor: 'pointer',
                      border: isPicked ? '1.5px solid #ea580c' : '1px solid #e2e8f0',
                      background: isPicked ? '#ea580c' : '#ffffff',
                      color: isPicked ? '#ffffff' : isDisabledInRoster ? '#94a3b8' : '#1e293b',
                    }}
                  >
                    {opt.icon} {lang === 'ka' ? opt.labelKa : opt.labelEn}
                  </button>
                )
              })}
            </div>
            {pickedRoles.length > 0 && (
              <div style={{ fontSize: '11.5px', color: '#15803d', marginTop: '6px', fontWeight: 500 }}>
                ✓ {t('assign_direct_hint')}
              </div>
            )}
          </div>

          {/* FORM FIELDS */}
          <div className="form-group">
            <label className="form-label" htmlFor="obj-title-input">
              {t('objective_title_label')}
            </label>
            <input
              id="obj-title-input"
              className="form-input"
              type="text"
              placeholder={t('objective_title_ph')}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              required
              data-testid="input-objective-title"
            />
          </div>

          <div className="form-group">
            <label className="form-label" htmlFor="obj-desc-input">
              {t('goal_ac_label')}
            </label>
            <textarea
              id="obj-desc-input"
              className="form-textarea"
              placeholder={t('goal_ac_ph')}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              rows={4}
              data-testid="input-objective-desc"
            />
          </div>

          <div className="form-group">
            <label className="form-label" htmlFor="obj-constraints-input">
              {t('constraints_label')}
            </label>
            <textarea
              id="obj-constraints-input"
              className="form-textarea font-mono"
              placeholder={t('constraints_ph')}
              value={constraintsText}
              onChange={(e) => setConstraintsText(e.target.value)}
              rows={3}
              data-testid="input-objective-constraints"
            />
          </div>

          {/* ACTIONS */}
          <div className="form-action-row">
            <button className="btn-secondary" onClick={onClose} type="button">
              {t('cancel')}
            </button>
            <button
              className="btn-founder-primary"
              type="submit"
              disabled={loading}
              data-testid="submit-objective-btn"
            >
              {loading ? t('orchestrating_btn') : t('submit_objective_cta')}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
