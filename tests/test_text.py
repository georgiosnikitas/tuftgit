"""Text layout against Chromium, which renders the simulator.

chrome_text.json was measured in Chromium with the simulator's fonts and CSS:
  prewrap   [text, width, size, line starts] for white-space: pre-wrap sans text;
            the starts index the text with CR and FF removed (Chrome lays those out
            as zero-width glue);
  wrap      [text, width, pre, lines] for 16px sans, lines as Chrome shows them;
  ellipsize [text, width, weight, size, letter-spacing, shown text];
  tokenize  [line, language, the simulator's tokenize() output]."""
import json
import os
import unittest

import support
import text

HERE = os.path.dirname(os.path.abspath(__file__))
SANS = text.Face(os.path.join(support.ASSETS, "sans.af"), False)
BOLD = text.Face(os.path.join(support.ASSETS, "sans-bold.af"), False)

with open(os.path.join(HERE, "chrome_text.json"), encoding="utf-8") as _handle:
    CHROME = json.load(_handle)


def line_starts(source, size, width):
    marks = []
    text.wrap(SANS, source, size, width, 0, True, None, marks)
    count = len(source) - source.count("\r") - source.count("\x0c")
    return sorted({start for start, _ in marks if 0 < start < count})


class Chrome(unittest.TestCase):
    def test_pre_wrap_line_starts(self):
        for source, width, size, expected in CHROME["prewrap"]:
            with self.subTest(text=source, width=width, size=size):
                self.assertEqual(line_starts(source, size, width), expected)

    def test_wrapped_lines(self):
        for source, width, pre, expected in CHROME["wrap"]:
            with self.subTest(text=source, width=width, pre=pre):
                lines = [line.replace("\xad", "") for line in text.wrap(SANS, source, 16, width, 0, pre)]
                self.assertEqual(lines, expected)

    def test_ellipsis(self):
        for source, width, weight, size, spacing, expected in CHROME["ellipsize"]:
            face = BOLD if weight == 700 else SANS
            with self.subTest(text=source, width=width, weight=weight, size=size, spacing=spacing):
                self.assertEqual(text.ellipsize(face, source, size, width, spacing), expected)

    def test_syntax_tokens(self):
        tokenize = support.import_ui().tokenize
        for line, language, expected in CHROME["tokenize"]:
            with self.subTest(line=line, language=language):
                self.assertEqual([list(token) for token in tokenize(line, language)], expected)


class Regressions(unittest.TestCase):
    """Cases measured in Chromium while fixing pre-wrap carriage-return and
    soft-hyphen handling."""

    def test_latin1_pair_cache_is_bounded(self):
        saved = text._PAIRS.copy()
        try:
            text._PAIRS.clear()
            chars = [chr(codepoint) for codepoint in range(0x80, 0xA0)]
            for prev in chars:
                for ch in chars:
                    pair = prev + ch
                    expected = text.linebreak.Breaks(pair).allows(1)
                    self.assertEqual(text._fast("", prev, ch), expected)
            self.assertLessEqual(len(text._PAIRS), text._PAIR_CACHE_LIMIT)
        finally:
            text._PAIRS.clear()
            text._PAIRS.update(saved)

    def test_trailing_soft_hyphen_space_and_cr_stay_on_one_line(self):
        self.assertEqual(line_starts("fn/76)\xad \r", 10, 33.6), [])

    def test_a_cr_before_a_hyphen_blocks_the_hyphen_digit_break(self):
        # Blink breaks "-" before a digit only after an ASCII letter or digit,
        # and it sees the CR in the text content. Measured in Chromium at 28.215px.
        self.assertEqual(line_starts("aa h-5", 11, 28.215), [5])
        self.assertEqual(line_starts("aa h\r-5", 11, 28.215), [3])

    def test_a_soft_hyphen_break_counts_the_hyphen_width(self):
        source = CHROME["prewrap"][0][0]
        self.assertEqual(line_starts(source, 11, 252.808), [38])


if __name__ == "__main__":
    unittest.main()
