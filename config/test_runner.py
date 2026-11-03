from django.test.runner import DiscoverRunner


class ExistingDatabaseRunner(DiscoverRunner):
    """No envdb role may CREATE DATABASE (NFR S5), so tests use the migrated dev
    database through the migrator connection. Test cases must be TestCase
    (every test rolls back) and declare databases = {'migrator'}."""

    def setup_databases(self, **kwargs):
        return []

    def teardown_databases(self, old_config, **kwargs):
        pass
