from core.models import DataSource


def footer_sources(request):
    """Data sources for the site footer (templates/includes/footer.html).

    Returned as a lazy QuerySet: it only queries when a template loops over it, so admin pages,
    which never include the footer, cost nothing. Sources appear as their importers seed them.
    """
    return {'footer_sources': DataSource.objects.order_by('name')}
