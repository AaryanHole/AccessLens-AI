"""ORM models. Importing this package registers all ten tables on ``Base.metadata``."""

from app.models.ai_cache import AICache
from app.models.base import Base
from app.models.issue import Issue, IssueNode
from app.models.knowledge import Explanation
from app.models.meta import Meta
from app.models.manual_review import ManualReview, ManualReviewHistory
from app.models.repair import Repair, Verification
from app.models.scan import Scan, ScanEvent, ScanPage

__all__ = [
    "AICache",
    "Base",
    "Explanation",
    "Issue",
    "IssueNode",
    "Meta",
    "Repair",
    "Scan",
    "ScanEvent",
    "ScanPage",
    "ManualReview",
    "ManualReviewHistory",
    "Verification",
]
