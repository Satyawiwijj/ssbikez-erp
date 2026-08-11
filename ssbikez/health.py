"""Health-check endpoint for load balancers and deployment platforms.

Render, Railway, ECS and Kubernetes all decide whether an instance may receive
traffic by polling a URL. Without one they fall back to "did the process start",
which is true well before the application can actually serve a request -- an
instance with an unreachable database looks healthy and takes traffic.

Two endpoints, because they answer different questions:

    /health/live   Is this process up? No dependencies touched. A liveness probe
                   uses this: failing it means restart the container. It must not
                   fail because the DATABASE is down, or a database blip would
                   trigger a restart loop that cannot fix anything.

    /health/ready  Can this instance serve a real request right now? Runs a
                   trivial query. A readiness probe uses this: failing it means
                   take the instance out of rotation but leave it running.

Both are deliberately unauthenticated -- a probe has no session -- and neither
reveals anything about the system beyond up/down.
"""
from django.db import connection
from django.http import JsonResponse


def live(request):
    """Process is running. Touches nothing."""
    return JsonResponse({'status': 'ok'})


def ready(request):
    """Process is running AND the database answers."""
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
    except Exception as exc:
        # The class name alone -- enough to tell a database outage from a
        # configuration error in the platform's log, without putting a
        # connection string or credentials into an unauthenticated response.
        return JsonResponse(
            {'status': 'unavailable', 'check': 'database',
             'error': type(exc).__name__},
            status=503,
        )
    return JsonResponse({'status': 'ok', 'checks': {'database': 'ok'}})
