"""Database models.

Every model must be imported here. Alembic's autogenerate only sees tables
that have been registered on Base.metadata by the time it looks, so a model
that is not imported in this file will be silently missing from migrations --
a failure that shows up much later, as a missing table in production.
"""

from app.db import Base
from app.models.content import (
    Article,
    ArticleCity,
    ArticleCompany,
    ArticleContent,
    ArticleIndustry,
    ExtractedFact,
    Story,
    Tender,
)
from app.models.impact import ImpactCoefficient, ImpactEstimate
from app.models.matching import (
    Match,
    Notification,
    NotificationItem,
    SavedSearch,
)
from app.models.monitoring import (
    AuditLog,
    Incident,
    JobRun,
    LlmCache,
    LlmCallLog,
    LogEntry,
    PipelineEvent,
    TopicSeed,
    TranslationLog,
)
from app.models.social import CompanySocialProfile, SocialFinding, SocialPost
from app.models.source import Source, SourceFetchLog
from app.models.workspace import (
    CityPrice,
    Mute,
    PriceWatch,
    ProfileAudit,
    PushSubscription,
    Regulation,
    Share,
    TeamInvite,
    TenderMatch,
)
from app.models.user import (
    BusinessBrief,
    BusinessDependency,
    BusinessProfile,
    CompanyAlias,
    CompanyDevelopment,
    Session,
    TrackedCompany,
    User,
    UserCity,
    UserTopic,
)

__all__ = [
    "Base",
    # content
    "Article",
    "ArticleCity",
    "ArticleCompany",
    "ArticleContent",
    "ArticleIndustry",
    "ExtractedFact",
    "Story",
    "Tender",
    # sources
    "Source",
    "SourceFetchLog",
    # social
    "CompanySocialProfile",
    "SocialFinding",
    "SocialPost",
    # users
    "BusinessBrief",
    "BusinessDependency",
    "BusinessProfile",
    "CompanyAlias",
    "CompanyDevelopment",
    "Session",
    "TrackedCompany",
    "User",
    "UserCity",
    "UserTopic",
    # matching and delivery
    "Match",
    "Notification",
    "NotificationItem",
    "SavedSearch",
    # impact
    "ImpactCoefficient",
    "ImpactEstimate",
    # monitoring
    "AuditLog",
    "Incident",
    "JobRun",
    "LlmCache",
    "LlmCallLog",
    "LogEntry",
    "PipelineEvent",
    "TopicSeed",
    "TranslationLog",
]
