class TwilightError(Exception):
    """Base exception for Twilight bot."""
    pass

class AIAPIError(TwilightError):
    """Raised when Google GenAI API encounters an error."""
    pass

class MediaProcessingError(TwilightError):
    """Raised when processing attachments or remote links fails."""
    pass

class ConfigurationError(TwilightError):
    """Raised when configuration values are invalid or missing."""
    pass
