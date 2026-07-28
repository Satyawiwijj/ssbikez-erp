# Spec: Role-Based Permissions Redesign

**Source:** Client corrections report, 2026-07-17, New Correction #11 — "Role-based permissions are not functioning as expected."

**Status:** Draft — needs client sign-off on scope before `/spartan:plan`/`/spartan:build`.

## Problem

Investigation (2026-07-26) confirmed the permission *mechanism* itself works correctly — it is not broken code. The client's complaint is an **architectural limitation**, not a bug:

1. **One role per user.** `accounts.models.User.role` is a single nullable `ForeignKey` to `Role` (accounts/models.py:137). A user who genuinely needs two roles' worth of access (e.g. a cashier who also does accounts-ledger work) cannot be granted both — an admin must either pick one role and manually widen `ModulePermission` rows (which then affects every other user on that role), or the user is simply blocked from the second role's namespaces.
2. **Module-bucket-level, not per-document-type, granularity.** `ModulePermission` (accounts/models.py:415) grants Create/View/Edit/Delete per `(role, module)` pair — e.g. "billing" as a whole. There's no way to say "can create and submit an Invoice, but not Cancel one" or "can view Purchase Orders but not Purchase Invoices" within the same module. The client's item #6 (the 403 "Cancel and amend" lock) and item #11 are related: document-lifecycle actions (submit/cancel/amend) aren't part of the permission matrix at all, only the CRUD verbs are.
3. **No per-user override.** Every permission is role-level. Two users with the identical role always have identical access — there's no way to trust one specific user with an exception (e.g. "this one Sales Executive may also view Reports") without moving them to a different role entirely, which then loses everything else that role's default access implied.

## Current Architecture (for reference)

```
User --FK--> Role --namespace list--> ROLE_PERMISSIONS dict (accounts/permissions.py, hardcoded in code)
                 --CRUD matrix------> ModulePermission rows (role, module) -> can_view/create/edit/delete (DB-backed, admin-editable)

user_owns(user, obj)      -- object-level: does this user own this specific record? (created_by/sales_executive/etc)
user_can_perform(...)     -- module-level: can this role Create/View/Edit/Delete in this module?
require_module_action(m, a) -- view decorator wrapping user_can_perform
get_allowed_namespaces(user) -- namespace-level: can this role open this app at all?
```

Three independent layers already exist (namespace, module-CRUD, object-ownership) — the redesign should extend this layering, not replace it.

## Proposed Design

### 1. Multi-role support

Replace `User.role` (single FK) with `User.roles` (`ManyToManyField(Role)`), keeping `Role` itself unchanged. Effective access = union across all assigned roles at every layer:

- `get_allowed_namespaces(user)` → union of `ROLE_PERMISSIONS[r]` for every `r` in `user.roles.all()`; `'*'` from any role short-circuits to full access (matches existing single-role `'*'` behavior).
- `user_can_perform(user, module, action)` → **most permissive role wins**: if ANY of the user's roles has no `ModulePermission` override (default-allow) or an explicit `True` for that module+action, the user can perform it. Only blocked if EVERY assigned role explicitly denies it.

**Migration:** add `roles` M2M, data-migrate every existing `user.role` value into `user.roles.add(user.role)`, then drop the old `role` FK in a follow-up migration once the app code is fully switched over (two-step, not a single destructive migration).

**Open question for client:** should multi-role be available to all roles, or restricted to specific combinations (e.g. prevent assigning both "Managing Director" and anything else, since `*` already covers everything)?

### 2. Per-document-type, lifecycle-aware permissions

Extend `ModulePermission` granularity from `(role, module)` to `(role, module, document_type)`, where `document_type` is optional (blank = applies to the whole module, matching current behavior — backward compatible default).

Add lifecycle actions alongside the existing CRUD ones, since `DocStatusMixin` (accounts/models.py) already models a Draft → Submitted → Cancelled → Amended lifecycle app-wide:

```python
_ACTION_FIELD = {
    'view': 'can_view', 'create': 'can_create', 'edit': 'can_edit', 'delete': 'can_delete',
    'submit': 'can_submit', 'cancel': 'can_cancel', 'amend': 'can_amend',  # new
}
```

`document_type` values would be the model's own name (e.g. `'Invoice'`, `'PurchaseOrder'`, `'VehicleSalesOrder'`) — a controlled-vocabulary `CharField` populated from a registry, not free text, to keep the admin UI a dropdown rather than error-prone manual entry.

**This directly closes New Correction #6** (the 403 error) as a side effect: once "submit" and "cancel" are real, independently-grantable permissions, a role can be configured to view a submitted document without being able to cancel/amend it, and the 403 becomes a deliberate permission choice surfaced in Module Access admin, not a blanket lock everyone hits the same way.

### 3. Per-user override

New model `UserPermissionOverride`:

```python
class UserPermissionOverride(models.Model):
    user       = models.ForeignKey(User, on_delete=models.CASCADE, related_name='permission_overrides')
    module     = models.CharField(max_length=30, choices=MODULE_CHOICES)
    document_type = models.CharField(max_length=100, blank=True)
    can_view/create/edit/delete/submit/cancel/amend = models.BooleanField(null=True, blank=True)
    # null = "no override, defer to role", True/False = explicit grant/deny for THIS user only
```

Resolution order (most specific wins): `UserPermissionOverride` (if a non-null flag exists) → `ModulePermission` across the user's roles (most permissive) → hardcoded `ROLE_PERMISSIONS` namespace default.

### Admin UI impact

`Admin → Module Access` (existing screen) needs:
- A document-type column/filter when editing a module's permissions (optional, defaults to "whole module" if left blank)
- New Submit/Cancel/Amend checkbox columns alongside the existing Display/Edit/Create/Delete ones
- A new per-user override screen, likely nested under the user's own edit page rather than a standalone list (overrides are inherently tied to one user)

## Out of Scope (for this spec)

- Rewriting `user_owns` (object-level ownership) — not mentioned as broken, no evidence it needs to change.
- Changing `MANAGEMENT_ROLES` bypass logic.
- Retroactively auditing every view for missing `@require_module_action`/`@login_required` decorators — flagged as a separate, unaudited risk in the original investigation; worth a dedicated pass but not part of this redesign's scope.

## Next Step

This is architecture-scale (schema changes across `User`, new models, admin UI, and every call site of `user_can_perform`/`require_module_action` needs the new `document_type` parameter threaded through — likely 15-25 call sites based on `require_module_action` usage seen across `billing/views.py` alone). Recommend `/spartan:plan` once the open question above (multi-role scope) is answered, then build in phases: (1) multi-role, (2) document-type + lifecycle actions, (3) per-user override — each independently shippable and testable.
