from collections.abc import Mapping

from django.core.exceptions import ValidationError
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect

from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from companies.internal_auth import private_response

from companies.services.internal_invitations import (
    RegistrationRejected,
    redeem_invitation,
)


class InternalRegistrationThrottle(AnonRateThrottle):
    scope = "internal_registration"
    rate = "5/min"


class InternalRegistrationSerializer(serializers.Serializer):

    first_name = serializers.CharField(max_length=150)

    last_name = serializers.CharField(
        max_length=150,
        required=False,
        allow_blank=True,
        default="",
    )

    email = serializers.EmailField(max_length=254)

    username = serializers.CharField(max_length=150)

    password = serializers.CharField(
        min_length=12,
        max_length=128,
        trim_whitespace=False,
        write_only=True,
    )

    password_confirm = serializers.CharField(
        min_length=12,
        max_length=128,
        trim_whitespace=False,
        write_only=True,
    )

    invitation_code = serializers.CharField(
        max_length=128,
        write_only=True,
    )

    def to_internal_value(self, data):

        if not isinstance(data, Mapping):
            return super().to_internal_value(data)

        unknown = set(data) - set(self.fields)

        if unknown:
            raise serializers.ValidationError({
                field: "Unexpected registration field."
                for field in sorted(unknown)
            })

        return super().to_internal_value(data)


@method_decorator(csrf_protect, name="dispatch")
class InternalRegistrationView(APIView):

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [InternalRegistrationThrottle]

    def post(self, request):

        serializer = InternalRegistrationSerializer(
            data=request.data,
        )

        if not serializer.is_valid():
            return private_response(
                serializer.errors,
                status.HTTP_400_BAD_REQUEST,
            )

        try:
            redeem_invitation(
                **serializer.validated_data
            )

        except RegistrationRejected as exc:
            return private_response(
                {"error": str(exc)},
                status.HTTP_400_BAD_REQUEST,
            )

        except ValidationError as exc:
            return private_response(
                {"error": " ".join(exc.messages)},
                status.HTTP_400_BAD_REQUEST,
            )

        return private_response(
            {
                "message": (
                    "Account created successfully. "
                    "Please sign in."
                )
            },
            status.HTTP_201_CREATED,
        )
