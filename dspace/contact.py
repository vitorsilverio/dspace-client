"""What a repository has for its readers: subscriptions, requests for copies and feedback."""

import base64
import hashlib
import json

from dspace._http import DSpaceHttp
from dspace._http import Ref
from dspace._http import ref_id
from dspace.dspace_objects import CaptchaChallenge
from dspace.dspace_objects import CopyRequest
from dspace.dspace_objects import DSpaceEPerson
from dspace.dspace_objects import DSpaceObject
from dspace.dspace_objects import DSpaceResponsePage
from dspace.dspace_objects import Frequency
from dspace.dspace_objects import Subscription
from dspace.dspace_objects import parse_object

SUBSCRIPTIONS = "api/core/subscriptions"
COPY_REQUESTS = "api/tools/itemrequests"


class ContactMixin(DSpaceHttp):
    """Subscriptions, requests for copies and feedback."""

    # Subscriptions

    def get_subscriptions(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Every subscription, for administrators."""
        return self._get_page(SUBSCRIPTIONS, page, size)

    def find_subscriptions(
        self, user: Ref, target: Ref | None = None, page: int = 0, size: int = 20
    ) -> DSpaceResponsePage:
        """The subscriptions of a user, or only the ones to a community or collection."""
        if target is None:
            return self._get_page(f"{SUBSCRIPTIONS}/search/findByEPerson", page, size, uuid=ref_id(user))
        path = f"{SUBSCRIPTIONS}/search/findByEPersonAndDso"
        return self._get_page(path, page, size, eperson_id=ref_id(user), resource=ref_id(target))

    def get_subscription(self, subscription: Ref) -> Subscription:
        """Get a subscription by its number."""
        return self._get(Subscription, f"{SUBSCRIPTIONS}/{ref_id(subscription)}")

    def create_subscription(self, user: Ref, target: Ref, frequencies: list[Frequency]) -> Subscription:
        """Send a user an email about what is new in a community or collection.

        Users can subscribe themselves, and administrators anyone.
        """
        body = _subscription_json(frequencies)
        return self._post(Subscription, SUBSCRIPTIONS, body, eperson_id=ref_id(user), resource=ref_id(target))

    def update_subscription(self, subscription: Ref, frequencies: list[Frequency]) -> Subscription:
        """Change how often a subscription sends an email."""
        return self._put(Subscription, f"{SUBSCRIPTIONS}/{ref_id(subscription)}", _subscription_json(frequencies))

    def delete_subscription(self, subscription: Ref):
        """Stop the emails of a subscription."""
        self._request("DELETE", f"{SUBSCRIPTIONS}/{ref_id(subscription)}")

    def get_subscription_user(self, subscription: Ref) -> DSpaceEPerson:
        """Who gets the emails."""
        return self._get(DSpaceEPerson, f"{SUBSCRIPTIONS}/{ref_id(subscription)}/eperson")

    def get_subscription_target(self, subscription: Ref) -> DSpaceObject:
        """The community or collection that the emails are about."""
        return parse_object(self._request("GET", f"{SUBSCRIPTIONS}/{ref_id(subscription)}/resource").json())

    # Requests for copies

    def request_copy(
        self,
        item: Ref,
        bitstream: Ref | None = None,
        email: str | None = None,
        name: str | None = None,
        message: str | None = None,
        captcha: str | None = None,
    ):
        """Ask for a file that is not open to the user, or for every file of the item.

        DSpace sends an email to whoever can answer. email and name are for users who are not logged in. Some servers
        ask for a captcha: see ``solve_captcha``.
        """
        body = {
            "itemId": ref_id(item),
            "bitstreamId": None if bitstream is None else ref_id(bitstream),
            "allfiles": bitstream is None,
            "requestEmail": email,
            "requestName": name,
            "requestMessage": message,
        }
        body = {key: value for key, value in body.items() if value is not None}
        headers = {"x-captcha-payload": captcha} if captcha else None
        self._request("POST", COPY_REQUESTS, json=body, headers=headers)

    def get_copy_request(self, token: str) -> CopyRequest:
        """Get a request by the token at the end of the address in the email."""
        return self._get(CopyRequest, f"{COPY_REQUESTS}/{ref_id(token)}")

    def answer_copy_request(
        self,
        token: str,
        accept: bool,
        message: str | None = None,
        subject: str | None = None,
        access_period: str | None = None,
        suggest_open_access: bool = False,
    ) -> CopyRequest:
        """Accept or refuse a request. The person who asked gets an email, with the files or a link to them.

        access_period is how long the link works, such as "+7DAYS" or "FOREVER" (DSpace 9 or later).
        suggest_open_access also asks the administrators to open the files to everyone.
        """
        body = {
            "acceptRequest": accept,
            "responseMessage": message,
            "subject": subject,
            "accessPeriod": access_period,
            # The server fails without it, although the contract says that it is optional
            "suggestOpenAccess": suggest_open_access,
        }
        return self._put(CopyRequest, f"{COPY_REQUESTS}/{ref_id(token)}", body)

    def find_copy_request(self, access_token: str) -> CopyRequest | None:
        """The request that a link to download the files is from, without who made it. Needs DSpace 9 or later."""
        path = f"{COPY_REQUESTS}/search/byAccessToken"
        return self._get_optional(CopyRequest, path, accessToken=access_token)

    # Feedback

    def send_feedback(self, email: str, message: str, page: str | None = None):
        """Send a message to whoever takes care of the repository. page is the address in the site that it is about."""
        body = {"email": email, "message": message}
        if page is not None:
            body["page"] = page
        self._request("POST", "api/tools/feedbacks", json=body)

    # Captcha

    def get_captcha_challenge(self) -> CaptchaChallenge:
        """Get a new challenge, on servers that use ALTCHA. Needs DSpace 9 or later."""
        return self._get(CaptchaChallenge, "api/captcha/challenge")

    def solve_captcha(self, challenge: CaptchaChallenge | None = None) -> str:
        """The answer to an ALTCHA challenge, for the captcha of ``request_copy`` and ``request_registration``.

        ALTCHA doesn't ask anything of people. It makes the computer that sends a form do a small sum.
        """
        challenge = challenge or self.get_captcha_challenge()
        algorithm = challenge.algorithm.replace("-", "").lower()
        # DSpace chooses numbers up to 100000
        for number in range(1_000_000):
            if hashlib.new(algorithm, f"{challenge.salt}{number}".encode()).hexdigest() == challenge.challenge:
                return base64.b64encode(json.dumps({**challenge.model_dump(), "number": number}).encode()).decode()
        raise ValueError("The challenge has no answer")


def _subscription_json(frequencies: list[Frequency]) -> dict:
    parameters = [{"name": "frequency", "value": Frequency(frequency)} for frequency in frequencies]
    return {"subscriptionType": "content", "subscriptionParameterList": parameters}
