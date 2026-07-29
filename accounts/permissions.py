"""
Role-based access control for SSBikez ERP.

Maps role names (as stored in accounts.Role.role_name) to the list of
URL namespaces (Django app namespaces) the role is allowed to access.

A '*' value grants access to every namespace.
"""

ROLE_PERMISSIONS = {
    'Managing Director': ['*'],
    'Sales Manager':     ['sales', 'customers', 'customer_vehicles', 'billing', 'rto', 'vas', 'accounts', 'used_vehicles'],
    'Sales Executive':   ['sales', 'customers', 'customer_vehicles', 'accounts', 'used_vehicles'],
    'Cashier':           ['billing', 'rto', 'customers', 'sales', 'vas', 'accounts', 'used_vehicles'],
    'Accounts':          ['billing', 'rto', 'accounts'],
    'Spares':            ['spares', 'masters', 'accounts'],
    'CRE Telecaller':    ['service', 'customer_vehicles', 'accounts', 'used_vehicles'],
    # 'CRE' is a distinct DB role from 'CRE Telecaller' (confirmed live: at least one real user,
    # divya.cre, is assigned 'CRE' specifically) but had no entry here at all -- that user was
    # 403'd from every namespace except the 2 public account pages. Found live during the
    # end-to-end audit, not anticipated. Same permissions as CRE Telecaller, since the role names
    # and intended job function are clearly the same.
    'CRE':               ['service', 'customer_vehicles', 'accounts', 'used_vehicles'],
    'Supervisor':        ['service', 'accounts', 'used_vehicles'],
    'Floor Supervisor':  ['service', 'spares', 'accounts', 'used_vehicles'],
    'Service Advisor':   ['service', 'spares', 'customer_vehicles', 'accounts', 'used_vehicles'],
    'Service Billing':   ['service', 'billing', 'spares', 'accounts', 'used_vehicles'],
    'Service Manager':   ['service', 'spares', 'customer_vehicles', 'accounts', 'used_vehicles'],
}


# Namespaces that should never be blocked (login, logout, OTP, password reset, etc)
ALWAYS_ALLOWED_NAMESPACES = {'admin'}


def effective_roles(user):
    """Every Role this user effectively holds -- the primary `user.role`
    (legacy single FK, kept for full backward compatibility) plus any
    additional roles in the `user.roles` many-to-many (DEVIATIONS.md:
    reference's User.roles is a Table of Has Role rows -- any user can
    hold several roles at once, effective permissions being the union of
    all of them). A single-role user (the overwhelming common case, and
    every user that existed before this field was added) has an empty
    `roles` M2M and this returns exactly {user.role}, identical to the
    old single-role behavior."""
    if not user or not user.is_authenticated:
        return set()
    roles = set(user.roles.all())
    if user.role_id:
        roles.add(user.role)
    return roles


def get_allowed_namespaces(user):
    """Return the list of namespaces the given user may access -- the
    union of every effective role's namespace list."""
    if not user or not user.is_authenticated:
        return []
    if user.is_superuser:
        return ['*']
    namespaces = set()
    for role in effective_roles(user):
        namespaces.update(ROLE_PERMISSIONS.get(role.role_name, []))
    return list(namespaces)


def user_can_access(user, namespace):
    """Return True if the user can access the given URL namespace."""
    allowed = get_allowed_namespaces(user)
    if '*' in allowed:
        return True
    return namespace in allowed


# ---------------------------------------------------------------------------
# Object-level (IDOR) checks
#
# Namespace checks above only gate "can this role open this app at all".
# These helpers gate "can this specific user mutate this specific record" —
# used on edit/delete views for records that carry an owner field
# (created_by / sales_executive / service_advisor / etc).
# ---------------------------------------------------------------------------

# Roles trusted to manage records they didn't personally create.
MANAGEMENT_ROLES = {
    'Managing Director', 'Sales Manager', 'Floor Supervisor',
    'Service Manager', 'Supervisor',
}

# Owner fields checked, in order, across the various models in this app.
_OWNER_FIELDS = ('created_by', 'sales_executive', 'service_advisor', 'assigned_to')


def user_is_manager(user):
    """True for superusers and roles trusted to manage everyone's records --
    true if ANY of the user's effective roles is a management role (union,
    same as get_allowed_namespaces above)."""
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    return any(role.role_name in MANAGEMENT_ROLES for role in effective_roles(user))


def user_owns(user, obj):
    """
    True if `user` may mutate `obj`.

    Managers always pass. Otherwise, true if `user` matches any populated
    owner field on `obj`. If `obj` has none of the recognised owner fields
    at all, there's no ownership concept for that model — fall back to True
    (the namespace-level role gate already covers it).
    """
    if user_is_manager(user):
        return True
    has_owner_field = False
    for field in _OWNER_FIELDS:
        if hasattr(obj, f'{field}_id'):
            has_owner_field = True
            if getattr(obj, f'{field}_id') == user.pk:
                return True
    return not has_owner_field


# ---------------------------------------------------------------------------
# Module-level Create/Read/Edit/Delete permission matrix
#
# Layered on top of the namespace-level ROLE_PERMISSIONS check above: that
# gate decides "can this role open this app at all"; ModulePermission rows
# (managed from Admin -> Module Access) narrow it further to "can this role
# Create/Edit/Delete within a specific module" — matching the reference
# ERP's per-role permission matrix (Display/Edit/Create/Delete checkboxes).
# ---------------------------------------------------------------------------

_ACTION_FIELD = {
    'view':   'can_view',
    'create': 'can_create',
    'edit':   'can_edit',
    'delete': 'can_delete',
    'submit': 'can_submit',
    'cancel': 'can_cancel',
}


def user_can_perform(user, module, action):
    """
    True if `user` may perform `action`
    ('view'/'create'/'edit'/'delete'/'submit'/'cancel') within `module`
    (a ModulePermission.MODULE_CHOICES key). Reference: DocPerm grants
    submit/cancel as permissions distinct from edit -- previously every
    DocStatusMixin submit()/cancel() action in this app was gated only by
    the same 'edit' flag as an ordinary field edit.

    Superusers always pass. Absence of a ModulePermission row for a given
    role + module means "allowed" for that role (only an explicit False
    on the matching field narrows access) — consistent with
    can_see_module. For a multi-role user, permission is granted if ANY
    effective role grants it (union — same most-permissive-wins model as
    get_allowed_namespaces/user_is_manager above): a role with no
    override row, or an override explicitly True, wins over another role
    that explicitly denies.
    """
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True

    from accounts.models import ModulePermission, UserModulePermission
    field = _ACTION_FIELD.get(action, 'can_view')

    # Reference: User.module_profile/block_modules -- a per-user override
    # takes ABSOLUTE PRECEDENCE over the role-based result, independent of
    # which role(s) the user holds (DEVIATIONS.md: temporarily block one
    # Sales Executive from billing without touching the whole role).
    user_override = UserModulePermission.objects.filter(user=user, module=module).first()
    if user_override is not None:
        return getattr(user_override, field, True)

    roles = effective_roles(user)
    if not roles:
        return False
    for role in roles:
        override = ModulePermission.objects.filter(role=role, module=module).first()
        if override is None or getattr(override, field, True):
            return True
    return False


def user_can_perform_on_object(user, module, action, obj):
    """
    Object-aware variant of user_can_perform(): also enforces
    ModulePermission.if_owner (reference: DocPerm's if_owner flag) when
    any of the user's effective-role overrides for this module has it
    set -- restricting them to only records they personally own, checked
    via the existing user_owns() ownership helper above (DEVIATIONS.md:
    if_owner was recorded on ModulePermission but never actually wired
    into any permission check).

    Superusers and managers (user_is_manager) bypass if_owner, same as
    user_owns() already does for its other callers -- a management role
    with if_owner checked would be a contradictory configuration, not a
    real restriction to honor.
    """
    if not user_can_perform(user, module, action):
        return False
    if user.is_superuser or user_is_manager(user):
        return True

    from accounts.models import ModulePermission
    roles = effective_roles(user)
    # if_owner applies only if EVERY effective role that has an override
    # row for this module sets it -- a role with no override, or one that
    # explicitly leaves if_owner unset, grants unrestricted access for
    # that role, and the union (most-permissive-wins) already established
    # by user_can_perform applies here too.
    restricting_roles = [
        ModulePermission.objects.filter(role=role, module=module).first()
        for role in roles
    ]
    restricting_roles = [r for r in restricting_roles if r is not None]
    if not restricting_roles:
        return True
    if any(not r.if_owner for r in restricting_roles):
        return True
    return user_owns(user, obj)


def require_module_action(module, action):
    """
    View decorator: 403s unless user_can_perform(request.user, module, action).
    Use on create/update/delete views to enforce the Module Access matrix
    at the action level, beyond the namespace-level @login_required gate.
    """
    from functools import wraps
    from django.http import HttpResponseForbidden

    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if not user_can_perform(request.user, module, action):
                return HttpResponseForbidden(
                    f'<h1>403 — Access Denied</h1><p>Your role does not have '
                    f'"{action}" permission for this module.</p>'
                )
            return view_func(request, *args, **kwargs)
        return wrapped
    return decorator
