import { useSyncExternalStore } from 'react'

export type Language = 'ka' | 'en'

const STORAGE_KEY = 'jester_cc_lang'

function detectDefaultLanguage(): Language {
  const isTest = (globalThis as any).process?.env?.NODE_ENV === 'test'
  if (typeof window !== 'undefined') {
    try {
      const saved = window.localStorage?.getItem(STORAGE_KEY)
      if (saved === 'ka' || saved === 'en') return saved
    } catch {
      // ignore storage errors
    }
  }
  return isTest ? 'en' : 'ka'
}

let currentLang: Language = detectDefaultLanguage()
const listeners = new Set<() => void>()

export function getLanguage(): Language {
  return currentLang
}

export function setLanguage(next: Language): void {
  if (next !== 'ka' && next !== 'en') return
  currentLang = next
  if (typeof window !== 'undefined') {
    try {
      window.localStorage?.setItem(STORAGE_KEY, next)
    } catch {
      // ignore storage errors
    }
  }
  listeners.forEach((fn) => fn())
}

export function toggleLanguage(): void {
  setLanguage(currentLang === 'ka' ? 'en' : 'ka')
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

const DICT = {
  // Brand & Sidebar
  control_center: { en: 'Control Center', ka: 'მართვის ცენტრი' },
  brand_tagline_1: { en: 'Human-Directed', ka: 'დამფუძნებლის მიერ მართული' },
  brand_tagline_2: { en: 'Autonomous Workforce', ka: 'ავტონომიური AI გუნდი' },
  nav_floor: { en: 'Company Floor', ka: 'კომპანიის დარბაზი' },
  nav_objective: { en: 'New Objective', ka: 'ახალი დავალება' },
  nav_history: { en: 'Run History', ka: 'გაშვებების ისტორია' },
  nav_approvals: { en: 'Approvals', ka: 'დასტურები' },
  nav_projects: { en: 'Projects', ka: 'პროექტები' },
  nav_artifacts: { en: 'Artifacts', ka: 'არტეფაქტები' },
  nav_git: { en: 'Git & Repositories', ka: 'Git და რეპოზიტორიები' },
  nav_settings: { en: 'Settings', ka: 'პარამეტრები' },
  current_project: { en: 'Current Project', ka: 'აქტიური პროექტი' },
  guard_active: { en: 'GUARD ACTIVE', ka: 'დაცვა აქტიურია' },
  guard_check: { en: 'GUARD CHECK', ka: 'საჭიროებს შემოწმებას' },
  project_id: { en: 'Project ID', ka: 'პროექტის ID' },
  repository: { en: 'Repository', ka: 'რეპოზიტორია' },
  branch: { en: 'Branch', ka: 'ბრენჩი' },
  working_tree: { en: 'Working Tree', ka: 'სამუშაო ხე' },
  clean: { en: 'Clean', ka: 'სუფთა' },
  clean_tracked: { en: '✓ Clean (tracked)', ka: '✓ სუფთა (tracked)' },
  modified_count: { en: 'modified', ka: 'შეცვლილი' },
  status: { en: 'Status', ka: 'სტატუსი' },

  // Top Project Header
  no_project_connected: { en: 'No Project Connected', ka: 'პროექტი არ არის მიბმული' },
  register_repo_hint: {
    en: 'Register a repository project to assign the AI workforce.',
    ka: 'დაარეგისტრირეთ რეპოზიტორია AI გუნდის სამუშაოდ.',
  },
  ai_workforce_assigned: {
    en: 'AI Workforce assigned to this project',
    ka: 'პროექტზე მიმაგრებული AI გუნდი',
  },
  model_label: { en: 'Model:', ka: 'მოდელი:' },
  model_auto: { en: 'Auto (agy default)', ka: 'ავტომატური (agy default)' },

  // Objective Header & Stepper
  no_active_objective: { en: 'No Active Objective', ka: 'აქტიური დავალება არ არის' },
  untitled_objective: { en: 'Untitled Objective', ka: 'უსათაურო დავალება' },
  submit_objective_hint: {
    en: 'Submit an objective or select a project to begin execution.',
    ka: 'შექმენით ახალი დავალება ან აირჩიეთ პროექტი მუშაობის დასაწყებად.',
  },
  no_description: { en: 'No description provided.', ka: 'აღწერა არ არის მითითებული.' },
  phase_objective: { en: 'Objective', ka: 'დავალება' },
  phase_planning: { en: 'Planning', ka: 'დაგეგმვა' },
  phase_specialists: { en: 'Specialists', ka: 'სპეციალისტები' },
  phase_development: { en: 'Development', ka: 'დეველოპმენტი' },
  phase_qa: { en: 'QA', ka: 'QA ტესტირება' },
  phase_approval: { en: 'Approval', ka: 'დასტური' },
  phase_apply: { en: 'Apply', ka: 'ასახვა' },
  phase_verify: { en: 'Verify', ka: 'ვერიფიკაცია' },
  phase_completed: { en: 'Complete', ka: 'დასრულება' },
  sub_completed: { en: 'Completed', ka: 'დასრულდა' },
  sub_waiting: { en: 'Waiting', ka: 'მოლოდინში' },
  sub_ready: { en: 'Ready', ka: 'მზადაა' },
  sub_plan_ready: { en: 'Plan Ready', ka: 'გეგმა მზადაა' },
  sub_failed: { en: 'Failed', ka: 'ჩავარდა' },
  sub_blocked: { en: 'Blocked', ka: 'დაბლოკილია' },
  sub_cancelled: { en: 'Cancelled', ka: 'გაუქმდა' },
  sub_interrupted: { en: 'Interrupted', ka: 'შეწყდა' },
  sub_working: { en: 'Working', ka: 'მუშაობს' },
  sub_restored: { en: 'Restored', ka: 'აღდგენილია' },
  sub_saved: { en: 'Saved', ka: 'შენახულია' },
  not_started: { en: 'Not started', ka: 'არ დაწყებულა' },
  elapsed: { en: 'Elapsed', ka: 'დრო' },
  started_label: { en: 'Started', ka: 'დაიწყო' },
  cancel_run: { en: 'Cancel Run', ka: 'გაშვების შეწყვეტა' },
  cancelling: { en: 'Cancelling...', ka: 'წყდება...' },
  review_patch_cta: { en: 'Review & Authorize Patch →', ka: 'პატჩის ნახვა და დადასტურება →' },

  // Company Floor — Founder & CEO
  founder_eyebrow: { en: 'Founder', ka: 'დამფუძნებელი' },
  you: { en: 'You', ka: 'თქვენ' },
  founder_motto: {
    en: 'Set direction · Review · Approve · Ship',
    ka: 'მიმართულება · შეფასება · დასტური · გაშვება',
  },
  review_patch_short: { en: 'Review patch →', ka: 'პატჩის ნახვა →' },
  ceo_eyebrow: { en: 'CEO · Executive Orchestrator', ka: 'CEO · აღმასრულებელი ორკესტრატორი' },
  current_objective_label: { en: 'Current objective:', ka: 'მიმდინარე დავალება:' },
  adaptive_team_selection: { en: 'Adaptive Team Selection', ka: 'გუნდის ადაპტური შერჩევა' },
  no_specialists_yet: { en: 'No specialists selected yet', ka: 'სპეციალისტები ჯერ არ შერჩეულა' },
  selected_label: { en: 'selected', ka: 'არჩეულია' },
  available_label: { en: 'available', ka: 'თავისუფალია' },
  standby_label: { en: 'on standby', ka: 'რეზერვში' },
  complexity_label: { en: 'Complexity:', ka: 'სირთულე:' },
  uncertainty_label: { en: 'Uncertainty:', ka: 'გაურკვევლობა:' },
  minimal_team_prefix: {
    en: '✓ Minimal sufficient team: selected',
    ka: '✓ ოპტიმალური გუნდი: შეირჩა',
  },
  founder_action_required: { en: 'Founder Action Required', ka: 'საჭიროა დამფუძნებლის მოქმედება' },
  preserved_artifacts: { en: 'Preserved Artifacts:', ka: 'შენახული არტეფაქტები:' },
  remaining_work: { en: 'Remaining Work:', ka: 'დარჩენილი სამუშაო:' },
  run_failure_reason: { en: 'Failure Reason:', ka: 'ჩავარდნის მიზეზი:' },

  // Active & Available Workforce
  active_run_team: { en: 'Active run team', ka: 'აქტიური სამუშაო გუნდი' },
  selected_by_ceo: {
    en: 'selected by the CEO for this objective',
    ka: 'შერჩეულია CEO-ს მიერ ამ დავალებისთვის',
  },
  no_specialists_assigned: {
    en: 'No specialists assigned to this run',
    ka: 'ამ გაშვებაზე სპეციალისტები არ არიან დანიშნული',
  },
  available_workforce_prefix: { en: 'Available', ka: 'ხელმისაწვდომი' },
  available_workforce_suffix: { en: 'workforce', ka: 'გუნდი' },
  standby_not_selected: {
    en: 'Standby · not selected for this run',
    ka: 'მოლოდინის რეჟიმში · არ მონაწილეობს ამ გაშვებაში',
  },

  // Observability & Metrics
  exec_observability_title: {
    en: 'Execution Observability & Performance',
    ka: 'შესრულების მონიტორინგი და წარმადობა',
  },
  live_badge: { en: '● LIVE', ka: '● მიმდინარე' },
  persisted_badge: { en: '○ PERSISTED SNAPSHOT', ka: '○ შენახული სნაპშოტი' },
  total_elapsed: { en: 'Total Elapsed:', ka: 'ჯამური დრო:' },
  in_progress: { en: 'In progress...', ka: 'მიმდინარეობს...' },
  idle: { en: 'Idle', ka: 'უმოქმედო' },
  model_calls: { en: 'Model Calls', ka: 'მოდელის გამოძახება' },
  latency: { en: 'Latency:', ka: 'დაყოვნება:' },
  token_usage: { en: 'Token Usage', ka: 'ტოკენების ხარჯი' },
  unavailable: { en: 'Unavailable', ka: 'მიუწვდომელია' },
  cost_label: { en: 'Cost:', ka: 'ღირებულება:' },
  workforce_metric: { en: 'Workforce', ka: 'გუნდი' },
  executed_planned: { en: 'executed / planned', ka: 'შესრულდა / დაიგეგმა' },
  reliability: { en: 'Reliability', ka: 'საიმედოობა' },
  errors_word: { en: 'errors', ka: 'შეცდომა' },
  retries_word: { en: 'retries', ka: 'თავიდან ცდა' },
  escalations_word: { en: 'escalations', ka: 'ესკალაცია' },
  bottleneck_stage: { en: 'Bottleneck Stage:', ka: 'ყველაზე ნელი ეტაპი:' },

  // Clarification Card
  ceo_clarification_req: {
    en: 'CEO Clarification Request',
    ka: 'CEO-ს დაზუსტების მოთხოვნა',
  },
  investigation_count: { en: 'Investigation count:', ka: 'კვლევის რაოდენობა:' },
  what_ceo_needs: { en: 'What CEO needs to know:', ka: 'რისი დაზუსტება სჭირდება CEO-ს:' },
  why_it_matters: { en: 'Why this information matters:', ka: 'რატომ არის ეს მნიშვნელოვანი:' },
  known_facts: { en: 'Known Facts:', ka: 'მოძიებული ფაქტები:' },
  investigation_findings: { en: 'Investigation Findings:', ka: 'კვლევის შედეგები:' },
  clarification_placeholder: {
    en: 'Type your direction or clarification to the CEO here...',
    ka: 'ჩაწერეთ თქვენი მითითება ან დაზუსტება CEO-სთვის...',
  },
  submit_clarification_btn: {
    en: 'Submit Clarification & Resume',
    ka: 'დაზუსტების გაგზავნა და გაგრძელება',
  },
  submitting: { en: 'Submitting...', ka: 'იგზავნება...' },

  // Design Approval Card
  design_approval_req: {
    en: 'Founder Design Approval Required',
    ka: 'საჭიროა დიზაინის დადასტურება დამფუძნებლის მიერ',
  },
  design_approval_desc: {
    en: 'Review visual design concept proposals and approve one to proceed to Developer implementation, or reject/request revisions.',
    ka: 'გადახედეთ ვიზუალური დიზაინის კონცეფციებს და დაადასტურეთ ერთ-ერთი დეველოპმენტის გასაგრძელებლად, ან მოითხოვეთ ცვლილება.',
  },
  approve_design: { en: 'Approve Design:', ka: 'დიზაინის დადასტურება:' },
  request_revisions: { en: 'Request Revisions', ka: 'ცვლილების მოთხოვნა' },
  reject_concepts: { en: 'Reject Concepts', ka: 'უარყოფა' },

  // New Objective Modal
  mission_intent: { en: 'MISSION INTENT', ka: 'მისიის განაცხადი' },
  formulate_objective_title: {
    en: 'Formulate Company Objective',
    ka: 'ახალი დავალების ფორმულირება',
  },
  formulate_objective_sub: {
    en: 'Define mission direction for CEO executive orchestration and specialist DAG formulation.',
    ka: 'განსაზღვრეთ დავალების მიმართულება CEO-ს დაგეგმვისა და სპეციალისტების გუნდისთვის.',
  },
  target_project: { en: 'TARGET PROJECT', ka: 'სამიზნე პროექტი' },
  objective_title_label: { en: 'Objective Title', ka: 'დავალების სათაური' },
  objective_title_ph: {
    en: 'e.g. Add defensive non-negative version validation to canonical_pair_seed',
    ka: 'მაგ: ონბორდინგის აუდიტი ან ახალი unit ტესტის დამატება',
  },
  goal_ac_label: {
    en: 'Goal & Acceptance Criteria',
    ka: 'მიზანი და მიღების კრიტერიუმები (Acceptance Criteria)',
  },
  goal_ac_ph: {
    en: 'Describe the desired outcome, error behavior, and test criteria...',
    ka: 'აღწერეთ სასურველი შედეგი, ქცევა და შემოწმების კრიტერიუმები...',
  },
  constraints_label: { en: 'Constraints', ka: 'შეზღუდვები (თითო ხაზზე თითო)' },
  constraints_ph: {
    en: 'Enter operational constraints (one per line)...',
    ka: 'შეიყვანეთ ოპერაციული შეზღუდვები (თითო ხაზზე)...',
  },
  cancel: { en: 'Cancel', ka: 'გაუქმება' },
  close: { en: 'Close', ka: 'დახურვა' },
  copy: { en: 'Copy', ka: 'კოპირება' },
  copied: { en: 'Copied ✓', ka: 'დაკოპირდა ✓' },
  orchestrating_btn: { en: 'Orchestrating...', ka: 'იგზავნება...' },
  submit_objective_cta: {
    en: '🚀 Submit to CEO & Floor',
    ka: '🚀 გაგზავნა CEO-სთან და გაშვება',
  },

  // Secondary Views (History, Git, Approvals, Projects, Artifacts, Settings)
  history_title: { en: 'Durable Company Run History', ka: 'გაშვებების მუდმივი ისტორია' },
  history_sub: {
    en: 'Persisted execution runs loaded directly from durable storage',
    ka: 'მუდმივ საცავში შენახული ყველა გაშვება',
  },
  runs_recorded: { en: 'runs recorded', ka: 'ჩანაწერი' },
  col_run_id: { en: 'Run ID', ka: 'გაშვების ID' },
  col_objective: { en: 'Objective', ka: 'დავალება' },
  col_project: { en: 'Project', ka: 'პროექტი' },
  col_created: { en: 'Created', ka: 'შეიქმნა' },
  col_status: { en: 'Status', ka: 'სტატუსი' },
  col_workforce: { en: 'Workforce', ka: 'გუნდი' },
  col_action: { en: 'Action', ka: 'მოქმედება' },
  loaded_check: { en: 'Loaded ✓', ka: 'ჩატვირთულია ✓' },
  load_floor: { en: 'Load Floor ➔', ka: 'გახსნა დარბაზში ➔' },
  no_history: {
    en: 'No historical company runs found in durable storage.',
    ka: 'გაშვებების ისტორია ჯერ ცარიელია.',
  },

  git_title: { en: 'Git & Registered Repositories', ka: 'Git და რეგისტრირებული რეპოზიტორიები' },
  git_sub: {
    en: 'Authoritative repository boundaries, live Git fingerprints, and mutation containment policies.',
    ka: 'რეპოზიტორიის საზღვრები, Git მდგომარეობა და ცვლილებების უსაფრთხოების პოლიტიკა.',
  },
  git_safety_title: { en: 'FOUNDER GIT SAFETY GUARANTEE', ka: 'GIT უსაფრთხოების გარანტია' },
  git_safety_desc: {
    en: 'No automatic git add, git commit, or git push operations are executed by autonomous workers. All repository mutations require explicit Founder authorization and are applied transactionally with rollback safeguards.',
    ka: 'აგენტები არასოდეს ასრულებენ ავტომატურ git add, git commit ან git push ბრძანებებს. რეპოზიტორიაში ნებისმიერი ცვლილება მოითხოვს დამფუძნებლის ცალსახა დასტურს და სრულდება ტრანზაქციულად rollback-ის დაცვით.',
  },
  registered_target_repo: {
    en: 'REGISTERED TARGET REPOSITORY',
    ka: 'რეგისტრირებული სამიზნე რეპოზიტორია',
  },
  identity_guard_pass: { en: 'IDENTITY GUARD: PASS', ka: 'იდენტობის დაცვა: დადასტურებულია' },
  verification_failed: { en: 'VERIFICATION FAILED', ka: 'ვერიფიკაცია ჩავარდა' },
  policy_title: {
    en: 'REPOSITORY ACCESS & CONTAINMENT POLICY',
    ka: 'წვდომისა და ცვლილებების პოლიტიკა',
  },
  read_allowed: { en: 'READ ALLOWED:', ka: 'წაკითხვა დაშვებულია:' },
  mutation_allowed: { en: 'MUTATION ALLOWED:', ka: 'შეცვლა დაშვებულია:' },
  denied_paths: { en: 'DENIED PATHS (STRICT):', ka: 'აკრძალული გზები (მკაცრი):' },

  approvals_title: { en: 'Pending Human Authority Gates', ka: 'დამფუძნებლის დასტურის მოლოდინში' },
  approvals_sub: {
    en: 'All proposals requiring explicit Founder authorization before real repository apply.',
    ka: 'ყველა პატჩი და გადაწყვეტილება, რომელიც რეპოზიტორიაში ასახვამდე თქვენს დასტურს ელოდება.',
  },
  review_authorize_cta: { en: 'Review & Authorize ➔', ka: 'განხილვა და დადასტურება ➔' },
  no_pending_approvals: {
    en: 'No proposals currently awaiting Founder approval. All gates clear.',
    ka: 'ამჟამად დასადასტურებელი მოთხოვნები არ არის.',
  },

  projects_title: { en: 'Registered Repository Projects', ka: 'რეგისტრირებული პროექტები' },
  projects_sub: {
    en: 'Configured projects and containment policies registered under ProjectRegistry.',
    ka: 'სისტემაში რეგისტრირებული პროექტები და მათი უსაფრთხოების საზღვრები.',
  },

  artifacts_title: { en: 'Workspace Artifacts Catalog', ka: 'არტეფაქტების კატალოგი' },
  artifacts_sub: {
    en: 'Cryptographically tracked specifications, code patches, and verification reports.',
    ka: 'SHA-256 ჰეშით ვერიფიცირებული სპეციფიკაციები, კოდის პატჩები და QA ანგარიშები.',
  },
  view_content: { en: 'View Content ➔', ka: 'შიგთავსის ნახვა ➔' },
  artifact_inspector: { en: 'ARTIFACT INSPECTOR', ka: 'არტეფაქტის ინსპექტორი' },
  loading_artifact: {
    en: 'Loading verified artifact payload...',
    ka: 'იტვირთება ვერიფიცირებული არტეფაქტი...',
  },

  settings_title: {
    en: 'Company Settings & System Boundaries',
    ka: 'კომპანიის პარამეტრები და სისტემური საზღვრები',
  },
  settings_sub: {
    en: 'Operational runtime parameters, security containment, and authority protocols.',
    ka: 'გამშვები ძრავის პარამეტრები, AI მოდელების მართვა და უსაფრთხოების პროტოკოლები.',
  },
  engine_status: { en: 'Company Engine Status:', ka: 'კომპანიის ძრავის სტატუსი:' },
  exec_boundary: { en: 'Execution Boundary:', ka: 'შესრულების გარემო:' },
  durable_storage_mode: { en: 'Durable Storage Mode:', ka: 'მუდმივი საცავის რეჟიმი:' },
  target_identity_guard: { en: 'Target Identity Guard:', ka: 'სამიზნე რეპოს დაცვა:' },
  active_fail_closed: { en: 'ACTIVE (Fail-closed)', ka: 'აქტიური (Fail-closed)' },
  real_repo_boundary: {
    en: 'RealRepoApply Boundary:',
    ka: 'რეალურ რეპოში ასახვის საზღვარი:',
  },
  human_auth_req_val: {
    en: 'Human Founder Authorization Required',
    ka: 'სავალდებულოა დამფუძნებლის ავტორიზაცია',
  },
  global_model_label: {
    en: 'AI Model Selection (Global Default):',
    ka: 'AI მოდელის არჩევა (გლობალური ნაგულისხმევი):',
  },
  per_role_overrides: {
    en: 'Per-Role Model Overrides:',
    ka: 'მოდელების ინდივიდუალური მინიჭება როლების მიხედვით:',
  },
  inherit_global: {
    en: 'Inherit Global Default',
    ka: 'გლობალური მოდელის გამოყენება',
  },

  // Inspector Rail & Tabs
  tab_activity: { en: 'Activity', ka: 'აქტივობა' },
  tab_artifacts: { en: 'Artifacts', ka: 'ფაილები' },
  tab_qa: { en: 'QA', ka: 'QA' },
  tab_diff: { en: 'Diff', ka: 'პატჩი' },
  tab_details: { en: 'Details', ka: 'დეტალები' },

  // Chat
  company_chat: { en: 'Company Chat', ka: 'კომპანიის ჩატი' },
  direct_channel: { en: '· Direct Channel', ka: '· პირდაპირი არხი' },
  you_founder: { en: 'You (Founder)', ka: 'თქვენ (დამფუძნებელი)' },
  connecting_ceo: {
    en: 'Connecting to CEO and workforce...',
    ka: 'მიმდინარეობს CEO-სთან და გუნდთან დაკავშირება...',
  },

  // Lean Mode & Roster Controls
  assign_to_label: {
    en: 'Who should execute this?',
    ka: 'ვინ შეასრულოს დავალება?',
  },
  assign_auto_ceo: {
    en: '⚡ Auto (CEO chooses from enabled)',
    ka: '⚡ ავტომატური (CEO აირჩევს ჩართულებიდან)',
  },
  assign_direct_hint: {
    en: 'Direct mode: skips CEO planning & questions — starts immediately!',
    ka: 'პირდაპირი რეჟიმი: გამოტოვებს CEO-ს დაგეგმვასა და კითხვებს — ეგრევე დაიწყებს!',
  },
  active_agents_roster: {
    en: 'Active Squad (click to enable/disable agents):',
    ka: 'აქტიური გუნდი (დააჭირეთ აგენტის ჩასართავად / გამოსართავად):',
  },
  lean_mode_badge: {
    en: '⚡ Lean Mode (Fast, No Extra Gates)',
    ka: '⚡ გამარტივებული რეჟიმი (სწრაფი, ზედმეტი კითხვების გარეშე)',
  },
  strict_mode_badge: {
    en: '🛡️ Strict Mode (Full Multi-Gate)',
    ka: '🛡️ მკაცრი რეჟიმი (სრული ეტაპებით)',
  },
  role_on: { en: 'ON', ka: 'ჩართ.' },
  role_off: { en: 'OFF', ka: 'გამორთ.' },
} as const

export type TranslationKey = keyof typeof DICT

export function tr(key: TranslationKey, lang: Language = currentLang): string {
  const entry = DICT[key]
  if (!entry) return key
  return entry[lang] || entry.en
}

const WORKSTATION_STATUS_KA: Record<string, string> = {
  Available: 'თავისუფალი',
  Selected: 'შერჩეული',
  Waiting: 'რიგშია',
  Working: 'მუშაობს',
  Completed: 'დასრულდა',
  Failed: 'ჩავარდა',
  Blocked: 'დაბლოკილია',
  Repairing: 'ასწორებს',
}

export function translateWorkstationStatus(status: string, lang: Language = currentLang): string {
  if (lang === 'en') return status
  return WORKSTATION_STATUS_KA[status] || status
}

const ROLE_TITLES_KA: Record<string, string> = {
  ceo: 'აღმასრულებელი დირექტორი (CEO)',
  product: 'პროდუქტის სპეციალისტი',
  ux: 'UX / დიზაინის სპეციალისტი',
  developer: 'პროგრამული ინჟინერი',
  qa: 'ხარისხისა და ტესტირების ინჟინერი',
  research: 'კვლევის სპეციალისტი',
  marketing: 'მარკეტინგის სპეციალისტი',
}

export function translateRoleTitle(role: string, fallbackTitle: string, lang: Language = currentLang): string {
  if (lang === 'en') return fallbackTitle
  const norm = role.toLowerCase().trim()
  return ROLE_TITLES_KA[norm] || fallbackTitle
}

const CEO_PRESENCE_KA: Record<string, string> = {
  'Standing by': 'მოლოდინის რეჟიმში',
  'Receiving objective': 'იღებს დავალებას',
  'Objective ready · Standby': 'დავალება მზადაა · მოლოდინში',
  'Planning objective': 'გეგმავს დავალებას',
  'Planning paused': 'დაგეგმვა დაპაუზებულია',
  'Plan ready · Standby': 'გეგმა მზადაა · მოლოდინში',
  Orchestrating: 'მართავს შესრულებას',
  'Restored · Paused': 'აღდგენილია · დაპაუზებული',
  'Proposal awaiting Founder': 'ელოდება დამფუძნებლის დასტურს',
  'Applying approved patch': 'ასახავს დამტკიცებულ პატჩს',
  'Apply paused': 'ასახვა დაპაუზებულია',
  Completed: 'დასრულდა',
  Blocked: 'დაბლოკილია',
  Failed: 'ჩავარდა',
  'Waiting For Clarification': 'ელოდება დაზუსტებას',
}

export function translateCeoPresence(label: string, lang: Language = currentLang): string {
  if (lang === 'en') return label
  return CEO_PRESENCE_KA[label] || label
}

export function useI18n() {
  const lang = useSyncExternalStore(subscribe, getLanguage, getLanguage)
  return {
    lang,
    setLanguage,
    toggleLanguage,
    t: (key: TranslationKey) => tr(key, lang),
  }
}
