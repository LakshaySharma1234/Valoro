from django.core.management.base import BaseCommand, CommandError

from commerce.jobs import run_jobs


class Command(BaseCommand):
    help = "Reconcile Razorpay orders and refunds, process signed webhooks, and deliver queued email."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=25, help="Maximum jobs per queue")

    def handle(self, *args, **options):
        if not 1 <= options["limit"] <= 500:
            raise CommandError("--limit must be between 1 and 500.")
        run_jobs(options["limit"])
