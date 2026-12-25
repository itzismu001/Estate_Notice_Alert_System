"""Session authentication for authorized internal staff."""

from django.contrib.auth import authenticate, login, logout
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect

from rest_framework import serializers, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny, BasePermission
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView


class InternalLoginThrottle(AnonRateThrottle):

    scope = "internal_login"
    rate = "10/min"


class InternalCSRFThrottle(AnonRateThrottle):

    scope = "internal_csrf"
    rate = "60/min"


class IsActiveStaff(BasePermission):

    message = "An active staff account is required."

    def has_permission(self, request, view):

        user = request.user

        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.is_staff
        )


class InternalLoginSerializer(serializers.Serializer):

    username = serializers.CharField(max_length=150)

    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        max_length=4096,
    )


def staff_profile(user):

    return {
        "id": user.pk,
        "username": user.get_username(),
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "is_staff": user.is_staff,
        "is_superuser": user.is_superuser,
    }


def private_response(data, status_code=200):

    return Response(
        data,
        status=status_code,
        headers={"Cache-Control": "no-store"},
    )


class InternalCSRFView(APIView):

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [InternalCSRFThrottle]

    def get(self, request):

        return private_response({
            "csrf_token": get_token(request),
        })


@method_decorator(csrf_protect, name="dispatch")
class InternalLoginView(APIView):

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [InternalLoginThrottle]

    def post(self, request):

        serializer = InternalLoginSerializer(
            data=request.data,
        )

        serializer.is_valid(raise_exception=True)

        user = authenticate(
            request=request,
            **serializer.validated_data,
        )

        if (
            user is None
            or not user.is_active
            or not user.is_staff
        ):
            return private_response(
                {"error": "Invalid login credentials."},
                status.HTTP_401_UNAUTHORIZED,
            )

        login(request, user)

        return private_response({
            "message": "Administrator login successful.",
            "user": staff_profile(user),
            "csrf_token": get_token(request),
        })


class InternalProfileView(APIView):

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsActiveStaff]

    def get(self, request):

        return private_response({
            "user": staff_profile(request.user),
            "csrf_token": get_token(request),
        })


@method_decorator(csrf_protect, name="dispatch")
class InternalLogoutView(APIView):

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsActiveStaff]

    def post(self, request):

        logout(request)

        return private_response({
            "message": "Logout successful.",
        })
