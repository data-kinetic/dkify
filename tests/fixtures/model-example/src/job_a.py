"""job-a: post the day's open items to #channel-a."""


def lines(items):
    return [f"- {item}" for item in items]
