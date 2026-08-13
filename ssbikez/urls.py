from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView
from django.conf import settings
from django.conf.urls.static import static

from ssbikez import health
from ssbikez.doctype_index import doctype_index

urlpatterns = [
    path('', RedirectView.as_view(pattern_name='accounts:login', permanent=False)),
    # Probed by the hosting platform, so before the auth-protected routes and
    # deliberately unauthenticated -- a load balancer has no session.
    path('health/live/', health.live, name='health_live'),
    path('health/ready/', health.ready, name='health_ready'),
    # Reference doctype names -> our screens. Lives here rather than in an app
    # because it spans every one of them.
    path('doctype-index/', doctype_index, name='doctype_index'),
    path('admin/', admin.site.urls),
    path('accounts/', include('accounts.urls', namespace='accounts')),
    path('customers/', include('customers.urls', namespace='customers')),
    path('customer-vehicles/', include('customer_vehicles.urls', namespace='customer_vehicles')),
    path('sales/', include('sales.urls', namespace='sales')),
    path('billing/', include('billing.urls', namespace='billing')),
    path('rto/', include('rto.urls', namespace='rto')),
    path('service/', include('service.urls', namespace='service')),
    path('spares/', include('spares.urls', namespace='spares')),
    path('vas/', include('vas.urls', namespace='vas')),
    path('masters/', include('masters.urls', namespace='masters')),
    path('used-vehicles/', include('used_vehicles.urls', namespace='used_vehicles')),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

