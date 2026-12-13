import re

ICD = re.compile(r"(?<!\w)([A-ZІ]\d{2}(?:\.\d{1,2})?)(?!\w)", re.IGNORECASE)
PRIMARY = re.compile(
    r"\b(?:основной\s+(?:(?:клинический|заключительный)\s+)?диагноз"
    r"|основное\s+заболевание|main\s+diagnosis)\b(?=[ \t]*(?:[:：\r\n]|\(?[A-ZІ]\d{2}\b))"
    r"|^[ \t]*основной(?=[ \t]*:)",
    re.IGNORECASE | re.MULTILINE,
)
DIAGNOSIS = re.compile(r"(?im)^[ \t]*(?:(?:клинический|заключительный)\s+)?(?:диагноз|diagnosis)[ \t]*:")
SECONDARY = re.compile(r"\b(?:сопутств\w*|осложнен\w*|анамнез\w*|secondary diagnosis)\b", re.IGNORECASE)
HEADINGS = re.compile(
    r"^[ \t]*(?:\d+[.)][ \t]+)?(?:"
    r"(?P<discharge>(?:рекомендации|назначения)(?:[ \t]+(?:при|после)[ \t]+выписк[еи])?"
    r"|(?:амбулаторные|медикаментозные)[ \t]+рекомендации"
    r"|(?:лечение|терапия)[ \t]+после[ \t]+выписки|discharge[ \t]+(?:medications|prescriptions|recommendations))"
    r"|(?P<inpatient_exam>(?:(?:данные|результаты)[ \t]+)?"
    r"(?:(?:лабораторн\w*|инструментальн\w*)[ \t]+(?:и[ \t]+(?:лабораторн\w*|инструментальн\w*)[ \t]+)?)?"
    r"(?:обследовани[еяй]|исследовани[еяй]|анализы)(?:[ \t]+в[ \t]+стационаре)?"
    r"|(?:лабораторная|инструментальная)[ \t]+диагностика|inpatient[ \t]+(?:tests|examinations))"
    r"|(?P<inpatient_treatment>лечение[ \t]+в[ \t]+стационаре|стационарное[ \t]+лечение"
    r"|проводилось[ \t]+лечение"
    r"|(?:\d{2}\.\d{2}\.\d{4}:[ \t]*(?:[^:\r\n]{1,120};[ \t]*)?)?таблетированные[ \t]+назначения"
    r"|(?:провед[её]нн?ое|провед[её]но|полученное|получал[аи]?)[ \t]+(?:медикаментозное[ \t]+)?лечение(?:[ \t]+в[ \t]+стационаре)?"
    r"|inpatient[ \t]+treatment)"
    r"|(?P<other>(?:(?:основной|клинический|заключительный|сопутствующий)[ \t]+)?диагноз"
    r"|основное[ \t]+заболевание|сопутствующие(?:[ \t]+заболевания)?|осложнения"
    r"|(?:из[ \t]+)?анамнез\w*(?:[ \t]+\w+){0,3}|(?:с[ \t]+)?жалоб\w*"
    r"|аллергоанамнез|(?:(?:провед[её]нн?ое|провед[её]но|назначенное|полученное|медикаментозное|оперативное|хирургическое)[ \t]+)?лечение(?:[ \t]+в[ \t]+стационаре)?"
    r"|(?:[а-яё]+[ \t]+){1,3}обследования[ \t]+и[ \t]+лечения"
    r"|исход|состояние[ \t]+при[ \t]+выписке|лечащий[ \t]+врач|заведующ\w*[ \t]+отделени\w*))"
    r"[ \t]*(?:[:：][ \t]*|(?=\r?$))",
    re.IGNORECASE | re.MULTILINE,
)
NEXT_FIELD = re.compile(r"(?:^|\n)[ \t]*[А-ЯЁA-Z][А-ЯЁа-яёA-Za-z \t-]{2,75}[:：]")


def main_diagnosis(text: str, recognize_name=None) -> tuple[str | None, str | None]:
    primary = list(PRIMARY.finditer(text))
    markers = primary or list(DIAGNOSIS.finditer(text))
    codes = set()
    names = set()
    for marker in markers:
        candidate = text[marker.end() :].lstrip(" \t:：\n\r")
        candidate = HEADINGS.split(candidate, maxsplit=1)[0]
        candidate = SECONDARY.split(candidate, maxsplit=1)[0]
        candidate = NEXT_FIELD.split(candidate, maxsplit=1)[0]
        matches = list(ICD.finditer(candidate))
        codes.update(match[1].upper().replace("І", "I") for match in matches)
        if len(matches) == 1:
            name = " ".join(ICD.sub("", candidate, count=1).split()).strip(" ()[]:–—-.,;")
            if name and recognize_name:
                name = recognize_name(name[:200]) or name
            if name and len(name) <= 200 and any(character.isalpha() for character in name):
                names.add(name)
    if len(codes) != 1:
        return None, None
    return next(iter(codes)), next(iter(names)) if len(names) == 1 else None


def secondary_codes(text):
    """Only coded entries in the comorbidity field, never codes from free history."""
    for heading in re.finditer(
        r"(?im)^[ \t]*сопутствующ\w*(?:[ \t]+(?:заболевания|диагнозы?))?[ \t]*[:：]", text
    ):
        block = HEADINGS.split(text[heading.end() :], maxsplit=1)[0]
        block = re.split(
            r"(?im)^[ \t]*(?:анамнез|жалобы|госпитализирова|обоснование диагноза)", block, maxsplit=1
        )[0]
        for line in block.splitlines():
            if re.search(r"исключ[её]н|подозрен|под вопросом|\?", line, re.IGNORECASE):
                continue
            for entry in re.split(r"[,;]", line):
                match = ICD.match(entry.lstrip(" \t•–-(["))
                if match:
                    yield match[1].upper().replace("І", "I")


def clinical_sections(text):
    """Return treatment, discharge and examination spans in the original text."""
    headings = list(HEADINGS.finditer(text))
    for index, heading in enumerate(headings):
        if heading.lastgroup == "other":
            continue
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        if text[heading.end() : end].strip():
            yield heading.lastgroup, heading.end(), end


def treatment_sections(text):
    """Keep offsets of documented inpatient treatment, stopping at the next section."""
    for scope, start, end in clinical_sections(text):
        if scope == "inpatient_treatment":
            yield scope, start, end
