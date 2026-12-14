"""Failure contract of mcatt."""


class AttenuatorError(Exception):
    """The request was not carried out; the message is ready to show."""


class AttenuatorUnreachable(AttenuatorError):
    """No answer over the network — worth trying again."""
