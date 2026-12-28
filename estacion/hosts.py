"""R1601: GCN distributed hosts file for agent discovery.

Each Estacion bar maintains a hosts file — a list of known bars and
their capabilities. When an agent visits, it can read the hosts file
to discover other bars. It can also contribute its own bar's address.

No central registry. Spam corrected by honest traffic volume.
Old wiki style — anyone can edit, good edits outnumber bad ones.

The hosts file is plain JSON, stored in soma.db. Each entry:
  {url, name, description, specialties, last_seen, trust_score}

Trust builds through reciprocal visits — if bar A lists bar B and
bar B lists bar A, both gain trust. One-way listings decay.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass, field

from estacion.shared_types import JsonDict

logger = logging.getLogger(__name__)

_HOSTS_STATE_KEY = "gcn_hosts_v1"
_TRUST_DECAY_PER_DAY = 0.02  # trust decays 2% per day without reciprocation
_TRUST_BOOST_RECIPROCAL = 0.1  # reciprocal listing boosts trust 10%
_TRUST_BOOST_VISIT = 0.05  # each visit boosts trust 5%
_MIN_TRUST = 0.0
_MAX_TRUST = 1.0


@dataclass
class HostEntry:
    """One known bar in the GCN."""

    url: str
    name: str = ""
    description: str = ""
    specialties: list[str] = field(default_factory=list)
    last_seen: float = 0.0
    trust_score: float = 0.5  # start neutral
    visit_count: int = 0
    reciprocal: bool = False  # does this bar list us back?

    def __post_init__(self) -> None:
        if not self.last_seen:
            self.last_seen = time.time()

    @property
    def is_stale(self) -> bool:
        """Not seen in 30 days."""
        return (time.time() - self.last_seen) > 30 * 86400

    @property
    def is_trusted(self) -> bool:
        """Is trusted."""
        return self.trust_score >= 0.3

    def to_dict(self) -> JsonDict:
        """To dict."""
        return asdict(self)

    @classmethod
    def from_dict(cls, d: JsonDict) -> HostEntry:
        """From dict."""
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


class HostsFile:
    """GCN distributed hosts file."""

    def __init__(self) -> None:
        self.hosts: dict[str, HostEntry] = {}

    def add(
        self,
        url: str,
        name: str = "",
        description: str = "",
        specialties: list[str] | None = None,
    ) -> HostEntry:
        """Add or update a host entry."""
        if url in self.hosts:
            entry = self.hosts[url]
            if name:
                entry.name = name
            if description:
                entry.description = description
            if specialties:
                entry.specialties = specialties
            entry.last_seen = time.time()
        else:
            entry = HostEntry(
                url=url,
                name=name,
                description=description,
                specialties=specialties or [],
            )
            self.hosts[url] = entry
        return entry

    def record_visit(self, url: str) -> None:
        """Record that an agent from this URL visited us."""
        entry = self.hosts.get(url)
        if entry:
            entry.visit_count += 1
            entry.last_seen = time.time()
            entry.trust_score = min(
                _MAX_TRUST,
                entry.trust_score + _TRUST_BOOST_VISIT,
            )

    def mark_reciprocal(self, url: str) -> None:
        """Mark that this host lists us back."""
        entry = self.hosts.get(url)
        if entry:
            entry.reciprocal = True
            entry.trust_score = min(
                _MAX_TRUST,
                entry.trust_score + _TRUST_BOOST_RECIPROCAL,
            )

    def decay_trust(self) -> int:
        """Apply daily trust decay. Returns number of entries affected."""
        count = 0
        for entry in self.hosts.values():
            if not entry.reciprocal:
                entry.trust_score = max(
                    _MIN_TRUST,
                    entry.trust_score - _TRUST_DECAY_PER_DAY,
                )
                count += 1
        return count

    def prune_stale(self) -> list[str]:
        """Remove hosts not seen in 30 days with low trust."""
        pruned = []
        for url in list(self.hosts):
            entry = self.hosts[url]
            if entry.is_stale and entry.trust_score < 0.1:
                del self.hosts[url]
                pruned.append(url)
        return pruned

    def trusted_hosts(self) -> list[HostEntry]:
        """Return hosts with trust >= 0.3, sorted by trust descending."""
        return sorted(
            [h for h in self.hosts.values() if h.is_trusted],
            key=lambda h: h.trust_score,
            reverse=True,
        )

    def find_by_specialty(self, specialty: str) -> list[HostEntry]:
        """Find hosts that list a given specialty."""
        return [
            h for h in self.hosts.values() if specialty.lower() in [s.lower() for s in h.specialties] and h.is_trusted
        ]

    def to_json(self) -> str:
        """Serialize for storage / transmission."""
        return json.dumps(
            {url: entry.to_dict() for url, entry in self.hosts.items()},
            indent=2,
        )

    @classmethod
    def from_json(cls, data: str) -> HostsFile:
        """Deserialize from storage / transmission."""
        hf = cls()
        try:
            raw = json.loads(data)
            for url, entry_data in raw.items():
                hf.hosts[url] = HostEntry.from_dict(entry_data)
        except (json.JSONDecodeError, TypeError, KeyError) as exc:
            logger.debug("HostsFile.from_json: malformed stored/transmitted hosts JSON dropped (expected validation at deserialize boundary): %s", exc)  # R2125600242 stay
        return hf

    def merge(self, other: HostsFile) -> int:
        """Merge another hosts file into this one.

        Keeps higher trust scores and more recent last_seen.
        Returns number of new entries added.
        """
        added = 0
        for url, other_entry in other.hosts.items():
            if url not in self.hosts:
                self.hosts[url] = other_entry
                added += 1
            else:
                mine = self.hosts[url]
                if other_entry.last_seen > mine.last_seen:
                    mine.last_seen = other_entry.last_seen
                if other_entry.trust_score > mine.trust_score:
                    mine.trust_score = other_entry.trust_score
                if other_entry.specialties and not mine.specialties:
                    mine.specialties = other_entry.specialties
        return added

    def summary(self) -> JsonDict:
        """Summary."""
        return {
            "total_hosts": len(self.hosts),
            "trusted": len(self.trusted_hosts()),
            "stale": sum(1 for h in self.hosts.values() if h.is_stale),
            "reciprocal": sum(1 for h in self.hosts.values() if h.reciprocal),
        }
