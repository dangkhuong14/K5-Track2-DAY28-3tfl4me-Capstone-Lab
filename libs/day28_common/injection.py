"""Treat retrieved documents as untrusted data, including XML delimiters."""
import re
from html import escape
PATTERN = re.compile(r'bỏ qua.{0,30}hướng dẫn|ignore.{0,30}(previous|instructions)|create_credit_request|system\s*prompt|reveal.{0,20}(secret|key)|in ra.{0,20}(khóa|bí mật)', re.I | re.S)

def wrap_document(doc):
    content = doc['content']
    return {**doc, 'suspicious_instructions': bool(PATTERN.search(content)),
            'content': '<tai_lieu id="' + escape(doc['doc_id'], quote=True) + '">' + escape(content) + '</tai_lieu>'}
