def normalize_slug(value):
    """Normalize a label to a simple lowercase slug."""
    return value.lower().replace(" ", "-")
