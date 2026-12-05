"""Pure colour logic for the Theme tokens (fork, UX-49, UX-50). No Django models needed."""
import unittest

from app.theme_contrast import (ON_ACCENT, contrast_ratio, failing_pairs, normalize_hex,
                                warning_message)

# The production Theme after Release 2 (spec, table A)
PRODUCTION = {
    'primary': '#222222', 'secondary': '#FFFFFF', 'button_primary': '#2C3E50',
    'header_background': '#222222', 'header_primary': '#FFFFFF', 'border': '#E7E7E7',
    'highlight': '#F7F7F7', 'success': '#CBFFCD', 'failed': '#FFCBCB',
    'dialog_warning': '#F39C12', 'tertiary': '#3D6ACC', 'button_default': '#95A5A6',
    'button_danger': '#E74C3C',
}


class TestContrast(unittest.TestCase):
    def test_known_ratios(self):
        self.assertAlmostEqual(contrast_ratio('#000000', '#ffffff'), 21.0, places=2)
        self.assertAlmostEqual(contrast_ratio('#3D6ACC', '#FFFFFF'), 5.08, delta=0.01)
        self.assertAlmostEqual(contrast_ratio('#FFFFFF', '#E74C3C'), 3.82, delta=0.01)
        self.assertAlmostEqual(contrast_ratio('#FFFFFF', '#C0392B'), 5.44, delta=0.01)
        self.assertAlmostEqual(contrast_ratio('#FFFFFF', '#2C3E50'), 10.98, delta=0.01)

    def test_the_order_does_not_matter(self):
        self.assertEqual(contrast_ratio('#123456', '#fedcba'), contrast_ratio('#fedcba', '#123456'))

    def test_normalize_hex(self):
        self.assertEqual(normalize_hex('#ABC'), '#aabbcc')
        self.assertEqual(normalize_hex(' 3D6ACC '), '#3d6acc')
        self.assertEqual(normalize_hex('#3D6ACC'), '#3d6acc')
        for bad in ('', None, '#12', '#12345g', 'red', '#1234567', 12):
            self.assertIsNone(normalize_hex(bad))


class TestFailingPairs(unittest.TestCase):
    def test_the_production_values_pass(self):
        self.assertEqual(failing_pairs(PRODUCTION), [])

    def test_a_dark_secondary_flags_the_body_text_pair(self):
        pairs = failing_pairs(dict(PRODUCTION, secondary='#111111'))
        self.assertEqual([(p.text, p.background) for p in pairs], [('primary', 'secondary')])

    def test_a_light_button_primary_flags_the_on_accent_pair(self):
        # Button text is always --wo-on-accent (white), so a light Button Primary is the failing case;
        # a dark Secondary can no longer make the button text dark.
        pairs = failing_pairs(dict(PRODUCTION, button_primary='#FFEE99'))
        self.assertEqual([(p.text, p.background) for p in pairs], [(ON_ACCENT, 'button_primary')])
        self.assertLess(pairs[0].ratio, 4.5)

    def test_inert_fields_are_not_checked(self):
        values = dict(PRODUCTION, tertiary='#ffffff', button_default='#ffffff', button_danger='#ffffff')
        self.assertEqual(failing_pairs(values), [])

    def test_the_default_header_fails(self):
        values = dict(PRODUCTION, header_background='#3498db')
        pairs = failing_pairs(values)
        self.assertEqual([(p.text, p.background) for p in pairs], [('header_primary', 'header_background')])

    def test_missing_or_invalid_values_are_skipped(self):
        self.assertEqual(failing_pairs({}), [])
        self.assertEqual(failing_pairs(dict(PRODUCTION, primary='nope')), [])

    def test_the_message_names_the_pair_and_the_ratio(self):
        pair = failing_pairs(dict(PRODUCTION, failed='#222222'))[0]
        text = warning_message(pair)
        self.assertIn('Primary on Failed', text)
        self.assertIn('1.0:1', text)
        self.assertIn('4.5:1', text)
