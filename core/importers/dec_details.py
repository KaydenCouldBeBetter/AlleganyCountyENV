"""Update the source fields on existing DEC spill and remediation detail rows."""


def save_changed_detail(detail, values, alias):
    """Write only the changed fields and return their names in source field order."""
    changed = [field for field, value in values.items() if getattr(detail, field) != value]
    for field in changed:
        setattr(detail, field, values[field])
    if changed:
        detail.save(using=alias, update_fields=changed)
    return changed
