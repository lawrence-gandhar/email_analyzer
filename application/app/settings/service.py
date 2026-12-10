"""The Admin's settings: the AI gateway, how many emails are analyzed at once, and the categories.

Until something is saved the values come from the environment. The key is held only as a sealed token; it is
opened to be used and to show its last four characters, and is never audited, logged or put in an error."""

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from ai_kit.errors import Rejected
from service_kit.audit.service import AuditService
from service_kit.crypto import DecryptionError, Sealed, SecretCipher

from app.schedule import DAILY, FREQUENCIES, HOUR, ZONE, known_zone
from app.settings.models import AppSetting
from app.settings.repository import SettingsRepository

PRICES = ("price_input", "price_output")  # USD per 1 million tokens; empty means not set
FIELDS = ("llm_url", "llm_key", "llm_model", "max_concurrency", "categories", "services", "own_domains",
          "reply_hours", "healthy_at", "attention_at", "leak_days", "briefing_frequency", "briefing_hour",
          "briefing_timezone", "narrative_limit", *PRICES)
MAX_PRICE = Decimal(1_000_000)
# Whole numbers for client health: field -> (default, lowest, highest, what to say when it is wrong)
NUMBERS = {"reply_hours": (24, 1, 720, "Enter a number of hours from 1 to 720."),
           "healthy_at": (80, 1, 100, "Enter a score from 1 to 100."),
           "attention_at": (60, 1, 100, "Enter a score from 1 to 100."),
           "leak_days": (14, 1, 365, "Enter a number of days from 1 to 365.")}
KEY_FIELD = "llm_key"
MASK = "•••• "
TARGET = "settings"
DOMAIN = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+")
URL = re.compile(r"https?://[^\s/]+\S*", re.I)


@dataclass(frozen=True)
class Live:
    """The settings in force. `keys_unreadable` is set when the stored key cannot be opened with the current key."""

    url: str
    key: str
    model: str
    max_concurrency: int
    categories: list[str]
    keys_unreadable: bool = False
    price_input: Decimal | None = None
    price_output: Decimal | None = None
    own_domains: tuple[str, ...] = ()
    services: tuple[str, ...] = ()
    reply_hours: int = 24
    healthy_at: int = 80
    attention_at: int = 60
    leak_days: int = 14
    briefing_frequency: str = DAILY
    briefing_hour: int = HOUR
    briefing_timezone: str = ZONE
    narrative_limit: Decimal | None = None  # USD of narratives a month; None: no limit


def price(raw: str) -> Decimal | None:
    """A price from 0 to a million, or None when the box is empty or holds something else."""
    try:
        found = Decimal(raw.strip())
    except InvalidOperation:
        return None
    return found if found.is_finite() and 0 <= found <= MAX_PRICE else None


def whole(name: str, raw: str) -> int | None:
    """The number in one of the `NUMBERS` boxes: its default when empty, None when it holds something else."""
    default, low, high, _ = NUMBERS[name]
    if not raw.strip():
        return default
    try:
        found = int(raw.strip())
    except ValueError:
        return None
    return found if low <= found <= high else None


def hour_of(raw: str) -> int | None:
    """0 to 23, the usual hour when empty, None when it holds something else."""
    if not raw.strip():
        return HOUR
    return int(raw.strip()) if raw.strip().isdecimal() and int(raw.strip()) < 24 else None


def context(name: str) -> str:
    return f"setting:{name}"


def normalise_categories(raw: str) -> list[str]:
    return list(dict.fromkeys(item.strip().lower() for item in raw.split(",") if item.strip()))


def normalise_services(raw: str) -> list[str]:
    """As the Admin spells them; the same name in other capitals is the same service."""
    found: dict[str, str] = {}
    for item in raw.split(","):
        if item.strip():
            found.setdefault(item.strip().casefold(), item.strip())
    return list(found.values())


def normalise_domains(raw: str) -> list[str]:
    return list(dict.fromkeys(item.strip().lower().lstrip("@") for item in raw.split(",") if item.strip()))


def validate(form: dict[str, str]) -> dict[str, str]:
    """The cleaned form, or Rejected with a message per field. An empty key means keep the stored one."""
    errors: dict[str, str] = {}
    clean = {"llm_url": form.get("llm_url", "").strip(), "llm_key": form.get("llm_key", "").strip(),
             "llm_model": form.get("llm_model", "").strip()}
    if clean["llm_url"] and not URL.fullmatch(clean["llm_url"]):
        errors["llm_url"] = "Enter a web address starting with http:// or https://."
    try:
        number = int(form.get("max_concurrency", "").strip())
    except ValueError:
        number = 0
    if not 1 <= number <= 32:
        errors["max_concurrency"] = "Enter a number from 1 to 32."
    clean["max_concurrency"] = str(number)
    categories = normalise_categories(form.get("categories", ""))
    if not categories:
        errors["categories"] = "Enter at least one category, separated by commas."
    clean["categories"] = ",".join(categories)
    clean["services"] = ",".join(normalise_services(form.get("services", "")))
    domains = normalise_domains(form.get("own_domains", ""))
    if any(not DOMAIN.fullmatch(domain) for domain in domains):
        errors["own_domains"] = "Enter domains such as example.com, separated by commas."
    clean["own_domains"] = ",".join(domains)
    numbers = {name: whole(name, form.get(name, "")) for name in NUMBERS}
    for name, found in numbers.items():
        clean[name] = form.get(name, "").strip()
        if found is None:
            errors[name] = NUMBERS[name][3]
    if None not in numbers.values() and numbers["attention_at"] >= numbers["healthy_at"]:
        errors["attention_at"] = "Enter a score below the Healthy one."
    clean["briefing_frequency"] = form.get("briefing_frequency", "").strip() or DAILY
    if clean["briefing_frequency"] not in FREQUENCIES:
        errors["briefing_frequency"] = "Choose daily or weekly."
    hour = hour_of(form.get("briefing_hour", ""))
    if hour is None:
        errors["briefing_hour"] = "Enter an hour from 0 to 23."
    clean["briefing_hour"] = str(hour)
    clean["briefing_timezone"] = form.get("briefing_timezone", "").strip() or ZONE
    if not known_zone(clean["briefing_timezone"]):
        errors["briefing_timezone"] = "Enter a time zone such as UTC, Europe/London or Asia/Kolkata."
    clean["narrative_limit"] = form.get("narrative_limit", "").strip()
    if clean["narrative_limit"] and price(clean["narrative_limit"]) is None:
        errors["narrative_limit"] = "Enter an amount of 0 or more, such as 10, or leave it empty."
    for name in PRICES:
        clean[name] = form.get(name, "").strip()
        if clean[name] and price(clean[name]) is None:
            errors[name] = "Enter a price of 0 or more, such as 0.15, or leave it empty."
    if errors:
        raise Rejected(errors=errors)
    return clean


class SettingsService:
    def __init__(self, repository: SettingsRepository, cipher: SecretCipher, audit: AuditService,
                 defaults: dict[str, str]) -> None:
        """`defaults` holds the environment's value for every field (the key in plain text)."""
        self._repository, self._cipher, self._audit, self._defaults = repository, cipher, audit, defaults

    def _key(self, rows: dict[str, AppSetting]) -> str:
        row = rows.get(KEY_FIELD)
        if row is None:
            return self._defaults.get(KEY_FIELD, "")
        if not row.sealed_token:
            return ""
        return self._cipher.decrypt(Sealed(row.sealed_token, row.key_id), context=context(KEY_FIELD))

    def _value(self, rows: dict[str, AppSetting], name: str) -> str:
        return rows[name].value if name in rows else self._defaults.get(name, "")

    async def live(self) -> Live:
        rows = await self._repository.all()
        try:
            key, unreadable = self._key(rows), False
        except DecryptionError:
            key, unreadable = "", True  # never fall back to the environment's key
        categories = normalise_categories(self._value(rows, "categories"))
        return Live(self._value(rows, "llm_url"), key, self._value(rows, "llm_model"),
                    int(self._value(rows, "max_concurrency") or 1), categories, unreadable,
                    price(self._value(rows, "price_input")), price(self._value(rows, "price_output")),
                    tuple(normalise_domains(self._value(rows, "own_domains"))),
                    tuple(normalise_services(self._value(rows, "services"))),
                    briefing_frequency=self._value(rows, "briefing_frequency") or DAILY,
                    briefing_hour=HOUR if (hour := hour_of(self._value(rows, "briefing_hour"))) is None else hour,
                    briefing_timezone=self._value(rows, "briefing_timezone") or ZONE,
                    narrative_limit=price(self._value(rows, "narrative_limit")),
                    **{name: whole(name, self._value(rows, name)) or NUMBERS[name][0] for name in NUMBERS})

    async def client_hours(self) -> dict[str, int]:
        """The reply target of each client that has its own."""
        return {row.client: row.reply_hours for row in await self._repository.client_targets()}

    async def set_client_hours(self, actor: str, client: str, raw: str) -> None:
        """An empty value puts the client back on the general target."""
        raw = str(raw).strip()
        hours = whole("reply_hours", raw) if raw else None
        if raw and hours is None:
            raise Rejected("invalid", {"reply_hours": NUMBERS["reply_hours"][3]})
        await self._repository.put_client_target(client, hours, actor)
        await self._audit.record(actor, "client.target_set", client, "success", {"hours": hours})

    async def draft(self) -> tuple[dict[str, str], bool]:
        """What the page shows: the key as a mask and its last four characters. Second item: key unreadable."""
        live = await self.live()
        shown = MASK + live.key[-4:] if len(live.key) > 4 else (MASK if live.key else "")
        return ({"llm_url": live.url, "llm_key": shown, "llm_model": live.model,
                 "max_concurrency": str(live.max_concurrency), "categories": ",".join(live.categories),
                 "own_domains": ",".join(live.own_domains), "services": ",".join(live.services),
                 "briefing_frequency": live.briefing_frequency, "briefing_hour": str(live.briefing_hour),
                 "briefing_timezone": live.briefing_timezone,
                 **{name: str(getattr(live, name)) for name in NUMBERS},
                 "narrative_limit": "" if live.narrative_limit is None else f"{live.narrative_limit:f}",
                 **{name: "" if (found := getattr(live, name)) is None else f"{found:f}" for name in PRICES}},
                live.keys_unreadable)

    async def save(self, actor: str, form: dict[str, str]) -> None:
        clean = validate(form)
        rows = await self._repository.all()
        changed: list[AppSetting] = []
        for name in FIELDS:
            if name == KEY_FIELD:
                if not clean[name]:
                    continue  # an empty key box keeps the stored key
                sealed = self._cipher.encrypt(clean[name], context=context(name))
                changed.append(AppSetting(id=name, value="", sealed_token=sealed.token, key_id=sealed.key_id,
                                          updated_by=actor))
            elif name not in rows or rows[name].value != clean[name]:
                changed.append(AppSetting(id=name, value=clean[name], updated_by=actor))
        if changed:
            await self._repository.put(changed)
        await self._audit.record(actor, "settings.saved", TARGET, "success", {"fields": [row.id for row in changed]})
