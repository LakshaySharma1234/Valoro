from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from commerce.models import Category, Product, Promo, ShippingRate, StockAdjustment, StorePolicy, Variant


class Command(BaseCommand):
    help = "Create synthetic development catalogue, stock, taxes, shipping and promotion."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEVELOPMENT:
            raise CommandError("Demo data can only be loaded in development.")
        sauces, _ = Category.objects.get_or_create(slug="gourmet-sauces", defaults={"name": "Gourmet Sauces", "active": True})
        bases, _ = Category.objects.get_or_create(slug="pizza-bases", defaults={"name": "Pizza Bases", "active": True})
        for position, (sku, slug, name, category, size, price) in enumerate([
            ("DEMO-CLASSIC", "classic-pizza-sauce", "Classic Pizza Sauce", sauces, "300 g", 34900),
            ("DEMO-SPICY", "spicy-arrabbiata-sauce", "Spicy Arrabbiata Sauce", sauces, "300 g", 34900),
            ("DEMO-GARLIC", "roasted-garlic-sauce", "Roasted Garlic Sauce", sauces, "300 g", 34900),
            ("DEMO-HERB", "herb-infused-sauce", "Herb Infused Sauce", sauces, "300 g", 34900),
            ("DEMO-BASE", "artisan-pizza-base", "Artisan Pizza Base", bases, "Pack of 2", 29900),
        ]):
            product, _ = Product.objects.get_or_create(slug=slug, defaults={
                "name": name, "category": category, "description": "Synthetic catalogue item for local testing.",
                "active": True, "position": position,
            })
            variant, created = Variant.objects.get_or_create(sku=sku, defaults={
                "product": product, "size": size, "price": price, "tax_bps": 500, "active": True, "stock": 30,
            })
            if created:
                StockAdjustment.objects.create(variant=variant, delta=30, reason="Development seed")
        StorePolicy.objects.get_or_create(pk=1, defaults={
            "prices_include_tax": True, "shipping_tax_bps": 500, "free_shipping_threshold": 99900,
            "invoice_details": "Synthetic Valoro seller details for local testing.",
        })
        ShippingRate.objects.get_or_create(pin="110001", defaults={"amount": 6500})
        Promo.objects.get_or_create(code="DEMO10", defaults={
            "percent_bps": 1000, "minimum_subtotal": 10000, "end": timezone.now() + timedelta(days=365),
        })
        self.stdout.write(self.style.SUCCESS("Development catalogue ready. Use PIN 110001 and promo DEMO10."))
