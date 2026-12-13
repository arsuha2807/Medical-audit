import re


def prescription_value(fact):
    value = " ".join(str(v) for v in (fact.get("fact_value"), fact.get("fact_unit")) if v)
    if fact.get("dose_basis") == "daily":
        value += " в сутки"
    elif fact.get("frequency_per_day") is not None:
        value += f", {fact['frequency_per_day']:g} раз/сут"
    qualifier = {"uncertain": "не подтверждено", "planned": "запланировано"}.get(fact["assertion"])
    return ", ".join(v for v in (value.strip(), qualifier) if v) or "Доза не указана"


def prescription_course(events):
    """Keep earlier doses as evidence, but compare only the latest course after a restart."""
    if all(f.get("treatment_date") for f in events):
        events = sorted(events, key=lambda f: f["treatment_date"].split(".")[::-1])
    course, history = [], []
    state = None
    for fact in events:
        date = fact.get("treatment_date", "")
        if fact["assertion"] in {"present", "uncertain", "planned"}:
            if state == "cancelled":
                if fact["assertion"] != "present" or not (
                    fact.get("fact_value")
                    or re.search(r"\b(?:возобнов|назнач|продолж)", fact.get("evidence", ""), re.IGNORECASE)
                ):
                    continue
                fact["resumed"] = True
                history.append(f"{date} приём возобновлён".strip())
                state = "resumed"
                course = []
            course.append(fact)
        if fact.get("cancelled") and state != "cancelled":
            for prior in course:
                if prior["assertion"] == "present":
                    history.append(f"{prior.get('treatment_date', '')} {prescription_value(prior)}".strip())
            history.append(f"{date} приём отменён".strip())
            state = "cancelled"
    return course, history, state
