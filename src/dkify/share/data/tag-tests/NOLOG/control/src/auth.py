import logging

logger = logging.getLogger(__name__)


def sign_in(user_id: str) -> None:
    logger.info("user %s signed in", user_id)
