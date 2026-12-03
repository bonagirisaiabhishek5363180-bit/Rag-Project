import smtplib
import ssl
from email.message import EmailMessage

from backend.core.config import Settings, get_settings


class EmailConfigurationError(RuntimeError):
    pass


class EmailDeliveryError(RuntimeError):
    pass


def password_reset_email_is_configured(settings: Settings) -> bool:
    return any(
        (
            settings.SMTP_HOST,
            settings.SMTP_USERNAME,
            settings.SMTP_PASSWORD,
            settings.SMTP_FROM_EMAIL,
        )
    )


def validate_smtp_configuration() -> None:
    settings = get_settings()
    if settings.APP_ENV == "test":
        return

    if not settings.SMTP_HOST or not settings.SMTP_FROM_EMAIL:
        raise EmailConfigurationError("Email delivery is not configured. Set SMTP_HOST and SMTP_FROM_EMAIL.")
    if bool(settings.SMTP_USERNAME) != bool(settings.SMTP_PASSWORD):
        raise EmailConfigurationError("Set both SMTP_USERNAME and SMTP_PASSWORD, or neither.")
    if settings.SMTP_USE_TLS and settings.SMTP_USE_SSL:
        raise EmailConfigurationError("Enable either SMTP_USE_TLS or SMTP_USE_SSL, not both.")


def validate_password_reset_email_configuration() -> None:
    validate_smtp_configuration()


def send_password_reset_email(to_email: str, reset_link: str) -> None:
    settings = get_settings()
    if settings.APP_ENV == "test":
        print(f"[DEV AUTH] Reset Link (Single-use, expires in 1h): {reset_link}")
        return
    if settings.APP_ENV == "development" and not password_reset_email_is_configured(settings):
        print(f"[DEV AUTH] Reset Link (Single-use, expires in 1h): {reset_link}")
        return

    validate_password_reset_email_configuration()

    message = EmailMessage()
    message["Subject"] = "Reset your DocSage password"
    message["From"] = settings.SMTP_FROM_EMAIL
    message["To"] = to_email
    message.set_content(
        "We received a request to reset your DocSage password.\n\n"
        f"Use this single-use link within one hour:\n{reset_link}\n\n"
        "If you did not request a password reset, you can ignore this email."
    )

    try:
        context = ssl.create_default_context()
        if settings.SMTP_USE_SSL:
            with smtplib.SMTP_SSL(
                settings.SMTP_HOST,
                settings.SMTP_PORT,
                timeout=settings.SMTP_TIMEOUT_SECONDS,
                context=context,
            ) as smtp:
                _send_message(smtp, message, settings)
        else:
            with smtplib.SMTP(
                settings.SMTP_HOST,
                settings.SMTP_PORT,
                timeout=settings.SMTP_TIMEOUT_SECONDS,
            ) as smtp:
                if settings.SMTP_USE_TLS:
                    smtp.starttls(context=context)
                    smtp.ehlo()
                _send_message(smtp, message, settings)
    except (OSError, smtplib.SMTPException) as exc:
        raise EmailDeliveryError("SMTP could not deliver the password reset email.") from exc


def send_email_verification_code(to_email: str, code: str) -> None:
    settings = get_settings()
    if settings.APP_ENV == "test":
        print(f"[TEST AUTH] Verification code: {code}")
        return
    validate_smtp_configuration()

    message = EmailMessage()
    message["Subject"] = "Your DocSage verification code"
    message["From"] = settings.SMTP_FROM_EMAIL
    message["To"] = to_email
    message.set_content(
        "Use this code to verify your DocSage account:\n\n"
        f"{code}\n\n"
        "The code expires in 10 minutes. If you did not create this account, "
        "you can ignore this email."
    )

    try:
        context = ssl.create_default_context()
        if settings.SMTP_USE_SSL:
            with smtplib.SMTP_SSL(
                settings.SMTP_HOST,
                settings.SMTP_PORT,
                timeout=settings.SMTP_TIMEOUT_SECONDS,
                context=context,
            ) as smtp:
                _send_message(smtp, message, settings)
        else:
            with smtplib.SMTP(
                settings.SMTP_HOST,
                settings.SMTP_PORT,
                timeout=settings.SMTP_TIMEOUT_SECONDS,
            ) as smtp:
                if settings.SMTP_USE_TLS:
                    smtp.starttls(context=context)
                    smtp.ehlo()
                _send_message(smtp, message, settings)
    except (OSError, smtplib.SMTPException) as exc:
        raise EmailDeliveryError("SMTP could not deliver the verification email.") from exc


def _send_message(smtp: smtplib.SMTP, message: EmailMessage, settings: Settings) -> None:
    if settings.SMTP_USERNAME:
        smtp.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
    smtp.send_message(message)
