import re

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from rest_framework import serializers

from .errors import Problem
from .models import MAX_QUANTITY


class DeliveryAddress(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    email = serializers.EmailField(max_length=254)
    phone = serializers.CharField(max_length=25)
    street = serializers.CharField(max_length=250)
    city = serializers.CharField(max_length=100)
    state = serializers.CharField(max_length=100)
    pin = serializers.RegexField(r"^[1-9][0-9]{5}\Z")
    landmark = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    country = serializers.ChoiceField(choices=["IN"], default="IN")

    def validate_email(self, value):
        return value.lower()

    def validate_phone(self, value):
        normalized = re.sub(r"[ ()-]", "", value)
        match = re.fullmatch(r"(?:\+91|0)?([6-9][0-9]{9})", normalized)
        if not match:
            raise serializers.ValidationError("Enter a valid Indian mobile number.")
        return "+91" + match[1]


class QuoteInput(serializers.Serializer):
    address = DeliveryAddress(required=False)
    address_id = serializers.UUIDField(required=False)

    def validate(self, attrs):
        if len(attrs) != 1:
            raise serializers.ValidationError("Provide one delivery address or saved address ID.")
        return attrs


class QuantityInput(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1, max_value=MAX_QUANTITY)


class AddLineInput(QuantityInput):
    variant_id = serializers.UUIDField()


class PromoInput(serializers.Serializer):
    code = serializers.RegexField(r"^[A-Za-z0-9_-]{1,40}\Z")


class OrderInput(serializers.Serializer):
    quote_id = serializers.UUIDField()


class PaymentInput(serializers.Serializer):
    razorpay_order_id = serializers.RegexField(r"^order_[A-Za-z0-9]{1,70}\Z")
    razorpay_payment_id = serializers.RegexField(r"^pay_[A-Za-z0-9]{1,70}\Z")
    razorpay_signature = serializers.RegexField(r"^[a-f0-9]{64}\Z")


class EmailInput(serializers.Serializer):
    email = serializers.EmailField(max_length=254)

    def validate_email(self, value):
        return value.lower()


class CredentialsInput(EmailInput):
    password = serializers.CharField(max_length=128, trim_whitespace=False, write_only=True)


class TokenInput(serializers.Serializer):
    token = serializers.RegexField(r"^[A-Za-z0-9_-]{43}\Z")


class PasswordTokenInput(TokenInput):
    password = serializers.CharField(max_length=128, trim_whitespace=False, write_only=True)


def checked_password(password, user):
    try:
        validate_password(password, user)
    except ValidationError as exc:
        raise Problem("invalid_password", "Choose a stronger password.", fields={"password": exc.messages}) from None


def payload(serializer_class, request):
    serializer = serializer_class(data=request.data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data
