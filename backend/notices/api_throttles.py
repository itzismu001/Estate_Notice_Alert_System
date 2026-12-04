"""Rate limits for customer-facing API endpoints."""

from rest_framework.throttling import (
    AnonRateThrottle,
    UserRateThrottle,
)


class CustomerLoginThrottle(AnonRateThrottle):

    scope = "customer_login"
    rate = "10/min"


class CustomerRegistrationThrottle(AnonRateThrottle):

    scope = "customer_registration"
    rate = "5/hour"


class CustomerSearchThrottle(UserRateThrottle):

    scope = "customer_search"
    rate = "60/min"


class CustomerDetailThrottle(UserRateThrottle):

    scope = "customer_detail"
    rate = "120/min"


class CustomerCSRFThrottle(AnonRateThrottle):

    scope = "customer_csrf"
    rate = "60/min"
