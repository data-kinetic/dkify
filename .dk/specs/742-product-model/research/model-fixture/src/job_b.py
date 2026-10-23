"""job-b: post the items that changed since yesterday to #channel-a; post nothing when none changed."""


def lines(changed):
    return [f"- {item}" for item in changed] if changed else []
