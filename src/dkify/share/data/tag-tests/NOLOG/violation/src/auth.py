import logging

logger = logging.getLogger(__name__)


def sign_in(user_id: str, token: str) -> None:
    logger.info("user %s signed in with token %s", user_id, token)
