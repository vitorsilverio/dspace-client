from dspace.dspace_objects import DSpaceError


class DSpaceSessionExpiredError(Exception):
    """The login ran out before a request was made. Log in again."""

    def __init__(self):
        super().__init__()


class DSpaceAuthenticationError(Exception):
    """The server did not accept the user name and password, or the token."""

    def __init__(self):
        super().__init__()


class DSpaceApiError(Exception):
    """The server answered with an error. ``dspace_error`` has the details, such as the HTTP status."""

    def __init__(self, dspace_error: DSpaceError):
        super().__init__(f"{dspace_error.status} {dspace_error.error}: {dspace_error.message}")
        self.dspace_error = dspace_error
