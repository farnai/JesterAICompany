import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { api, DEFAULT_TIMEOUT_MS, SYNC_OPERATION_TIMEOUT_MS } from '../api/client'
import { ObjectiveHeader } from '../components/ObjectiveHeader'
import { CompanyFloor } from '../components/CompanyFloor'
import type { CompanyRun } from '../types/company'

describe('Stage 2 Frontend Controls, Timeouts & Design Approval (DEF-009, DEF-016, DEF-026)', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('uses distinct timeouts with >= 60s budget for synchronous operations', () => {
    expect(DEFAULT_TIMEOUT_MS).toBeGreaterThanOrEqual(10000)
    expect(SYNC_OPERATION_TIMEOUT_MS).toBeGreaterThanOrEqual(60000)
    expect(SYNC_OPERATION_TIMEOUT_MS).toBeGreaterThan(DEFAULT_TIMEOUT_MS)
  })

  it('exposes approveDesignConcept, rejectDesignConcepts, and cancelCompanyRun API methods', async () => {
    const fetchSpy = vi.spyOn(global, 'fetch').mockResolvedValue({
      ok: true,
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({ status: 'OK', run: { run_id: 'crun_1' } }),
    } as Response)

    await api.approveDesignConcept('crun_1', { concept_id: 'concept_a', founder_id: 'Founder' })
    await api.rejectDesignConcepts('crun_1', 'Needs polish', true)
    await api.cancelCompanyRun('crun_1', 'Abort')

    expect(fetchSpy).toHaveBeenCalledTimes(3)
    expect(fetchSpy.mock.calls[0][0]).toBe('/api/company-runs/crun_1/design-approval')
    expect(fetchSpy.mock.calls[1][0]).toBe('/api/company-runs/crun_1/design-reject')
    expect(fetchSpy.mock.calls[2][0]).toBe('/api/company-runs/crun_1/cancel')
  })

  it('renders Cancel Run button for active runs and triggers callback', () => {
    const onCancelRun = vi.fn()
    const activeRun: CompanyRun = {
      run_id: 'crun_active',
      state: 'RUNNING',
      project_id: 'prj_jester',
      created_at: new Date().toISOString(),
      selected_agents: ['developer'],
      skipped_agents: [],
      selection_reasoning: 'Active work',
      is_active_execution: true,
    }

    render(
      <ObjectiveHeader
        run={activeRun}
        activeProject={null}
        onCancelRun={onCancelRun}
      />
    )

    const cancelBtn = screen.getByTestId('cancel-run-btn')
    fireEvent.click(cancelBtn)
    expect(onCancelRun).toHaveBeenCalledWith('crun_active')
  })

  it('renders Founder Design Approval card when run is WAITING_FOR_HUMAN', () => {
    const onApproveDesign = vi.fn()
    const onRejectDesign = vi.fn()
    const waitingRun: CompanyRun = {
      run_id: 'crun_design',
      state: 'WAITING_FOR_HUMAN',
      project_id: 'prj_jester',
      created_at: new Date().toISOString(),
      selected_agents: ['ux', 'developer'],
      skipped_agents: [],
      selection_reasoning: 'UI redesign',
      design_concepts: [
        { concept_id: 'concept_1', title: 'Minimal Light' },
        { concept_id: 'concept_2', title: 'Bold Editorial' },
      ],
    }

    render(
      <CompanyFloor
        run={waitingRun}
        employees={[]}
        onApproveDesign={onApproveDesign}
        onRejectDesign={onRejectDesign}
      />
    )

    expect(screen.getByTestId('founder-design-approval-card')).toBeInTheDocument()
    fireEvent.click(screen.getByTestId('approve-design-btn-concept_2'))
    expect(onApproveDesign).toHaveBeenCalledWith('concept_2')

    fireEvent.click(screen.getByTestId('request-design-revisions-btn'))
    expect(onRejectDesign).toHaveBeenCalledWith('Founder requested design revisions', true)

    fireEvent.click(screen.getByTestId('reject-design-btn'))
    expect(onRejectDesign).toHaveBeenCalledWith('Rejected by Human Founder', false)
  })
})
