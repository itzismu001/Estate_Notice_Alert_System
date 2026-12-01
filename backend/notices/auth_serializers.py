from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import (
    validate_password,
)
from django.core.exceptions import (
    ValidationError as DjangoValidationError,
)

from rest_framework import serializers


User = get_user_model()


class CustomerRegistrationSerializer(serializers.Serializer):

    username = serializers.CharField(
        max_length=150,
        validators=[
            User._meta.get_field("username").validators[0]
        ],
    )

    email = serializers.EmailField(
        max_length=254,
        required=True,
    )

    password = serializers.CharField(
        write_only=True,
        min_length=8,
        max_length=128,
        trim_whitespace=False,
    )

    confirm_password = serializers.CharField(
        write_only=True,
        max_length=128,
        trim_whitespace=False,
    )

    def validate(self, attrs):

        if attrs["password"] != attrs["confirm_password"]:

            raise serializers.ValidationError({
                "confirm_password": "Passwords do not match."
            })

        user = User(
            username=attrs["username"],
            email=attrs["email"],
        )

        try:

            validate_password(
                attrs["password"],
                user=user,
            )

        except DjangoValidationError as exc:

            raise serializers.ValidationError({
                "password": list(exc.messages)
            })

        return attrs

    def create(self, validated_data):

        validated_data.pop("confirm_password")

        return User.objects.create_user(
            **validated_data,
            is_staff=False,
            is_superuser=False,
        )


class CustomerLoginSerializer(serializers.Serializer):

    username = serializers.CharField(
        max_length=150,
    )

    password = serializers.CharField(
        write_only=True,
        max_length=128,
        trim_whitespace=False,
    )


class CustomerProfileSerializer(serializers.ModelSerializer):

    class Meta:

        model = User

        fields = (
            "id",
            "username",
            "email",
        )

        read_only_fields = fields
