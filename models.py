from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from . import config


class Status(str, Enum):
    PASS = "PASS"
    REVIEW = "REVIEW"
    DISCOVERED = "DISCOVERED"
    NOT_FOUND = "NOT FOUND"
    FAILED = "LOOKUP FAILED"


@dataclass
class Entity:
    qid: str
    exists: bool = True
    labels: dict[str, str] = field(default_factory=dict)
    aliases: list[str] = field(default_factory=list)
    descriptions: dict[str, str] = field(default_factory=dict)
    sitelinks: dict[str, str] = field(default_factory=dict)     # dbname -> title
    p31: list[str] = field(default_factory=list)
    p131: list[str] = field(default_factory=list)
    census: str = ""
    lgd: str = ""
    coords: tuple[float, float] | None = None
    redirected_from: str = ""

    @property
    def label(self) -> str:
        return self.labels.get("en") or next(iter(self.labels.values()), "")

    @property
    def has_label(self) -> bool:
        return bool(self.labels)

    @property
    def description(self) -> str:
        return self.descriptions.get("en") or next(iter(self.descriptions.values()), "")

    def all_names(self) -> list[str]:
        names = list(self.labels.values()) + list(self.aliases) + list(self.sitelinks.values())
        return [n for n in dict.fromkeys(names) if n]

    def wikipedias(self) -> list[str]:
        langs = [k[:-4].replace("_", "-") for k in self.sitelinks
                 if k.endswith("wiki") and k not in config.NON_LANG_SITES]
        return sorted(langs)


@dataclass
class RowInput:
    idx: int
    state: str = ""
    district: str = ""
    subdistrict: str = ""
    village: str = ""
    census: str = ""
    lgd: str = ""
    wd_raw: str = ""
    dc_raw: str = ""
    wd_name: str = ""
    comment: str = ""


@dataclass
class Match:
    qid: str
    confidence: float = 0.0
    level: str = "none"              # code | strong | moderate | weak | none
    name_kind: str = "missing"
    name_ok: bool = False
    bad_type: bool = False
    reasons: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    source: str = ""

    @property
    def accept_for_discovery(self) -> bool:
        return (self.level == "code" or (self.name_ok and self.level in ("strong", "moderate")
                                         and not self.bad_type)) and self.confidence >= 0.75


@dataclass
class AuditResult:
    idx: int
    status: Status
    comment: str
    confidence: float = 0.0
    qid: str = ""                    # the entity this verdict is about
    suggested_qid: str = ""
    suggested_dc: str = ""
    suggested_name: str = ""
    wikis: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    coords: tuple[float, float] | None = None
    errors: list[str] = field(default_factory=list)
