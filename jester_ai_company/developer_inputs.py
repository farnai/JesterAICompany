"""Acyclic Developer Input Contract (Stage 2: DEF-007 & DEF-008).

Single source of truth for Developer work-item upstream prerequisites and
Developer Planning input artifact validation, eliminating duplicated and
contradictory checks between engineering_pipeline.py and service.py.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .core import Artifact, ArtifactInputRef, ArtifactType, ArtifactVerificationError, HandoffPolicyError


DIRECT_OR_ADAPTIVE_CATEGORIES = frozenset({
    "BUG_FIX",
    "bug_fix",
    "SECURITY_SENSITIVE",
    "security_sensitive",
    "SMALL_FEATURE",
    "small_feature",
    "UI_UX_CHANGE",
    "ui_ux_change",
})

UI_UX_CATEGORIES = frozenset({"UI_UX_CHANGE", "ui_ux_change"})

VISUAL_PROTOTYPE_ARTIFACT_TYPES = frozenset({
    ArtifactType.UX_PROTOTYPE.value,
    ArtifactType.DESIGN_CONCEPT.value,
})


class DeveloperInputMode(str, Enum):
    """Canonical upstream input shape for a Developer planning/engineering work item."""
    FULL_FAN_IN = "FULL_FAN_IN"          # Product + UX (+ optional UX visual prototype/concept)
    UX_ONLY = "UX_ONLY"                  # UX only (+ optional UX visual prototype/concept) for UI_UX_CHANGE
    PRODUCT_ONLY = "PRODUCT_ONLY"        # Product only for adaptive small-feature plans without UX
    DIRECT_DEVELOPER = "DIRECT_DEVELOPER"  # Direct developer (BUG_FIX / SECURITY_SENSITIVE, 0..N unique refs)


@dataclass(frozen=True)
class DeveloperUpstreamPlan:
    """Resolved upstream work-item requirements for a Developer macro node."""
    mode: DeveloperInputMode
    require_product: bool
    require_ux: bool
    prod_item: Optional[Any]
    ux_item: Optional[Any]
    missing_roles: Tuple[str, ...]
    allow_direct_developer: bool


@dataclass(frozen=True)
class ValidatedDeveloperInputs:
    """Result of validating Developer planning input artifact references."""
    mode: DeveloperInputMode
    product_artifact: Optional[Artifact]
    ux_artifact: Optional[Artifact]
    ux_prototype_artifact: Optional[Artifact]
    all_artifacts: Tuple[Artifact, ...]


def resolve_developer_upstream_requirements(
    active_plan: Any,
    target_item: Any,
    team_selection: Optional[Dict[str, Any]] = None,
) -> DeveloperUpstreamPlan:
    """Determine exact upstream Product/UX requirements for a Developer work item.

    Breaks the DEF-007/DEF-008 contradiction cleanly:
    - Full feature plans (not direct-allowed) strictly require BOTH Product and UX.
    - UI_UX_CHANGE plans containing UX without Product use UX_ONLY mode (no crash!).
    - Adaptive plans containing Product without UX use PRODUCT_ONLY mode.
    - Direct engineering plans containing neither Product nor UX use DIRECT_DEVELOPER mode.
    - Plans containing BOTH Product and UX always require BOTH (FULL_FAN_IN).
    """
    work_items = list(getattr(active_plan, "work_items", []) or [])
    prod_item = None
    ux_item = None

    for dep_id in getattr(target_item, "depends_on", []) or []:
        dep_w = next((w for w in work_items if w.work_item_id == dep_id), None)
        if dep_w is not None:
            dep_role = (getattr(dep_w, "role", "") or "").strip().lower()
            if dep_role == "product":
                prod_item = dep_w
            elif dep_role == "ux":
                ux_item = dep_w

    all_plan_roles = {(getattr(w, "role", "") or "").strip().lower() for w in work_items}
    has_prod_in_plan = "product" in all_plan_roles
    has_ux_in_plan = "ux" in all_plan_roles

    plan_category = getattr(active_plan, "task_category", None)
    sel_category = team_selection.get("task_category") if isinstance(team_selection, dict) else None
    effective_category = sel_category or plan_category

    is_ui_ux_change = (
        plan_category in UI_UX_CATEGORIES
        or sel_category in UI_UX_CATEGORIES
    )
    is_direct_allowed = (
        bool(getattr(active_plan, "allow_direct_developer", False))
        or bool(isinstance(team_selection, dict) and team_selection.get("allow_direct_developer"))
        or (effective_category in DIRECT_OR_ADAPTIVE_CATEGORIES)
    )

    if has_prod_in_plan and has_ux_in_plan:
        mode = DeveloperInputMode.FULL_FAN_IN
        require_product = True
        require_ux = True
    elif has_ux_in_plan and not has_prod_in_plan and (is_ui_ux_change or is_direct_allowed):
        mode = DeveloperInputMode.UX_ONLY
        require_product = False
        require_ux = True
    elif has_prod_in_plan and not has_ux_in_plan and is_direct_allowed:
        mode = DeveloperInputMode.PRODUCT_ONLY
        require_product = True
        require_ux = False
    elif not has_prod_in_plan and not has_ux_in_plan and is_direct_allowed:
        mode = DeveloperInputMode.DIRECT_DEVELOPER
        require_product = False
        require_ux = False
    else:
        # Strict full-feature default: fail closed requiring both Product and UX
        mode = DeveloperInputMode.FULL_FAN_IN
        require_product = True
        require_ux = True

    missing: List[str] = []
    if require_product and prod_item is None:
        missing.append("product")
    if require_ux and ux_item is None:
        missing.append("ux")

    return DeveloperUpstreamPlan(
        mode=mode,
        require_product=require_product,
        require_ux=require_ux,
        prod_item=prod_item,
        ux_item=ux_item,
        missing_roles=tuple(missing),
        allow_direct_developer=(mode == DeveloperInputMode.DIRECT_DEVELOPER),
    )


def validate_developer_input_artifacts(
    task_id: str,
    input_refs: Sequence[ArtifactInputRef],
    resolved_artifacts: Sequence[Optional[Artifact]],
    *,
    allow_direct: bool = False,
    input_mode: Optional[str] = None,
) -> ValidatedDeveloperInputs:
    """Validate Developer planning input artifact shape according to DeveloperInputContract.

    Supports:
    - FULL_FAN_IN: 1 Product + 1 UX specification + optional 1 UX visual prototype/concept (2 or 3 artifacts).
    - UX_ONLY (UI_UX_CHANGE): 1 UX specification + optional 1 UX visual prototype/concept (1 or 2 artifacts).
    - PRODUCT_ONLY (adaptive): 1 Product specification (1 artifact).
    - DIRECT_DEVELOPER (allow_direct=True): 0..N unique artifacts (no duplicates).
    """
    if len(input_refs) != len(resolved_artifacts):
        raise ValueError("input_refs and resolved_artifacts must have identical length.")

    # 1. Duplicate reference & existence checks (always enforced)
    seen_ids = set()
    artifacts: List[Artifact] = []
    for ref, art in zip(input_refs, resolved_artifacts):
        if ref.artifact_id in seen_ids:
            raise HandoffPolicyError(
                f"Developer planning task '{task_id}' contains duplicate references to artifact '{ref.artifact_id}'."
            )
        seen_ids.add(ref.artifact_id)
        if art is None:
            raise ArtifactVerificationError(
                f"Input artifact '{ref.artifact_id}' could not be found in company state."
            )
        artifacts.append(art)

    # 2. Resolve effective mode
    effective_mode: DeveloperInputMode
    if input_mode:
        try:
            effective_mode = DeveloperInputMode(str(input_mode).strip().upper())
        except ValueError as exc:
            raise HandoffPolicyError(
                f"Developer planning task '{task_id}' specifies invalid developer_input_mode '{input_mode}'."
            ) from exc
    elif allow_direct:
        effective_mode = DeveloperInputMode.DIRECT_DEVELOPER
    else:
        effective_mode = DeveloperInputMode.FULL_FAN_IN

    # Classify artifacts by role and visual prototype type
    product_specs: List[Artifact] = []
    ux_specs: List[Artifact] = []
    ux_prototypes: List[Artifact] = []
    other_artifacts: List[Artifact] = []

    for art in artifacts:
        role = (art.producer_role or "").strip().lower()
        atype = (art.artifact_type or "").strip()
        if atype in VISUAL_PROTOTYPE_ARTIFACT_TYPES:
            ux_prototypes.append(art)
        elif role == "product":
            product_specs.append(art)
        elif role == "ux":
            ux_specs.append(art)
        else:
            other_artifacts.append(art)

    # 3. Mode-specific structural enforcement
    if effective_mode == DeveloperInputMode.DIRECT_DEVELOPER:
        return ValidatedDeveloperInputs(
            mode=effective_mode,
            product_artifact=product_specs[0] if product_specs else None,
            ux_artifact=ux_specs[0] if ux_specs else None,
            ux_prototype_artifact=ux_prototypes[0] if ux_prototypes else None,
            all_artifacts=tuple(artifacts),
        )

    if effective_mode == DeveloperInputMode.UX_ONLY:
        if len(artifacts) not in (1, 2):
            raise HandoffPolicyError(
                f"Developer planning task '{task_id}' in UX_ONLY mode requires 1 UX specification "
                f"(and optional 1 UX prototype/concept), found {len(artifacts)} input artifacts."
            )
        if len(ux_specs) != 1 or len(ux_prototypes) > 1 or product_specs or other_artifacts:
            raise HandoffPolicyError(
                f"Developer planning task '{task_id}' in UX_ONLY mode requires exactly 1 UX specification "
                f"and at most 1 UX visual prototype/concept. Found roles: "
                f"{sorted({(a.producer_role or '').lower() for a in artifacts})}."
            )
        return ValidatedDeveloperInputs(
            mode=effective_mode,
            product_artifact=None,
            ux_artifact=ux_specs[0],
            ux_prototype_artifact=ux_prototypes[0] if ux_prototypes else None,
            all_artifacts=tuple(artifacts),
        )

    if effective_mode == DeveloperInputMode.PRODUCT_ONLY:
        if len(artifacts) != 1 or len(product_specs) != 1:
            raise HandoffPolicyError(
                f"Developer planning task '{task_id}' in PRODUCT_ONLY mode requires exactly 1 Product artifact, "
                f"found {len(artifacts)}."
            )
        return ValidatedDeveloperInputs(
            mode=effective_mode,
            product_artifact=product_specs[0],
            ux_artifact=None,
            ux_prototype_artifact=None,
            all_artifacts=tuple(artifacts),
        )

    # Default: FULL_FAN_IN (1 Product + 1 UX spec + optional 1 UX visual prototype/concept)
    if len(artifacts) not in (2, 3):
        raise HandoffPolicyError(
            f"Developer planning task '{task_id}' requires 2 input artifacts (1 Product, 1 UX) "
            f"or 3 input artifacts (1 Product, 1 UX, 1 UX visual prototype/concept), found {len(artifacts)}."
        )

    if len(product_specs) != 1 or len(ux_specs) != 1 or len(ux_prototypes) > 1 or other_artifacts:
        producer_roles = sorted({(a.producer_role or "").lower() for a in artifacts})
        raise HandoffPolicyError(
            f"Developer planning task '{task_id}' requires exactly one 'product' artifact, one 'ux' specification "
            f"artifact, and at most one optional UX prototype/design concept artifact. Found roles: {producer_roles}."
        )

    return ValidatedDeveloperInputs(
        mode=effective_mode,
        product_artifact=product_specs[0],
        ux_artifact=ux_specs[0],
        ux_prototype_artifact=ux_prototypes[0] if ux_prototypes else None,
        all_artifacts=tuple(artifacts),
    )
