"""Contracts of the brief and the outline. The outline is the only input of the deck builder."""

import re
import unicodedata
from typing import Annotated, Literal, Union

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

_CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f\u2028\u2029]")


def _multi_line(value: str) -> str:
    if _CONTROL.search(value):
        raise ValueError("control characters are not allowed")
    # Spaces, direction marks and the backticks of code spans leave nothing to see on the slide
    if not any(char != "`" and unicodedata.category(char)[0] not in "CZ" for char in value):
        raise ValueError("must not be blank")
    return value


def _one_line(value: str) -> str:
    if "\n" in value or "\r" in value:
        raise ValueError("must be a single line, without line breaks")
    return _multi_line(value)


def _code(value: str) -> str:
    """Same line endings everywhere, spaces instead of tabs, no blank edges. Indentation survives."""
    value = value.replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ")
    value = "\n".join(line.rstrip(" ") for line in value.split("\n")).strip("\n")
    return _multi_line(value)


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1), AfterValidator(_one_line)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1), AfterValidator(_multi_line)]
Code = Annotated[str, AfterValidator(_code)]
SlideId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,30}$")]

LEVELS = ("building_blocks", "orchestration", "agent", "harness")
Section = Literal["opening", "building_blocks", "orchestration", "agent", "harness", "comparison", "process", "closing"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- slide content, one model per template ---


class TitleContent(Strict):
    subtitle: Text
    presenters: Text


class BulletsContent(Strict):
    """General explanation. `purpose` marks the slides the assignment requires by name."""

    purpose: Literal["goals", "explain", "summary"]
    bullets: list[Text] = Field(min_length=2, max_length=6)


class MechanismContent(Strict):
    """How a level works, next to its main API."""

    transition: Text | None = Field(description="One sentence linking to the previous level; null for the first level")
    bullets: list[Text] = Field(min_length=2, max_length=5)
    api: Code = Field(description="The central API calls of the level, as short Python lines")


class CodeContent(Strict):
    """A code example. The full program is: code of `depends_on` slides + `code` + `input`."""

    takeaway: Text
    code: Code
    depends_on: list[SlideId] = Field(description="IDs of earlier code slides whose code must run first")
    input: Code = Field(description="Python lines that run the example and print its result")
    expected_output: Code
    output_kind: Literal["measured", "illustration"] = Field(
        description="measured: running the program locally, without a model, prints exactly expected_output"
    )
    code_origin: Literal["source", "adaptation", "new"] = Field(
        description="source: copied from a listed source; adaptation: our change of one; new: written for this deck"
    )


class OutcomeContent(Strict):
    expected_result: Text
    limitation: Text
    use_case: Text
    developer_responsibility: Text


class TableContent(Strict):
    """Columns are in reading order: the first one appears on the right."""

    columns: list[Text] = Field(min_length=2, max_length=5)
    rows: list[list[Text]] = Field(min_length=2, max_length=7)


class DiagramItem(Strict):
    label: Text
    detail: Text


class DiagramContent(Strict):
    """layers: the first item is the bottom layer. flow: items are steps, drawn right to left."""

    style: Literal["layers", "flow"]
    items: list[DiagramItem] = Field(min_length=3, max_length=8)


class SourcesContent(Strict):
    entries: list[Text] = Field(min_length=1, max_length=16, description="IDs from sources.json")


# --- slides ---


class SlideBase(Strict):
    id: SlideId
    title: Text
    section: Section
    notes: Notes = Field(description="Hebrew speaker notes that explain the slide")
    source_ids: list[Text] = Field(min_length=1)


class TitleSlide(SlideBase):
    kind: Literal["title"]
    content: TitleContent


class BulletsSlide(SlideBase):
    kind: Literal["bullets"]
    content: BulletsContent


class MechanismSlide(SlideBase):
    kind: Literal["mechanism"]
    content: MechanismContent


class CodeSlide(SlideBase):
    kind: Literal["code"]
    content: CodeContent


class OutcomeSlide(SlideBase):
    kind: Literal["outcome"]
    content: OutcomeContent


class TableSlide(SlideBase):
    kind: Literal["table"]
    content: TableContent


class DiagramSlide(SlideBase):
    kind: Literal["diagram"]
    content: DiagramContent


class SourcesSlide(SlideBase):
    kind: Literal["sources"]
    content: SourcesContent


Slide = Annotated[
    Union[TitleSlide, BulletsSlide, MechanismSlide, CodeSlide, OutcomeSlide, TableSlide, DiagramSlide, SourcesSlide],
    Field(discriminator="kind"),
]


class Outline(Strict):
    deck_title: Text
    language: Literal["he"]
    scenario: Text
    slides: list[Slide] = Field(min_length=1)


# --- prepared inputs ---


class Source(BaseModel):
    id: Text
    title: Text
    url: Annotated[str, StringConstraints(pattern=r"^https://\S+$")]
    type: Text
    checked: Text


class SourceList(BaseModel):
    sources: list[Source]


class Brief(Strict):
    audience: Text
    goals: list[Text] = Field(min_length=1)
    scenario: Text
    language: Literal["he"]
    slide_count_min: int = Field(ge=20, le=24)
    slide_count_max: int = Field(ge=20, le=24)
    allowed_sources: list[Text] = Field(min_length=1)
    presenters: list[Text] = Field(min_length=1, description="Names for the title slide")

    @model_validator(mode="after")
    def _range(self):
        if self.slide_count_min > self.slide_count_max:
            raise ValueError("slide_count_min is larger than slide_count_max")
        return self
