from urllib.parse import urlsplit

from django import forms
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserChangeForm, UserCreationForm
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone

from .accounts import send_link
from .errors import Problem
from .models import (
    AccessToken, Category, CheckoutAttempt, Order, OrderLine, OutboxEmail, Payment, Product, ProductImage,
    Promo, Refund, Shipment, ShippingRate, StockAdjustment, StorePolicy, User, Variant, WebhookEvent,
)
from .payments import request_refund, return_stock, ship_order


class EmailUserCreationForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("email",)


class EmailUserChangeForm(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = User


@admin.register(User)
class ValoroUserAdmin(UserAdmin):
    add_form = EmailUserCreationForm
    form = EmailUserChangeForm
    ordering = ("email",)
    search_fields = ("email",)
    list_display = ("email", "verified_at", "is_staff", "is_active")
    fieldsets = (
        (None, {"fields": ("email", "password", "verified_at")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = ((None, {"fields": ("email", "password1", "password2")}),)


class ImageInline(admin.TabularInline):
    model = ProductImage
    extra = 0


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "active", "position")
    list_filter = ("category", "active")
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [ImageInline]


@admin.register(Variant)
class VariantAdmin(admin.ModelAdmin):
    list_display = ("sku", "product", "price", "stock", "reserved", "active")
    search_fields = ("sku", "product__name")
    readonly_fields = ("stock", "reserved")

    def save_model(self, request, obj, form, change):
        if change:
            current = Variant.objects.select_for_update().get(pk=obj.pk)
            obj.stock, obj.reserved = current.stock, current.reserved
        super().save_model(request, obj, form, change)


class ShippingForm(forms.ModelForm):
    pin = forms.RegexField(r"^[1-9][0-9]{5}\Z")

    class Meta:
        model = ShippingRate
        fields = "__all__"


@admin.register(ShippingRate)
class ShippingAdmin(admin.ModelAdmin):
    form = ShippingForm
    list_display = ("pin", "amount", "active")
    search_fields = ("pin",)


@admin.register(StorePolicy)
class StorePolicyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return not StorePolicy.objects.exists() and super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False


class ReadOnlyAdmin(admin.ModelAdmin):
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class AdjustmentForm(forms.ModelForm):
    class Meta:
        model = StockAdjustment
        fields = ("variant", "delta", "reason")

    def clean(self):
        data = super().clean()
        variant, delta = data.get("variant"), data.get("delta")
        if variant and delta is not None:
            variant = Variant.objects.select_for_update().get(pk=variant.pk)
            if delta == 0 or not variant.reserved <= variant.stock + delta <= 2_147_483_647:
                raise forms.ValidationError("The adjustment must be nonzero and leave enough stock for existing reservations.")
            data["variant"] = variant
        return data


@admin.register(StockAdjustment)
class StockAdmin(ReadOnlyAdmin):
    form = AdjustmentForm
    fields = ("variant", "delta", "reason")
    list_display = ("variant", "delta", "reason", "order", "actor", "created_at")

    def has_add_permission(self, request):
        return request.user.has_perm("commerce.manage_inventory")

    def save_model(self, request, obj, form, change):
        variant = form.cleaned_data["variant"]
        variant.stock += obj.delta
        variant.save(update_fields=["stock"])
        obj.actor = request.user
        super().save_model(request, obj, form, change)


class OrderLineInline(admin.TabularInline):
    model = OrderLine
    extra = 0
    can_delete = False
    fields = ("name", "sku", "size", "quantity", "unit_price", "discount", "tax")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


class ReasonForm(forms.Form):
    reason = forms.CharField(max_length=250, widget=forms.Textarea)


class EmptyOperationForm(forms.Form):
    pass


class ShipmentForm(forms.Form):
    courier = forms.CharField(max_length=80)
    tracking_number = forms.CharField(max_length=80)
    tracking_url = forms.URLField(required=False, assume_scheme="https")

    def clean_tracking_url(self):
        value = self.cleaned_data["tracking_url"]
        if value and (urlsplit(value).scheme != "https" or urlsplit(value).username is not None):
            raise forms.ValidationError("Use a public HTTPS tracking link.")
        return value


@transaction.atomic
def resolve_capture_hold(ref):
    order = Order.objects.select_for_update().get(pk=ref)
    extra_payments = order.payments.filter(status__in=["captured", "refunded"]).exclude(pk=order.primary_payment_id)
    processed = Refund.objects.filter(payment__in=extra_payments, status="processed").values("payment_id")
    if order.exception != "additional_capture" or extra_payments.exclude(pk__in=processed).exists():
        raise Problem("capture_hold", "Resolve all additional captures before clearing this hold.", 409)
    order.exception = ""
    order.save(update_fields=["exception"])


@transaction.atomic
def resend_guest_link(ref):
    order = Order.objects.select_for_update().get(pk=ref)
    if not order.guest:
        raise Problem("not_guest_order", "This order was created by a signed-in customer.", 409)
    AccessToken.objects.filter(order=order, kind="guest", revoked_at=None).update(revoked_at=timezone.now())
    send_link(order.address["email"], "guest", "guest-order", 168, order=order)


@admin.register(Order)
class OrderAdmin(ReadOnlyAdmin):
    list_display = ("ref", "payment_state", "reservation", "exception", "created_at")
    list_filter = ("payment_state", "reservation", "created_at")
    search_fields = ("ref", "primary_payment_id")
    fields = ("ref", "user", "address", "breakdown", "payment_state", "reservation", "exception",
              "primary_payment_id", "reserved_until", "created_at", "paid_at")
    readonly_fields = fields
    inlines = [OrderLineInline]
    change_form_template = "admin/commerce/order/change_form.html"
    operations = {
        "refund": ("Request full refund", "commerce.issue_refund", ReasonForm, request_refund),
        "ship": ("Record shipment", "commerce.add_shipment", ShipmentForm, ship_order),
        "restock": ("Record returned stock", "commerce.manage_inventory", ReasonForm, return_stock),
        "resolve-capture": ("Clear additional capture hold", "commerce.issue_refund", ReasonForm, resolve_capture_hold),
        "guest-link": ("Send a new guest order link", "commerce.change_order", EmptyOperationForm, resend_guest_link),
    }

    def get_urls(self):
        return [path("<uuid:ref>/operation/<slug:operation>/", self.admin_site.admin_view(self.operate),
                     name="commerce_order_operate")] + super().get_urls()

    def render_change_form(self, request, context, *args, **kwargs):
        order = context["original"]
        context["order_operations"] = [
            (label, reverse("admin:commerce_order_operate", args=[order.pk, action]))
            for action, (label, permission, _, _) in self.operations.items()
            if request.user.has_perm(permission)
        ] if order else []
        return super().render_change_form(request, context, *args, **kwargs)

    def operate(self, request, ref, operation):
        order = get_object_or_404(Order, pk=ref)
        if operation not in self.operations or not self.has_view_permission(request, order):
            raise PermissionDenied
        label, permission, form_class, handler = self.operations[operation]
        if not request.user.has_perm(permission):
            raise PermissionDenied
        form = form_class(request.POST if request.method == "POST" else None)
        if form.is_valid():
            try:
                fields = dict(form.cleaned_data)
                if operation in {"refund", "restock"}:
                    fields["actor"] = request.user
                if operation == "resolve-capture":
                    handler(ref)
                else:
                    handler(ref, **fields)
            except Problem as error:
                form.add_error(None, error.detail["message"])
            else:
                reason = form.cleaned_data.get("reason")
                self.log_change(request, order, f"{label}: {reason}" if reason else label)
                self.message_user(request, f"{label} saved.", messages.SUCCESS)
                return redirect("admin:commerce_order_change", ref)
        return TemplateResponse(request, "admin/commerce/order/operation.html", {
            **self.admin_site.each_context(request), "title": label, "order": order, "form": form,
        })


@admin.action(description="Retry selected unfinished jobs")
def retry_jobs(modeladmin, request, queryset):
    if not request.user.is_superuser:
        raise PermissionDenied
    now = timezone.now()
    queryset.filter(Q(lease_until=None) | Q(lease_until__lte=now)).update(retries=0, next_check=now, lease_until=None)


class JobAdmin(ReadOnlyAdmin):
    actions = [retry_jobs]

    def get_actions(self, request):
        return super().get_actions(request) if request.user.is_superuser else {}


@admin.register(WebhookEvent)
class EventAdmin(JobAdmin):
    list_display = ("id", "kind", "processed_at", "retries", "last_error")
    search_fields = ("id", "provider_order", "payment", "refund")


@admin.register(CheckoutAttempt)
class AttemptAdmin(JobAdmin):
    list_display = ("id", "order", "provider_id", "status", "retries", "last_error")
    search_fields = ("provider_id", "order__ref")


@admin.register(Refund)
class RefundAdmin(JobAdmin):
    list_display = ("id", "payment", "provider_id", "status", "amount", "actor", "retries", "last_error")


@admin.register(OutboxEmail)
class OutboxAdmin(JobAdmin):
    exclude = ("body",)
    list_display = ("id", "subject", "sent_at", "retries")


@admin.register(AccessToken)
class TokenAdmin(ReadOnlyAdmin):
    exclude = ("digest",)
    list_display = ("kind", "order", "expires_at", "used_at", "revoked_at")

    @admin.action(permissions=["change"], description="Revoke selected order links")
    def revoke_order_links(self, request, queryset):
        queryset.filter(kind="guest", revoked_at=None).update(revoked_at=timezone.now())

    actions = [revoke_order_links]

    def has_change_permission(self, request, obj=None):
        return obj is None and request.user.is_superuser

    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in AccessToken._meta.fields)


admin.site.register([Category, Promo])
admin.site.register([Payment, Shipment], ReadOnlyAdmin)
