from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from commerce import api

api_patterns = [
    path("health/live/", api.live),
    path("health/ready/", api.ready),
    path("csrf/", api.CsrfView.as_view()),
    path("products/", api.ProductsView.as_view()),
    path("products/<slug:slug>/", api.ProductsView.as_view()),
    path("categories/", api.CategoriesView.as_view()),
    path("cart/", api.CartView.as_view()),
    path("cart/items/", api.CartItemsView.as_view()),
    path("cart/items/<uuid:line_id>/", api.CartItemsView.as_view()),
    path("cart/promo/", api.CartPromoView.as_view()),
    path("checkout/quotes/", api.QuotesView.as_view()),
    path("checkout/quotes/<uuid:quote_id>/", api.QuotesView.as_view()),
    path("checkout/orders/", api.CreateOrderView.as_view()),
    path("orders/<uuid:ref>/", api.OrderView.as_view()),
    path("orders/<uuid:ref>/payment/verify/", api.VerifyPaymentView.as_view()),
    path("guest-orders/redeem/", api.GuestOrderView.as_view()),
    path("auth/<slug:action>/", api.AuthView.as_view()),
    path("account/orders/", api.AccountOrdersView.as_view()),
    path("account/addresses/", api.AddressView.as_view()),
    path("account/addresses/<uuid:address_id>/", api.AddressView.as_view()),
    path("webhooks/razorpay/", api.WebhookView.as_view()),
]

urlpatterns = [path("admin/", admin.site.urls), path("api/v1/", include(api_patterns))]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
