import copy
import unittest

from python_engine.metadata_names import resolve_name_collisions, suffix_contiguous_array_names


def candidate(source, tag, alias=None):
    return {
        'plc_parameter': source,
        'plc_tag': tag,
        'parameter': alias if alias is not None else source,
        'mapping_source': 'master' if alias is not None else 'PLC',
        'source_file': 'mms_nw_rCyclic.st',
        'line_number': 498,
    }


def array_row(name, tag, offset, size=4, data_type='DINT', source_file='mms_nw_rCyclic.st'):
    row = candidate(name, tag)
    row.update({'offset': offset, 'size': size, 'data_type': data_type, 'source_file': source_file})
    return row


class MetadataNameTests(unittest.TestCase):
    def test_wrong_alias_cannot_replace_different_parameter(self):
        candidates = [
            candidate('Delivery Stoppage Time Minute', 'SHIFT[30]', 'Sliver Monitor Stops'),
            candidate('Sliver Monitor Stops', 'SHIFT[32]'),
        ]
        original = copy.deepcopy(candidates)
        rows, warnings = resolve_name_collisions(candidates)
        self.assertEqual([r['parameter'] for r in rows],
                         ['Delivery Stoppage Time Minute', 'Sliver Monitor Stops'])
        self.assertEqual([r['plc_tag'] for r in rows], ['SHIFT[30]', 'SHIFT[32]'])
        self.assertEqual(candidates, original)
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]['rejectedName'], 'Sliver Monitor Stops')
        self.assertEqual(warnings[0]['conflictingTags'], ['SHIFT[32]'])
        self.assertEqual(warnings[0]['lineNumber'], 498)

    def test_actual_repeated_plc_captions_remain_visible(self):
        candidates = [candidate('Length', 'hmi_current_length'),
                      candidate('Length', 'Thick_Place_LENGTH')]
        rows, warnings = resolve_name_collisions(candidates)
        self.assertEqual(rows, candidates)
        self.assertEqual(warnings, [])

    def test_distinct_legitimate_aliases_are_preserved(self):
        candidates = [candidate('Previous_Shift_Web_Guide_stops', 'SHIFT[27]', 'Web guide Stoppage'),
                      candidate('Previous_Shift_Coilerstops', 'SHIFT[28]', 'Coiler Stoppage')]
        rows, warnings = resolve_name_collisions(candidates)
        self.assertEqual(rows, candidates)
        self.assertEqual(warnings, [])

    def test_reverted_alias_collision_is_checked_again(self):
        candidates = [candidate('Alpha', 'a', 'Beta'),
                      candidate('Beta', 'b'),
                      candidate('Gamma', 'c', 'Alpha')]
        rows, warnings = resolve_name_collisions(candidates)
        self.assertEqual([r['parameter'] for r in rows], ['Alpha', 'Beta', 'Gamma'])
        self.assertEqual(len(warnings), 2)

    def test_punctuation_and_case_do_not_hide_a_collision(self):
        candidates = [candidate('Delivery minutes', 'a', 'sliver_monitor-stops'),
                      candidate('Sliver Monitor Stops', 'b')]
        rows, warnings = resolve_name_collisions(candidates)
        self.assertEqual(rows[0]['parameter'], 'Delivery minutes')
        self.assertEqual(len(warnings), 1)

    def test_groups_are_resolved_independently(self):
        first, warnings = resolve_name_collisions([candidate('Delivery minutes', 'a', 'Stops')])
        second, other_warnings = resolve_name_collisions([candidate('Stops', 'b')])
        self.assertEqual(first[0]['parameter'], 'Stops')
        self.assertEqual(second[0]['parameter'], 'Stops')
        self.assertEqual(warnings + other_warnings, [])


class ContiguousArrayNameTests(unittest.TestCase):
    def test_strided_memcpy_loop_gets_numbered(self):
        rows = [
            array_row('Sl no B&R module', 'BR_HW_SR_NO[0]', 0),
            array_row('Sl no B&R module', 'BR_HW_SR_NO[1]', 4),
            array_row('Sl no B&R module', 'BR_HW_SR_NO[2]', 8),
        ]
        renamed = suffix_contiguous_array_names(rows)
        self.assertEqual([r['parameter'] for r in renamed],
                          ['Sl no B&R module 1', 'Sl no B&R module 2', 'Sl no B&R module 3'])
        self.assertEqual(rows, [array_row('Sl no B&R module', 'BR_HW_SR_NO[0]', 0),
                                 array_row('Sl no B&R module', 'BR_HW_SR_NO[1]', 4),
                                 array_row('Sl no B&R module', 'BR_HW_SR_NO[2]', 8)])

    def test_out_of_order_rows_are_numbered_by_offset(self):
        rows = [
            array_row('Sl no B&R module', 'BR_HW_SR_NO[2]', 8),
            array_row('Sl no B&R module', 'BR_HW_SR_NO[0]', 0),
            array_row('Sl no B&R module', 'BR_HW_SR_NO[1]', 4),
        ]
        renamed = suffix_contiguous_array_names(rows)
        self.assertEqual([r['parameter'] for r in renamed],
                          ['Sl no B&R module 3', 'Sl no B&R module 1', 'Sl no B&R module 2'])

    def test_accidental_duplicate_with_a_gap_stays_untouched(self):
        rows = [
            array_row('Length', 'hmi_current_length', 0),
            array_row('Length', 'Thick_Place_LENGTH', 40),
        ]
        renamed = suffix_contiguous_array_names(rows)
        self.assertEqual(renamed, rows)

    def test_different_data_types_stay_untouched(self):
        rows = [
            array_row('Sl no B&R module', 'A[0]', 0, data_type='DINT'),
            array_row('Sl no B&R module', 'B[0]', 4, data_type='REAL'),
        ]
        renamed = suffix_contiguous_array_names(rows)
        self.assertEqual(renamed, rows)

    def test_different_source_files_stay_untouched(self):
        rows = [
            array_row('Sl no B&R module', 'A[0]', 0, source_file='file1.st'),
            array_row('Sl no B&R module', 'A[1]', 4, source_file='file2.st'),
        ]
        renamed = suffix_contiguous_array_names(rows)
        self.assertEqual(renamed, rows)

    def test_missing_offset_or_size_stays_untouched(self):
        rows = [
            array_row('Sl no B&R module', 'A[0]', None),
            array_row('Sl no B&R module', 'A[1]', 4),
        ]
        renamed = suffix_contiguous_array_names(rows)
        self.assertEqual(renamed, rows)

    def test_non_contiguous_offsets_stay_untouched(self):
        rows = [
            array_row('Sl no B&R module', 'A[0]', 0),
            array_row('Sl no B&R module', 'A[1]', 100),
        ]
        renamed = suffix_contiguous_array_names(rows)
        self.assertEqual(renamed, rows)

    def test_unique_names_are_unaffected(self):
        rows = [array_row('Alpha', 'a[0]', 0), array_row('Beta', 'b[0]', 4)]
        renamed = suffix_contiguous_array_names(rows)
        self.assertEqual(renamed, rows)


if __name__ == '__main__':
    unittest.main()
