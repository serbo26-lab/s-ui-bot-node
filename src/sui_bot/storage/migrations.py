"""Checked migrations; an applied migration is immutable."""

import hashlib
from dataclasses import dataclass

from sui_bot import local_access, remarks, warp_access
from sui_bot.broadcasts.schema import SCHEMA as BROADCAST_SCHEMA
from sui_bot.catalog.binding.native_schema import SCHEMA as CATALOG_NATIVE_BINDING_SCHEMA
from sui_bot.catalog.binding.schema import SCHEMA as CATALOG_BINDING_SCHEMA
from sui_bot.catalog.binding.transfer_schema import SCHEMA as TRANSFER_SCHEMA
from sui_bot.catalog.editing.schema import SCHEMA as CATALOG_EDIT_SCHEMA
from sui_bot.catalog.markers.schema import SCHEMA as CATALOG_MARKER_SCHEMA
from sui_bot.catalog.periods.schema import SCHEMA as CATALOG_PERIOD_SCHEMA
from sui_bot.catalog.schema import SCHEMA as CATALOG_SCHEMA
from sui_bot.content.defaults import SCHEMA as CONTENT_DEFAULTS
from sui_bot.content.editing.schema import SCHEMA as CONTENT_EDIT_SCHEMA
from sui_bot.direct_messages.schema import SCHEMA as DIRECT_MESSAGE_SCHEMA
from sui_bot.external_sources.form_store import SCHEMA as SOURCE_FORMS
from sui_bot.external_sources.schema import SCHEMA as SOURCE_CATALOG
from sui_bot.faq.editing.schema import SCHEMA as FAQ_EDIT_SCHEMA
from sui_bot.faq.instructions import SCHEMA as INSTRUCTIONS
from sui_bot.faq.schema import SCHEMA as FAQ_SCHEMA
from sui_bot.features.schema import SCHEMA as FEATURE_SCHEMA
from sui_bot.features.schema import SUBSCRIPTION_FORMAT_SCHEMA, SUBSCRIPTION_FORMAT_SCHEMA_VERSION
from sui_bot.information.editing.schema import SCHEMA as INFORMATION_EDIT_SCHEMA
from sui_bot.information.schema import SCHEMA as INFORMATION_SCHEMA
from sui_bot.interaction.schema import SCHEMA as INPUT_SCHEMA
from sui_bot.migration.activation_schema import SCHEMA as ACTIVATION
from sui_bot.migration.schema import SCHEMA as STAGE
from sui_bot.monitoring.schema import SCHEMA as MONITORING_SCHEMA
from sui_bot.orders.access.disposition import SCHEMA as ACCESS_DISPOSITIONS
from sui_bot.orders.access.reversal_schema import SCHEMA as REVERSALS
from sui_bot.orders.access.schema import SCHEMA as ACCESS_DECISION_SCHEMA
from sui_bot.orders.admission_schema import SCHEMA as ORDER_ADMISSION_SCHEMA
from sui_bot.orders.application.edit_schema import SCHEMA as EDIT_RECEIPTS
from sui_bot.orders.application.refund_schema import SCHEMA as REFUND_COMPLETION
from sui_bot.orders.application.schema import SCHEMA as ACCESS_APPLICATION_SCHEMA
from sui_bot.orders.application.settlement_schema import SCHEMA as SERVICE_SCHEMA
from sui_bot.orders.checkout.review_schema import SCHEMA as PURCHASE_REVIEW_SCHEMA
from sui_bot.orders.closure.provider_schema import SCHEMA as PROVIDER_CLOSURE_SCHEMA
from sui_bot.orders.closure.release import SCHEMA as RELEASE_INVOICES
from sui_bot.orders.closure.requested import SCHEMA as INVOICE_DISMISSALS
from sui_bot.orders.closure.schema import SCHEMA as ORDER_CLOSURE_SCHEMA
from sui_bot.orders.closure.staff import SCHEMA as STAFF_CLOSE
from sui_bot.orders.schema import SCHEMA as ORDER_SCHEMA
from sui_bot.payments.inbox.schema import SCHEMA as CALLBACK_INBOX_SCHEMA
from sui_bot.payments.issuance.expiry_schema import SCHEMA as INVOICE_EXPIRY_SCHEMA
from sui_bot.payments.issuance.schema import SCHEMA as INVOICE_ISSUANCE_SCHEMA
from sui_bot.payments.obligations.schema import SCHEMA as PAID_OBLIGATION_SCHEMA
from sui_bot.payments.reconciliation.schema import SCHEMA as RECONCILIATION_SCHEMA
from sui_bot.payments.recovery.schema import SCHEMA as PAYMENT_RECOVERY_SCHEMA
from sui_bot.payments.refunds import RECHECKS
from sui_bot.payments.refunds import SCHEMA as REFUND_SCHEMA
from sui_bot.payments.schema import SCHEMA as PAYMENT_EVIDENCE_SCHEMA
from sui_bot.referrals.receipt_schema import SCHEMA as REFERRAL_RECEIPTS
from sui_bot.referrals.schema import SCHEMA as REFERRAL_SCHEMA
from sui_bot.reminders.delivery_schema import SCHEMA as REMINDER_DELIVERY_SCHEMA
from sui_bot.reminders.form_store import SCHEMA as REMINDER_POLICY_FORM_SCHEMA
from sui_bot.reminders.settings import SCHEMA as REMINDER_SETTINGS_SCHEMA
from sui_bot.restrictions.form_store import SCHEMA as RESTRICTION_FORM_SCHEMA
from sui_bot.restrictions.schema import SCHEMA as RESTRICTION_SCHEMA
from sui_bot.storage.database import Database
from sui_bot.storage.wal import enable_wal
from sui_bot.support.album_schema import SCHEMA as SUPPORT_ALBUM_SCHEMA
from sui_bot.support.display_schema import SCHEMA as SUPPORT_DISPLAY_SCHEMA
from sui_bot.support.forms.schema import SCHEMA as SUPPORT_FORM_SCHEMA
from sui_bot.support.schema import SCHEMA as SUPPORT_SCHEMA
from sui_bot.support.source_schema import SCHEMA as SUPPORT_SOURCE_SCHEMA
from sui_bot.telegram.delivery.schema import SCHEMA as TELEGRAM_DELIVERY_SCHEMA
from sui_bot.telegram.menu.receipts.schema import SCHEMA as MENU_RECEIPT_SCHEMA
from sui_bot.telegram.screen_schema import SCHEMA as SCREEN_SCHEMA
from sui_bot.telegram.support.cleanup.schema import SCHEMA as SUPPORT_CLEANUP_SCHEMA
from sui_bot.telegram.support.forms.schema import SCHEMA as SUPPORT_FORM_UI_SCHEMA
from sui_bot.telegram.support.notices.schema import SCHEMA as SUPPORT_NOTICE_SCHEMA
from sui_bot.telegram.support.publication.schema import SCHEMA as SUPPORT_PRESENTATION_SCHEMA
from sui_bot.telegram_proxies.form_store import SCHEMA as PROXY_FORM_SCHEMA
from sui_bot.telegram_proxies.schema import SCHEMA as PROXY_SCHEMA
from sui_bot.trials.history_schema import SCHEMA as TRIAL_HISTORY_SCHEMA
from sui_bot.trials.pruning_schema import SCHEMA as TRIAL_PRUNING
from sui_bot.trials.schema import SCHEMA as TRIAL_SCHEMA
from sui_bot.trials.settings_store import SCHEMA as TRIAL_SETTINGS_FORM_SCHEMA
from sui_bot.users.availability import SCHEMA as CUSTOMER_AVAILABILITY_SCHEMA

CONTENT_SCHEMA = """
CREATE TABLE content (
    key TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    entities_json TEXT NOT NULL DEFAULT '[]',
    revision INTEGER NOT NULL DEFAULT 1,
    deleted INTEGER NOT NULL DEFAULT 0 CHECK(deleted IN (0, 1))
);
"""

CUSTOMER_SCHEMA = """
CREATE TABLE customers (
    customer_ref TEXT PRIMARY KEY,
    telegram_id INTEGER NOT NULL UNIQUE CHECK(telegram_id > 0),
    username TEXT COLLATE NOCASE,
    first_name TEXT NOT NULL,
    last_name TEXT,
    language_code TEXT,
    first_seen_at INTEGER,
    last_seen_at INTEGER NOT NULL
);
"""

NAVIGATION_SCHEMA = """
CREATE TABLE navigation_views (
    token TEXT PRIMARY KEY CHECK(length(token)=24),
    actor_id INTEGER NOT NULL CHECK(actor_id>0),
    chat_id INTEGER NOT NULL,
    message_id INTEGER CHECK(message_id>0),
    state_json TEXT NOT NULL CHECK(json_valid(state_json)),
    parent_token TEXT,
    requires_admin INTEGER NOT NULL CHECK(requires_admin IN (0,1)),
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL CHECK(expires_at>created_at),
    closed_at INTEGER,
    CHECK(actor_id=chat_id)
);
"""

NAVIGATION_MESSAGES_SCHEMA = """
CREATE TABLE navigation_messages (
    actor_id INTEGER NOT NULL,
    chat_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL CHECK(message_id>0),
    active_token TEXT NOT NULL UNIQUE REFERENCES navigation_views(token) ON DELETE CASCADE,
    PRIMARY KEY(actor_id,chat_id,message_id),
    CHECK(actor_id=chat_id)
);
"""


@dataclass(frozen=True)
class Migration:
    version: int
    statements: tuple[str, ...]

    @property
    def checksum(self) -> str:
        return hashlib.sha256("\n".join(self.statements).encode()).hexdigest()


MIGRATIONS = (
    Migration(1, (CONTENT_SCHEMA,)),
    Migration(
        2,
        (
            CUSTOMER_SCHEMA,
            "CREATE INDEX customers_activity ON customers(last_seen_at DESC,telegram_id ASC)",
            "CREATE INDEX customers_username ON customers(username)",
        ),
    ),
    Migration(
        3,
        (
            NAVIGATION_SCHEMA,
            NAVIGATION_MESSAGES_SCHEMA,
            "CREATE INDEX navigation_expiry ON navigation_views(expires_at)",
        ),
    ),
    Migration(4, FAQ_SCHEMA),
    Migration(5, FAQ_EDIT_SCHEMA),
    Migration(6, SUPPORT_SCHEMA),
    Migration(7, INPUT_SCHEMA),
    Migration(8, SUPPORT_DISPLAY_SCHEMA),
    Migration(9, SUPPORT_ALBUM_SCHEMA),
    Migration(10, SUPPORT_FORM_SCHEMA),
    Migration(11, TELEGRAM_DELIVERY_SCHEMA),
    Migration(12, SUPPORT_PRESENTATION_SCHEMA),
    Migration(13, SUPPORT_FORM_UI_SCHEMA),
    Migration(14, SUPPORT_NOTICE_SCHEMA),
    Migration(15, SUPPORT_SOURCE_SCHEMA + SUPPORT_CLEANUP_SCHEMA),
    Migration(16, SCREEN_SCHEMA),
    Migration(17, CATALOG_SCHEMA),
    Migration(18, CATALOG_EDIT_SCHEMA),
    Migration(19, CATALOG_PERIOD_SCHEMA),
    Migration(20, CATALOG_BINDING_SCHEMA),
    Migration(21, CONTENT_EDIT_SCHEMA),
    Migration(22, INFORMATION_SCHEMA),
    Migration(23, INFORMATION_EDIT_SCHEMA),
    Migration(24, FEATURE_SCHEMA),
    Migration(25, MENU_RECEIPT_SCHEMA),
    Migration(26, ORDER_SCHEMA),
    Migration(27, PAYMENT_EVIDENCE_SCHEMA),
    Migration(28, INVOICE_ISSUANCE_SCHEMA),
    Migration(29, INVOICE_EXPIRY_SCHEMA),
    Migration(30, PAYMENT_RECOVERY_SCHEMA),
    Migration(31, CALLBACK_INBOX_SCHEMA),
    Migration(32, RECONCILIATION_SCHEMA),
    Migration(33, ORDER_CLOSURE_SCHEMA),
    Migration(34, PROVIDER_CLOSURE_SCHEMA + PAID_OBLIGATION_SCHEMA + ORDER_ADMISSION_SCHEMA),
    Migration(35, CATALOG_NATIVE_BINDING_SCHEMA),
    Migration(36, CATALOG_MARKER_SCHEMA),
    Migration(37, DIRECT_MESSAGE_SCHEMA),
    Migration(38, TRIAL_SCHEMA),
    Migration(39, TRIAL_HISTORY_SCHEMA),
    Migration(40, RESTRICTION_SCHEMA + RESTRICTION_FORM_SCHEMA),
    Migration(41, TRIAL_SETTINGS_FORM_SCHEMA),
    Migration(42, REMINDER_SETTINGS_SCHEMA),
    Migration(43, REMINDER_POLICY_FORM_SCHEMA),
    Migration(44, REMINDER_DELIVERY_SCHEMA),
    Migration(45, CUSTOMER_AVAILABILITY_SCHEMA),
    Migration(46, BROADCAST_SCHEMA),
    Migration(47, PROXY_SCHEMA + PROXY_FORM_SCHEMA),
    Migration(48, MONITORING_SCHEMA),
    Migration(49, ACCESS_APPLICATION_SCHEMA),
    Migration(50, PURCHASE_REVIEW_SCHEMA),
    Migration(51, SOURCE_CATALOG + SOURCE_FORMS),
    Migration(52, REFERRAL_SCHEMA),
    Migration(53, SERVICE_SCHEMA),
    Migration(54, ACCESS_DECISION_SCHEMA),
    Migration(55, TRANSFER_SCHEMA),
    Migration(56, REFUND_SCHEMA),
    Migration(57, STAFF_CLOSE),
    Migration(58, STAGE),
    Migration(59, INSTRUCTIONS),
    Migration(60, REVERSALS),
    Migration(61, REFUND_COMPLETION),
    Migration(62, ACCESS_DISPOSITIONS + INVOICE_DISMISSALS + TRIAL_PRUNING + ACTIVATION),
    Migration(63, EDIT_RECEIPTS),
    Migration(64, CONTENT_DEFAULTS),
    Migration(
        65,
        (
            """CREATE TABLE support_rejected_groups(
            actor_id INTEGER NOT NULL,
            group_id TEXT NOT NULL,
            PRIMARY KEY(actor_id, group_id)
        ) STRICT""",
        ),
    ),
    Migration(
        66,
        (
            """CREATE TABLE content_custom_sources(
            key TEXT PRIMARY KEY REFERENCES content(key) ON DELETE CASCADE,
            source_digest TEXT NOT NULL CHECK(length(source_digest)=64)
        ) STRICT""",
        ),
    ),
    Migration(
        67,
        (
            "ALTER TABLE content_custom_sources RENAME TO single_custom_source",
            """CREATE TABLE content_custom_sources(
            key TEXT NOT NULL REFERENCES content(key) ON DELETE CASCADE,
            source_digest TEXT NOT NULL CHECK(length(source_digest)=64),
            PRIMARY KEY(key,source_digest)
        ) STRICT""",
            "INSERT INTO content_custom_sources SELECT key,source_digest FROM single_custom_source",
            "DROP TABLE single_custom_source",
        ),
    ),
    Migration(68, RECHECKS),
    Migration(69, REFERRAL_RECEIPTS),
    Migration(
        70,
        (
            """CREATE TABLE subscription_notes(
        panel TEXT NOT NULL, owner INTEGER NOT NULL, client INTEGER NOT NULL,
        note TEXT NOT NULL CHECK(length(note) BETWEEN 1 AND 100),
        PRIMARY KEY(panel,owner,client)
    ) STRICT""",
        ),
    ),
    Migration(71, RELEASE_INVOICES),
    Migration(72, remarks.SCHEMA),
    Migration(73, local_access.SCHEMA),
    Migration(SUBSCRIPTION_FORMAT_SCHEMA_VERSION, SUBSCRIPTION_FORMAT_SCHEMA),
    Migration(75, warp_access.SCHEMA),
)


async def migrate(database: Database) -> None:
    database.path.parent.mkdir(parents=True, exist_ok=True)
    async with database.connect() as connection:
        await enable_wal(connection)
        await connection.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(version INTEGER PRIMARY KEY, checksum TEXT NOT NULL)"
        )
        await connection.commit()
    async with database.transaction() as connection:
        async with connection.execute(
            "SELECT version,checksum FROM schema_migrations ORDER BY version"
        ) as cursor:
            rows = list(await cursor.fetchall())
        for index, row in enumerate(rows):
            if (
                index >= len(MIGRATIONS)
                or row["version"] != MIGRATIONS[index].version
                or row["checksum"] != MIGRATIONS[index].checksum
            ):
                raise RuntimeError("Database schema is newer or its migration checksum differs")
        for migration in MIGRATIONS[len(rows) :]:
            for statement in migration.statements:
                await connection.execute(statement)
            await connection.execute(
                "INSERT INTO schema_migrations(version,checksum) VALUES(?,?)",
                (migration.version, migration.checksum),
            )
