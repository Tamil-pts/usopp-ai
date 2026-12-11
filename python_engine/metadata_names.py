"""Keep configured metadata names tied to distinct PLC packet fields."""
from collections import defaultdict
import re


def metadata_display_name(value):
    """Use readable spaces in output captions; retain PLC identities separately."""
    return re.sub(r'\s+', ' ', str(value or '').replace('_', ' ')).strip()


def _collision_key(value):
    return re.sub(r'[^A-Z0-9]+', '', str(value or '').upper())


def resolve_name_collisions(candidates):
    """Reject aliases that merge different source captions in one group.

    Genuine repeated PLC comments remain repeated, so the existing duplicate
    check can report them. Never remove, reorder or merge packet fields.
    """
    rows = [dict(row) for row in candidates]
    warnings = []
    key = _collision_key

    while True:
        buckets = defaultdict(list)
        for index, row in enumerate(rows):
            buckets[key(row['parameter'])].append(index)
        changed = False
        for indexes in buckets.values():
            if len(indexes) < 2 or len({key(rows[i]['plc_parameter']) for i in indexes}) < 2:
                continue
            for index in indexes:
                row = rows[index]
                if key(row['parameter']) == key(row['plc_parameter']):
                    continue
                warnings.append({
                    'plcTag': row['plc_tag'],
                    'plcParameter': row['plc_parameter'],
                    'rejectedName': row['parameter'],
                    'conflictingTags': [rows[i]['plc_tag'] for i in indexes if i != index],
                    'sourceFile': row.get('source_file', ''),
                    'lineNumber': row.get('line_number'),
                    'message': 'Configured alias duplicates a different PLC parameter in this group; retained the PLC source name.',
                })
                row['parameter'] = row['plc_parameter']
                row['mapping_source'] = 'PLC name (conflicting master alias rejected)'
                changed = True
        if not changed:
            return rows, warnings


def suffix_contiguous_array_names(rows):
    """Number a Parameter name repeated by one genuine strided array copy.

    A PLC loop that memcpy's a fixed byte count per iteration under a single
    unchanging comment (for example 40 serial-number slots copied 160 bytes
    at a time) produces several packet rows that legitimately share one PLC
    caption. Left alone, those rows collide in the generated metadata and
    trip the duplicate-parameter check for a reason that is not a mistake.

    A bucket of same-named rows is only renamed when every row also shares
    the same source file and the same resolved element data type, and their
    byte offsets form one unbroken, strictly increasing chain stepping by an
    identical memcpy size -- the signature of a single counter-driven loop.
    Any other repeat (different offsets, sizes, types or files) is left
    untouched so the existing duplicate check still reports it.
    """
    key = _collision_key
    buckets = defaultdict(list)
    for index, row in enumerate(rows):
        buckets[key(row['parameter'])].append(index)

    renamed = [dict(row) for row in rows]
    for indexes in buckets.values():
        if len(indexes) < 2:
            continue
        group = [rows[i] for i in indexes]
        offsets = [row.get('offset') for row in group]
        sizes = [row.get('size') for row in group]
        if any(offset is None for offset in offsets) or any(size is None for size in sizes):
            continue
        if len({row.get('source_file') for row in group}) != 1:
            continue
        if len({key(str(row.get('data_type') or '')) for row in group}) != 1:
            continue
        if len(set(sizes)) != 1:
            continue
        step = sizes[0]
        order = sorted(range(len(group)), key=lambda i: offsets[i])
        ordered_offsets = [offsets[i] for i in order]
        contiguous = all(
            ordered_offsets[pos] == ordered_offsets[pos - 1] + step
            for pos in range(1, len(ordered_offsets))
        )
        if not contiguous:
            continue
        for position, i in enumerate(order, start=1):
            source_index = indexes[i]
            renamed[source_index]['parameter'] = f"{renamed[source_index]['parameter']} {position}"
    return renamed
