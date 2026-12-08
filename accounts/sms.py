"""SMS sender. Thin wrapper over accounts/applink.py so existing imports keep working:
    from .sms import SmsError, send_sms
New code can call accounts.applink.send_sms directly. sourceAddress is never sent."""
from .applink import ApplinkError
from .applink import send_sms as _applink_send_sms


class SmsError(Exception):
    pass


def send_sms(phone: str, text: str) -> None:
    try:
        _applink_send_sms(phone, text)
    except ApplinkError as e:
        raise SmsError(str(e)) from e
