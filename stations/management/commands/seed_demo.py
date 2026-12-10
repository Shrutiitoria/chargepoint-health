"""
Load demo data so the dashboard and APIs have something to show.

    python manage.py seed_demo                # 40 stations, 12 reports each
    python manage.py seed_demo --stations 100 --reports 24 --clear
"""

import random
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from stations.models import HealthReport, Station
from stations.services import create_health_report

REGIONS = ["us-west", "us-east", "eu-central", "ap-south"]
FIRMWARE = ["2.0.4", "2.1.0", "2.1.1"]


class Command(BaseCommand):
    help = "Create demo stations and health reports (via the real ingestion service)."

    def add_arguments(self, parser):
        parser.add_argument("--stations", type=int, default=40)
        parser.add_argument(
            "--reports",
            type=int,
            default=12,
            help="Reports per station, 5 minutes apart.",
        )
        parser.add_argument(
            "--clear",
            action="store_true",
            help="Delete all stations and reports first.",
        )
        parser.add_argument("--seed", type=int, default=42)

    def handle(self, *args, **opts):
        rng = random.Random(opts["seed"])

        if opts["clear"]:
            HealthReport.objects.all().delete()
            Station.objects.all().delete()

        now = timezone.now().replace(second=0, microsecond=0)
        created = 0

        for i in range(1, opts["stations"] + 1):
            station_id = f"CP-DEMO-{i:04d}"
            region = REGIONS[i % len(REGIONS)]
            firmware = rng.choice(FIRMWARE)
            # Most stations are healthy; some degrade, a few go offline.
            profile = rng.choices(
                ["healthy", "degraded", "failing"], weights=[70, 20, 10]
            )[0]

            for n in range(opts["reports"]):
                ts = now - timedelta(minutes=5 * (opts["reports"] - 1 - n))
                is_recent = n >= opts["reports"] - 3

                if profile == "healthy":
                    status = "online"
                    latency = rng.uniform(20, 120)
                    errors = rng.choice([0, 0, 0, 1])
                elif profile == "degraded":
                    status = "online"
                    latency = rng.uniform(150, 700)
                    errors = rng.randint(1, 8)
                else:
                    status = "offline" if is_recent else "online"
                    latency = rng.uniform(400, 1500)
                    errors = rng.randint(4, 15)

                create_health_report(
                    {
                        "station_id": station_id,
                        "region": region,
                        "timestamp": ts,
                        "connectivity_status": status,
                        "latency_ms": round(latency, 1),
                        "error_count": errors,
                        "firmware_version": firmware,
                    }
                )
                created += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Created {created} reports for {opts['stations']} stations."
            )
        )
