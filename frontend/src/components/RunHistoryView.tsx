import React from 'react'
import type { CompanyRun } from '../types/company'
import { useI18n } from '../i18n'

interface RunHistoryViewProps {
  runs: CompanyRun[]
  selectedRunId: string | null
  onSelectRun: (runId: string) => void
}

export const RunHistoryView: React.FC<RunHistoryViewProps> = ({
  runs,
  selectedRunId,
  onSelectRun,
}) => {
  const { t } = useI18n()
  return (
    <div className="run-history-container" data-testid="run-history-view">
      <div className="view-header-strip">
        <div>
          <h2 className="view-main-title">{t('history_title')}</h2>
          <p className="view-sub-title">
            {t('history_sub')} (<code>.runs/company_runs</code>)
          </p>
        </div>
        <span className="runs-count-pill">{runs.length} {t('runs_recorded')}</span>
      </div>

      {runs.length > 0 ? (
        <div className="run-history-table-wrapper">
          <table className="run-history-table">
            <thead>
              <tr>
                <th>{t('col_run_id')}</th>
                <th>{t('col_objective')}</th>
                <th>{t('col_project')}</th>
                <th>{t('col_created')}</th>
                <th>{t('col_status')}</th>
                <th>{t('col_workforce')}</th>
                <th>QA</th>
                <th>{t('col_action')}</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => {
                const isSelected = r.run_id === selectedRunId
                const timeStr = r.created_at
                  ? new Date(r.created_at).toLocaleString([], {
                      month: 'short',
                      day: 'numeric',
                      hour: '2-digit',
                      minute: '2-digit',
                    })
                  : 'N/A'

                return (
                  <tr
                    key={r.run_id}
                    className={`history-row ${isSelected ? 'row-selected' : ''}`}
                    onClick={() => onSelectRun(r.run_id)}
                    data-testid={`history-row-${r.run_id}`}
                  >
                    <td>
                      <code className="run-id-code">{r.run_id}</code>
                    </td>
                    <td>
                      <div className="history-obj-title" title={r.objective?.title}>
                        {r.objective?.title || 'Execution Run'}
                      </div>
                    </td>
                    <td>
                      <span className="project-tag">{r.project_id || 'prj_jester'}</span>
                    </td>
                    <td>
                      <span className="time-text">{timeStr}</span>
                    </td>
                    <td>
                      <span className={`run-state-badge state-${r.state.toLowerCase()}`}>
                        {r.state}
                      </span>
                    </td>
                    <td>
                      <div className="agents-chips-row">
                        {r.selected_agents?.map((agent) => (
                          <span key={agent} className="agent-mini-chip">
                            {agent}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td>
                      {r.qa_verdict ? (
                        <span
                          className={`qa-mini-badge ${
                            r.qa_verdict === 'PASS' ? 'pass' : 'fail'
                          }`}
                        >
                          {r.qa_verdict}
                        </span>
                      ) : (
                        <span className="qa-mini-badge none">—</span>
                      )}
                    </td>
                    <td>
                      <button
                        className="btn-select-run-cta"
                        onClick={(e) => {
                          e.stopPropagation()
                          onSelectRun(r.run_id)
                        }}
                        type="button"
                      >
                        {isSelected ? t('loaded_check') : t('load_floor')}
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="empty-panel-notice">
          <span>{t('no_history')}</span>
        </div>
      )}
    </div>
  )
}
