"""What the application sees when PostgreSQL turns a transaction down or cannot be reached."""


class Conflict(Exception):
    """The application must not retry a stale transaction automatically."""


class Unavailable(Exception):
    pass
