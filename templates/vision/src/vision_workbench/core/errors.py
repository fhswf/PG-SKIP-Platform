"""Shared validation errors safe to display to users."""


class ImportValidationError(ValueError):
    """Invalid input with a message safe to display without exception details."""
