from dataclasses import dataclass, field


@dataclass
class TemplateDefinition:
    template_id: str
    description: str
    template: str
    required_ending: str = "engagement"
    required_opener: str | None = None


@dataclass
class RomanStyleProfile:
    compact_instruction_rules: list[str]
    do_rules: list[str]
    dont_rules: list[str]
    templates: dict[str, TemplateDefinition]
    opinion_markers: list[str]
    domain_keywords: list[str]


@dataclass
class CompanyReferenceGuide:
    corpus_id: str
    name: str
    instruction_excerpt: str
    profile_excerpt: str


@dataclass
class StylePromptPayload:
    selected_template_id: str
    selected_template: TemplateDefinition
    condensed_rules: list[str]
    do_rules: list[str]
    dont_rules: list[str]
    style_examples: list[str] = field(default_factory=list)
    company_reference_excerpt: str | None = None
