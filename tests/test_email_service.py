from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.services import email_service


def _settings(**overrides):
    values = {
        "APP_ENV": "production",
        "SMTP_HOST": "smtp.example.com",
        "SMTP_PORT": 587,
        "SMTP_USERNAME": "mailer",
        "SMTP_PASSWORD": "app-password",
        "SMTP_FROM_EMAIL": "no-reply@example.com",
        "SMTP_USE_TLS": True,
        "SMTP_USE_SSL": False,
        "SMTP_TIMEOUT_SECONDS": 10,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.mark.parametrize("environment", ["production", "development"])
def test_password_reset_email_uses_configured_starttls_smtp(monkeypatch, environment):
    settings = _settings(APP_ENV=environment)
    smtp = MagicMock()
    smtp.__enter__.return_value = smtp
    monkeypatch.setattr(email_service, "get_settings", lambda: settings)
    monkeypatch.setattr(email_service.smtplib, "SMTP", lambda *args, **kwargs: smtp)

    email_service.send_password_reset_email(
        "user@example.com",
        "https://app.example.com/reset-password?token=sample-token",
    )

    smtp.starttls.assert_called_once()
    smtp.login.assert_called_once_with("mailer", "app-password")
    sent_message = smtp.send_message.call_args.args[0]
    assert sent_message["To"] == "user@example.com"
    assert "sample-token" in sent_message.get_content()


def test_email_verification_code_uses_configured_starttls_smtp(monkeypatch):
    settings = _settings()
    smtp = MagicMock()
    smtp.__enter__.return_value = smtp
    monkeypatch.setattr(email_service, "get_settings", lambda: settings)
    monkeypatch.setattr(email_service.smtplib, "SMTP", lambda *args, **kwargs: smtp)

    email_service.send_email_verification_code("user@example.com", "042681")

    smtp.starttls.assert_called_once()
    smtp.login.assert_called_once_with("mailer", "app-password")
    sent_message = smtp.send_message.call_args.args[0]
    assert sent_message["To"] == "user@example.com"
    assert "042681" in sent_message.get_content()


def test_password_reset_email_requires_smtp_in_production(monkeypatch):
    monkeypatch.setattr(email_service, "get_settings", lambda: _settings(SMTP_HOST=None))

    with pytest.raises(email_service.EmailConfigurationError):
        email_service.validate_password_reset_email_configuration()


def test_password_reset_email_rejects_conflicting_tls_modes(monkeypatch):
    monkeypatch.setattr(
        email_service,
        "get_settings",
        lambda: _settings(SMTP_USE_TLS=True, SMTP_USE_SSL=True),
    )

    with pytest.raises(email_service.EmailConfigurationError):
        email_service.validate_password_reset_email_configuration()
