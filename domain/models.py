"""Domain entities — named from the problem statement, nothing else.

The problem: technicians search long, model-specific manuals for fault
explanations, inspection requirements, accessory references and service
information, then document tickets separately. A generic chatbot may invent
procedures or use the wrong model.

So the entities are only what that workflow needs: a device identity to
scope the search, a manual document, its page chunks, evidence (a captured
source reference), an answer grounded in evidence, a ticket prepared from
captured sources, a documented part reference, and a staff-set PM plan.
There is deliberately no asset/inventory, analytics, or role entity.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class DeviceIdentity:
    """Exact manufacturer + model. This is the safety scope for every search."""
    manufacturer: str
    model: str

    @property
    def label(self):
        return f"{self.manufacturer} — {self.model}"


@dataclass(frozen=True)
class SourceReference:
    """One captured piece of evidence: verbatim excerpt + where it came from."""
    manual_name: str
    page: int
    excerpt: str
    manufacturer: str = ""
    model: str = ""
    score: float = 0.0
    locator: str = ""  # e.g. "section: Safety" / "lines 10-20" for non-PDF files

    @property
    def citation(self):
        if self.locator:
            return f"[{self.manual_name}, {self.locator}]"
        return f"[{self.manual_name}, p. {self.page}]"

    def to_dict(self):
        return {
            "manual_name": self.manual_name, "page": self.page,
            "text": self.excerpt, "manufacturer": self.manufacturer,
            "model": self.model, "score": self.score,
            "citation": self.citation, "locator": self.locator,
        }


@dataclass
class Answer:
    """Result of asking a manual. `status` is one of the safety-gate outcomes:

    blocked_no_device | no_manual | not_found | evidence_only | answered
    Only `answered` contains AI text, and only alongside its sources.
    """
    status: str
    device: object = None            # DeviceIdentity or None
    question: str = ""
    sources: list = field(default_factory=list)   # list[SourceReference]
    ai_text: str = ""
    note: str = ""

    @property
    def citations(self):
        return ", ".join(s.citation for s in self.sources)


@dataclass
class ChatAnswer:
    """Result of chatting with uploaded files. Same safety idea as Answer:
    status: no_files | not_found | evidence_only | answered.
    Only `answered` contains AI text, and only alongside its sources."""
    status: str
    question: str = ""
    sources: list = field(default_factory=list)  # list[SourceReference]
    ai_text: str = ""
    note: str = ""

    @property
    def citations(self):
        return ", ".join(s.citation for s in self.sources)
