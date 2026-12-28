#!/usr/bin/env python3
"""HTML 生成のエスケープ／置換に関するセキュリティ回帰テスト。

依存ゼロ（stdlib unittest）。fixture はインライン dict。
実行: python3 scripts/tests/test_html_escaping.py
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eventstorming_build import DMLDocument, esc, render_html  # noqa: E402


class TestEsc(unittest.TestCase):
    def test_escapes_angle_brackets_and_amp(self):
        self.assertEqual(esc("<script>&"), "&lt;script&gt;&amp;")

    def test_escapes_quotes(self):
        """属性値へ埋め込まれても抜け出せないよう引用符もエスケープする。"""
        out = esc('" onmouseover=alert(1) x="')
        self.assertNotIn('"', out)
        out = esc("' onmouseover=alert(1) x='")
        self.assertNotIn("'", out)


class TestRenderHtmlReplacement(unittest.TestCase):
    """DML 由来のバックスラッシュが re.sub の後方参照として解釈されないこと。"""

    def _doc(self, **session):
        return DMLDocument(
            session={"id": "s", "domain": "D", "phase": "1", **session},
            model={},
        )

    def test_backslash_in_domain(self):
        html = render_html(self._doc(domain=r"Payments \1 domain"))
        self.assertIn(r"Payments \1 domain", html)

    def test_group_reference_in_goal(self):
        html = render_html(self._doc(goal=r"match \g<0> pattern"))
        self.assertIn(r"match \g&lt;0&gt; pattern", html)


PAYLOAD = "\"'><x-xss>"
SAMPLE = Path(__file__).resolve().parents[2] / "examples" / "sample.dml.yaml"


def _inject(node):
    """全ての文字列の末尾にペイロードを足す（同じ変換なので識別子どうしの参照は保たれる）。"""
    if isinstance(node, dict):
        return {k: _inject(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_inject(v) for v in node]
    if isinstance(node, str):
        return node + PAYLOAD
    return node


class TestNoRawMarkupFromDml(unittest.TestCase):
    """DML のどの文字列フィールドからも生のタグが HTML に出ないこと（stored XSS の回帰）。"""

    def test_payload_in_every_string_is_escaped(self):
        import yaml

        from eventstorming_build import load_dml_document

        model = _inject(yaml.safe_load(SAMPLE.read_text(encoding="utf-8")))
        html = render_html(load_dml_document(yaml.safe_dump(model, allow_unicode=True)))
        self.assertIn("&lt;x-xss&gt;", html)  # ペイロードが出力に載っている（空振りでない）
        self.assertNotIn("<x-xss>", html)


class TestMermaidSubresourceIntegrity(unittest.TestCase):
    """CDN から読む Mermaid は版を固定し SRI で検証する（サプライチェーン対策）。"""

    def setUp(self):
        self.html = render_html(DMLDocument(session={"id": "s", "domain": "D", "phase": "1"}, model={}))

    def test_pinned_version_with_integrity(self):
        import re

        tag = re.search(r"<script[^>]*mermaid[^>]*>", self.html)
        self.assertIsNotNone(tag)
        self.assertRegex(tag.group(0), r"mermaid@\d+\.\d+\.\d+/")
        self.assertRegex(tag.group(0), r'integrity="sha384-[A-Za-z0-9+/=]+"')
        self.assertIn('crossorigin="anonymous"', tag.group(0))

    def test_artifact_strips_cdn_script(self):
        from eventstorming_build import strip_for_artifact

        out = strip_for_artifact(self.html)
        self.assertNotIn("cdn.jsdelivr.net", out)
        self.assertNotIn("mermaid.initialize", out)


if __name__ == "__main__":
    unittest.main()
