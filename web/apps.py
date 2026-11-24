from django.apps import AppConfig


class WebConfig(AppConfig):
    """Public and Analyst pages (templates live in the project-level templates/ folder).

    No models: pages read core's models and the analysis views, so this app never adds migrations.
    """
    name = 'web'
