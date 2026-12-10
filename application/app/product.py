"""The product: its name, menus and sign-in page."""

from service_kit.app import LoginPage, Product
from ui_kit import Brand, Step

STEPS = (("connect", "Connect"), ("filter", "Filter"), ("analyze", "Analyze"), ("results", "Results"))
AUDIT_ACTIONS = {
    "staff.added": "Added a Staff account",
    "staff.enabled": "Enabled a Staff account",
    "staff.disabled": "Disabled a Staff account",
    "staff.role_changed": "Changed a Staff role",
    "staff.team_changed": "Changed a Staff team",
    "mailbox.added": "Added a mailbox",
    "mailbox.updated": "Changed a mailbox",
    "mailbox.enabled": "Enabled a mailbox",
    "mailbox.disabled": "Disabled a mailbox",
    "mailbox.made_private": "Made a mailbox private",
    "mailbox.made_visible": "Made a mailbox visible to Management",
    "filter.added": "Added a filter rule",
    "filter.toggled": "Switched a filter rule",
    "filter.removed": "Removed a filter rule",
    "settings.saved": "Changed the settings",
    "prompt.saved": "Saved a prompt",
    "prompt.reset": "Went back to the system prompt",
    "insight.email_opened": "Opened an email behind an insight",
    "insight.client_viewed": "Viewed a client's page",
    "loop.assigned": "Named the owner of a waiting item",
    "client.target_set": "Changed a client's reply target",
    "insight.delivery_viewed": "Viewed the delivery lists",
    "opportunity.changed": "Changed an opportunity",
    "opportunity.closed": "Marked an opportunity won or lost",
    "insight.opportunities_viewed": "Viewed the opportunities",
    "action.changed": "Closed a next best action",
    "action.assigned": "Named the owner of an action",
    "insight.actions_viewed": "Viewed the next best actions",
    "contact.changed": "Set a contact's role or influence",
    "insight.team_viewed": "Viewed the communication figures",
}


def build_product() -> Product:
    return Product(
        brand=Brand("Email Analyzer", "Mailbox intelligence", "la-envelope-open-text"),
        cookie_prefix="app",
        navigation=(
            ("Dashboard", "/", "la-th-large", ""),
            ("Staff", "/staff", "la-users", "Administration"),
            ("Audit log", "/audit", "la-history", "Administration"),
            ("System prompts", "/system-prompts", "la-comment-dots", "Administration"),
            ("Settings", "/settings", "la-cog", "Administration"),
        ),
        staff_navigation=(("Dashboard", "/", "la-th-large", ""), ("Mailboxes", "/mailboxes", "la-inbox", ""),
                          ("Results", "/results", "la-chart-bar", ""),
                          ("Open loops", "/loops", "la-tasks", ""), ("Delivery", "/delivery", "la-truck", ""),
                          ("Opportunities", "/opportunities", "la-lightbulb", ""),
                          ("Next actions", "/actions", "la-bolt", ""),
                          ("My communication", "/team", "la-comments", ""),
                          ("Clients", "/clients", "la-user-friends", ""), ("Prompts", "/prompts", "la-comment-dots", "")),
        role_navigation={"management": (("Client insights", "/insights/clients", "la-heartbeat", ""),
                                        ("Delivery insights", "/insights/delivery", "la-clipboard-check", ""),
                                        ("Opportunity insights", "/insights/opportunities", "la-chart-line", ""),
                                        ("Action insights", "/insights/actions", "la-forward", ""),
                                        ("Team insights", "/insights/team", "la-user-friends", ""))},
        notifications_url="/notifications",
        audit_actions=AUDIT_ACTIONS,
        login=LoginPage("Connect a mailbox and see what every email is about and how it feels.",
                        "Your mailboxes", "Sentiment and category",
                        "Mailbox passwords are encrypted before they are stored.",
                        tuple(Step(key, label) for key, label in STEPS)),
    )
