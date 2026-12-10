"""
Liveness and readiness probes for load balancers and orchestrators
(ALB target groups, ECS / Kubernetes health checks).

- /healthz: the process is up. Never touches dependencies, so a database
  outage doesn't make the orchestrator restart healthy app containers.
- /readyz: the app can serve traffic, i.e. the database answers.
"""

import logging

from django.db import connection
from django.db.utils import DatabaseError
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

logger = logging.getLogger(__name__)


@never_cache
@require_GET
def liveness(request):
    return JsonResponse({"status": "ok"})


@never_cache
@require_GET
def readiness(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        logger.exception("Readiness check failed: database unavailable")
        return JsonResponse(
            {"status": "unavailable", "checks": {"database": "error"}},
            status=503,
        )

    return JsonResponse({"status": "ok", "checks": {"database": "ok"}})
