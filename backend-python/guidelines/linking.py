"""Assign a quantity to a medication using its local text and table context."""

import re

from domain.drugs import class_mentions, drug_mentions, table_medication

from guidelines.grammar import PATTERNS
from guidelines.quantities import dose_bridge


class DoseLinker:
    def __init__(self, source, table):
        self.source = source
        self.table = table
        self.previous = None, 0
        self.cells = source.source_text.split("|")
        self.headers = source.table_header.split("|")
        mentions = drug_mentions(source.source_text) + class_mentions(source.source_text)
        self.table_entry = (
            table_medication(source.source_text, source.table_header) if table and not mentions else None
        )
        if self.table_entry:
            mentions = [self.table_entry]
        self.mentions = sorted(mentions, key=lambda item: item[0].start())
        self.names = {name for _, name in mentions}

    def nearest(self, match):
        return next((pair for pair in reversed(self.mentions) if pair[0].end() <= match.start()), None)

    def link(self, match, quantity_start, nearest, heading, column, compound):
        text = self.source.source_text
        drug = self.source.drug
        header = self.source.table_header
        context = self.source.context
        table = self.table
        names, mentions = self.names, self.mentions
        last_linked, last_end = self.previous
        row_subjects = table_subjects(table, self.table_entry, heading, column, self.headers, self.cells)
        linked_name = None
        link_method = None
        shared_with = []
        bridge = text[nearest[0].end() : quantity_start] if nearest else ""
        following = [(m, name) for m, name in mentions if m.start() >= match.end()]
        after = following[0] if following else None
        if nearest and dose_bridge(bridge):
            linked_name = nearest[1]
            link_method = "adjacent_name"
        elif after and dose_bridge(
            re.sub(r"^\s*для\s+", "", text[match.end() : after[0].start()], flags=re.IGNORECASE)
        ):
            linked_name, link_method = after[1], "following_name"
        elif table and row_subjects:
            if drug in row_subjects:
                linked_name = drug
                shared_with = sorted(row_subjects - {drug})
            else:
                linked_name = next(iter(sorted(row_subjects)))
            link_method = "table_group" if len(row_subjects) > 1 else "table_subject"
        elif table and len(names) == 1:
            linked_name = next(iter(names))
            link_method = "table_row"
        elif (
            not mentions
            and drug
            and (not table or not drug_mentions(header) or len({n for _, n in drug_mentions(header)}) == 1)
            and any(
                drug in {name for _, name in drug_mentions(value) + class_mentions(value)}
                for value in [header, *context]
            )
        ):
            linked_name = drug
            link_method = "source_context"
        elif (
            last_linked
            and not any(
                m.start() >= last_end and m.end() <= match.start() and name != last_linked
                for m, name in mentions
            )
            and re.search(PATTERNS["next_phase"], text[last_end : match.start()], re.IGNORECASE)
        ):
            linked_name, link_method = last_linked, "dose_continuation"
        elif (
            nearest
            and len(bridge) < 2000
            and (
                len(names) == 1
                or re.search(PATTERNS["subject_prefix"], text[: nearest[0].start()], re.IGNORECASE)
                or re.search(PATTERNS["prescription"], bridge, re.IGNORECASE)
            )
            and (
                re.search(PATTERNS["administration"], bridge, re.IGNORECASE)
                or re.search(PATTERNS["dose_prefix"], text[: nearest[0].start()], re.IGNORECASE)
            )
            and not re.search(PATTERNS["other_subject"], bridge, re.IGNORECASE)
        ):
            linked_name, link_method = nearest[1], "named_dosing_paragraph"
        if compound and len(names) > 1:
            linked_name = None
            link_method = None
        if linked_name:
            self.previous = linked_name, match.end()
        return linked_name, link_method, shared_with


def table_subjects(table, table_entry, heading, column, headers, cells):
    row_subjects = set()
    if table:
        row_subjects = (
            {table_entry[1]}
            if table_entry
            else {name for _, name in drug_mentions(heading) + class_mentions(heading)}
        )
        for candidate in range(column, -1, -1):
            if row_subjects:
                break
            candidate_header = headers[candidate] if candidate < len(headers) else ""
            if (
                re.search(PATTERNS["medication_column"], candidate_header, re.IGNORECASE)
                or candidate == 0
                and not re.search(
                    PATTERNS["excluded_column"], candidate_header + " " + cells[0], re.IGNORECASE
                )
            ):
                row_subjects = {
                    name for _, name in drug_mentions(cells[candidate]) + class_mentions(cells[candidate])
                }
                if row_subjects:
                    break

    return row_subjects
