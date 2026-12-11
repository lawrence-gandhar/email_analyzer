from service_kit.audit import models as audit_models  # noqa: F401  registers tables
from service_kit.db import Base
from service_kit.migrations import run_migrations

from app.accounts import models as account_models  # noqa: F401
from app.actions import models as action_models  # noqa: F401
from app.companion import models as companion_models  # noqa: F401
from app.contacts import models as contact_models  # noqa: F401
from app.dashboards import models as dashboard_models  # noqa: F401
from app.filters import models as filter_models  # noqa: F401
from app.ledger import models as ledger_models  # noqa: F401
from app.loops import models as loop_models  # noqa: F401
from app.mailboxes import models as mailbox_models  # noqa: F401
from app.narratives import models as narrative_models  # noqa: F401
from app.notifications import models as notification_models  # noqa: F401
from app.observations import models as observation_models  # noqa: F401
from app.opportunities import models as opportunity_models  # noqa: F401
from app.pipeline import models as pipeline_models  # noqa: F401
from app.prompts import models as prompt_models  # noqa: F401
from app.runs import models as run_models  # noqa: F401
from app.settings import models as settings_models  # noqa: F401

run_migrations(Base.metadata)
