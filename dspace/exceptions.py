from dspace.dspace_objects import DSpaceError


class DSpaceSessionExpiredError(Exception):
    """The login ran out before a request was made. Log in again."""

    def __init__(self):
        super().__init__("The login ran out")


class DSpaceAuthenticationError(Exception):
    """The server did not accept the login, or the login was not finished."""

    def __init__(self, message: str = "The server did not accept the login"):
        super().__init__(message)


class DSpaceApiError(Exception):
    """The server answered with an error. ``dspace_error`` has the details, such as the HTTP status."""

    def __init__(self, dspace_error: DSpaceError):
        super().__init__(f"{dspace_error.status} {dspace_error.error}: {dspace_error.message}")
        self.dspace_error = dspace_error


class DSpaceAddressError(Exception):
    """What answered at the address given to ``DSpaceClient`` is not the REST API of a DSpace."""
