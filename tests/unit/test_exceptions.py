import pytest
from src.core.exceptions import (
    TwilightError,
    AIAPIError,
    MediaProcessingError,
    ConfigurationError
)

def test_exceptions_hierarchy():
    assert issubclass(AIAPIError, TwilightError)
    assert issubclass(MediaProcessingError, TwilightError)
    assert issubclass(ConfigurationError, TwilightError)
    assert issubclass(TwilightError, Exception)

def test_exception_messages():
    err = AIAPIError("API failure")
    assert str(err) == "API failure"

    err_media = MediaProcessingError("Invalid media")
    assert str(err_media) == "Invalid media"

    err_config = ConfigurationError("Missing config")
    assert str(err_config) == "Missing config"
