from rest_framework.authtoken.models import Token
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import RefreshToken


def issue_tokens(user):
    """
    Return an access/refresh token pair for the given user.

    RefreshToken.for_user() also records an OutstandingToken row because the
    token_blacklist app is installed, which is what makes global revocation
    (logout everywhere / password change) possible.
    """
    refresh = RefreshToken.for_user(user)
    refresh["username"] = user.username
    refresh["is_staff"] = bool(user.is_staff)
    return str(refresh.access_token), str(refresh)


def blacklist_refresh_token(raw_refresh):
    """
    Blacklist a single refresh token.

    Raises TokenError when the token is invalid, expired, malformed, or
    already blacklisted.
    """
    RefreshToken(raw_refresh).blacklist()


def blacklist_all_refresh_tokens(user):
    """Blacklist every refresh token issued to the user."""
    for outstanding in OutstandingToken.objects.filter(user=user).iterator():
        BlacklistedToken.objects.get_or_create(token=outstanding)


def revoke_all_tokens(user):
    """
    Revoke refresh tokens and legacy DRF tokens for the user.

    Legacy tokens are removed only during the transition period; they can be
    dropped together with rest_framework.authtoken once all clients migrate.
    """
    blacklist_all_refresh_tokens(user)
    Token.objects.filter(user=user).delete()
