"""Local keys shared by native settings and immutable historical snapshots."""

from typing import Annotated

from pydantic import StringConstraints

Reference = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")]
