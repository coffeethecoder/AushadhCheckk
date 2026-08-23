"""Outbound email.

Two backends, chosen by whether SMTP is configured:

  * **console** (default in development) — the message is written to the log
    instead of sent. No SMTP account, no credentials, nothing to provision, and
    the reset link is right there in the terminal. This is what a demo runs on.
  * **smtp** — used automatically once SMTP_HOST is set. Gmail works with an app
    password; a transactional provider (SES, Resend, Postmark) works the same
    way and is the better choice for anything real, because consumer providers
    rate-limit and spam-filter bulk sends.

Delivery never blocks the caller's result. A password-reset request must return
the same response whether or not the address exists (§3.1) — so it cannot fail
differently because an SMTP server was unreachable, and the endpoint must not
leak that distinction through an error either.

Never log the message body: reset links are credentials for the duration of
their life (§3.9). The console backend is the deliberate exception, and it is
development-only.
"""

import logging

from app.config import settings

logger = logging.getLogger("aushadhcheck.mail")


class Mailer:
    """Sends transactional mail, or logs it when SMTP is not configured."""

    @property
    def is_configured(self) -> bool:
        """True when a real SMTP host is set."""
        return bool(settings.SMTP_HOST.strip())

    async def send(self, *, to: str, subject: str, body: str) -> bool:
        """Deliver one plain-text message. Returns whether it went out.

        Exceptions are swallowed on purpose: the caller's response must not vary
        with delivery success, or it becomes an account-enumeration signal.
        """
        if not self.is_configured:
            self._log_to_console(to=to, subject=subject, body=body)
            return False

        try:
            from email.message import EmailMessage

            import aiosmtplib

            message = EmailMessage()
            message["From"] = f"{settings.SMTP_FROM_NAME} <{settings.SMTP_FROM_EMAIL}>"
            message["To"] = to
            message["Subject"] = subject
            message.set_content(body)

            await aiosmtplib.send(
                message,
                hostname=settings.SMTP_HOST,
                port=settings.SMTP_PORT,
                username=settings.SMTP_USERNAME or None,
                password=settings.SMTP_PASSWORD or None,
                start_tls=settings.SMTP_USE_TLS,
                timeout=15,
            )
            # Recipient only — never the body, which carries the reset link.
            logger.info("mail.sent", extra={"to": to, "subject": subject})
            return True
        except Exception as exc:
            # Log the failure class, not the message.
            logger.warning("mail.failed: %s: %s", type(exc).__name__, exc)
            return False

    @staticmethod
    def _log_to_console(*, to: str, subject: str, body: str) -> None:
        """Development fallback: print the message so the link is usable.

        Guarded on APP_ENV. If someone ships without SMTP configured, this must
        not quietly print reset links into production logs — it says so loudly
        instead.
        """
        if settings.APP_ENV.lower() not in {"development", "dev", "test", "local"}:
            logger.error(
                "mail.not_configured: SMTP_HOST is empty in %s — mail to %s was NOT sent "
                "and was NOT logged. Configure SMTP before serving real users.",
                settings.APP_ENV,
                to,
            )
            return

        logger.warning(
            "\n"
            "──────────────────────────────────────────────────────────────\n"
            " EMAIL NOT SENT — SMTP_HOST is empty, so this is printed instead.\n"
            " To:      %s\n"
            " Subject: %s\n"
            "\n"
            "%s\n"
            "──────────────────────────────────────────────────────────────",
            to,
            subject,
            body,
        )


mailer = Mailer()
