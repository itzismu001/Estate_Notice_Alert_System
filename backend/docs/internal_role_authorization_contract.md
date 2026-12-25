# EstateGuard — Internal Role Authorization

## Roles

- OWNER: protected technical system owner.
- MANAGER: business administration and final approvals.
- EMPLOYEE: restricted operational work.

## Role service

companies.services.internal_roles

Available functions and constants:

- get_internal_role(user)
- ROLE_OWNER
- ROLE_MANAGER
- ROLE_EMPLOYEE

## API authorization

companies.internal_permissions

- IsInternalMember
- IsInternalManager
- InternalActionPermission
- has_internal_permission(user, permission)

Manager-only operations must use explicit authorization.

Employees cannot perform final notice approvals,
property match confirmation, monitoring activation,
alert withdrawal or notification consent changes.

## Access boundary

companies.access_boundary.InternalAccessBoundaryMiddleware

Non-owner internal accounts may access only explicitly
secured API views.

Before enabling monitoring and reporting APIs for these
roles, validate each endpoint's authorization policy and
add its named API view class to the secured view list.

Avoid broadly allowlisting generic function-based view
wrapper classes or entire URL prefixes.

Staff Basic authentication is restricted to System Owners.

## Background services

Celery collection, monitoring, recovery and notification
delivery are independent of administrator login sessions.

System tasks must retain their existing eligibility,
consent and evidence validation requirements.

## Group configuration

python manage.py setup_internal_roles

The command defaults to dry-run mode.

python manage.py setup_internal_roles --apply

## Registration

POST /api/v1/internal/auth/register/

Registration requires a valid, single-use, email-bound
invitation. The server assigns the role from the invitation.

System Owners may invite Managers and Employees.
Managers may invite Employees only.

No invited account receives superuser privileges.

## Remaining integration

- Secure monitoring, review and reporting endpoints.
- Employee draft submission and approval workflow.
- Archive and restore operations.
- Role-aware frontend navigation.
- Review and disable unused customer registration routes.
- Combined regression and production security validation.

Real notification delivery must remain disabled until
combined integration testing is complete.
