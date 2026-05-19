from rest_framework.authentication import SessionAuthentication


class LocalSessionAuthentication(SessionAuthentication):
    """Session auth for local Angular/Django demo APIs.

    The project runs Angular and Django on separate localhost ports during the
    internship demo. This keeps Django's session identity while avoiding CSRF
    failures from dynamic local dev ports.
    """

    def enforce_csrf(self, request):
        return
