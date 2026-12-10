"""Role based access control for the administrator area (enforced on the server)."""

PERMISSIONS = {
    "dashboard.view": "View the admin overview",
    "users.view": "View members and their profiles",
    "users.manage": "Suspend / reactivate members, review parental consent",
    "users.create": "Add new users",
    "levels.manage": "Create, edit, publish and unpublish levels",
    "questions.manage": "Manage the question bank",
    "tests.manage": "Create and publish mock tests",
    "notifications.manage": "Send and review notifications",
    "feedback.view": "View feedback and ratings",
    "reports.view": "Use Reports & Export",
    "analytics.view": "View the Analytics dashboard",
    "admins.manage": "Manage administrators and permissions (Super Admin only)",
    "logs.view": "View the activity log",
}

ALL_PERMISSIONS = list(PERMISSIONS)
SUPER_ONLY = {"admins.manage"}

ROLES = {
    "super_admin": "Super Admin",
    "manager": "Manager",
    "limited": "Limited Access Admin",
}

# Starting points shown when a Super Admin creates an account; each member's list is then editable.
ROLE_DEFAULTS = {
    "super_admin": ALL_PERMISSIONS,
    "manager": ["dashboard.view", "users.view", "users.manage", "users.create", "levels.manage", "questions.manage",
                "tests.manage", "notifications.manage", "feedback.view", "reports.view", "analytics.view", "logs.view"],
    "limited": ["dashboard.view"],
}

# Permissions given to members that existed under the old admin/analyst/support roles.
LEGACY_PERMISSIONS = {
    "admin": ROLE_DEFAULTS["manager"],
    "analyst": ["dashboard.view", "users.view", "feedback.view", "reports.view", "analytics.view"],
    "support": ["dashboard.view", "users.view", "notifications.manage", "feedback.view"],
}


def effective_permissions(role, explicit):
    if role == "super_admin":
        return list(ALL_PERMISSIONS)
    allowed = [p for p in (explicit or []) if p in PERMISSIONS and p not in SUPER_ONLY]
    return allowed
