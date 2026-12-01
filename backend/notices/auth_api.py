from notices.customer_permissions import IsActiveCustomer

from notices.api_throttles import (
    CustomerLoginThrottle,
    CustomerRegistrationThrottle,
    CustomerCSRFThrottle,
)

from django.contrib.auth import (
    authenticate,
    login,
    logout,
)

from django.db import IntegrityError, transaction
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect

from rest_framework import status
from rest_framework.authentication import (
    SessionAuthentication,
)
from rest_framework.permissions import (
    AllowAny,
    IsAuthenticated,
)
from rest_framework.response import Response
from rest_framework.views import APIView

from notices.auth_serializers import (
    CustomerRegistrationSerializer,
    CustomerLoginSerializer,
    CustomerProfileSerializer,
)


class CustomerCSRFView(APIView):

    throttle_classes = [CustomerCSRFThrottle]


    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):

        return Response(
            {
                "csrf_token": get_token(request),
            },
            headers={"Cache-Control": "no-store"},
        )


@method_decorator(csrf_protect, name="dispatch")
class CustomerRegistrationView(APIView):

    throttle_classes = [CustomerRegistrationThrottle]


    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):

        serializer = CustomerRegistrationSerializer(
            data=request.data
        )

        serializer.is_valid(
            raise_exception=True
        )

        try:

            with transaction.atomic():

                user = serializer.save()

        except IntegrityError:

            return Response(
                {"error": "Unable to register account."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "message": "Registration successful.",
                "user": CustomerProfileSerializer(user).data,
            },
            status=status.HTTP_201_CREATED,
            headers={"Cache-Control": "no-store"},
        )


@method_decorator(csrf_protect, name="dispatch")
class CustomerLoginView(APIView):

    throttle_classes = [CustomerLoginThrottle]


    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):

        serializer = CustomerLoginSerializer(
            data=request.data
        )

        serializer.is_valid(
            raise_exception=True
        )

        user = authenticate(
            request=request,
            **serializer.validated_data,
        )

        if (
            user is None
            or not user.is_active
            or user.is_staff
            or user.is_superuser
        ):

            return Response(
                {"error": "Invalid login credentials."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        login(request, user)

        return Response(
            {
                "message": "Login successful.",
                "user": CustomerProfileSerializer(user).data,
                "csrf_token": get_token(request),
            },
            headers={"Cache-Control": "no-store"},
        )


@method_decorator(csrf_protect, name="dispatch")
class CustomerLogoutView(APIView):

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):

        logout(request)

        return Response(
            {"message": "Logout successful."},
            headers={"Cache-Control": "no-store"},
        )


class CustomerProfileView(APIView):

    permission_classes = [IsActiveCustomer]


    authentication_classes = [SessionAuthentication]

    def get(self, request):

        user = request.user

        if (
            not user.is_active
            or user.is_staff
            or user.is_superuser
        ):

            return Response(
                {"error": "Customer access required."},
                status=status.HTTP_403_FORBIDDEN,
            )

        return Response(
            CustomerProfileSerializer(user).data,
            headers={"Cache-Control": "no-store"},
        )
