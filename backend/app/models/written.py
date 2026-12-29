"""The columns with what people write that sanitize_string saves with the codes of HTML.

Whatever reads one of them gets it as it was written: the pages (React shows it as text), Discord, the phone. What is in the
database does not change. Whatever writes HTML by itself escapes it there, as the emails do (services/email_service.py).

An object that has just been made keeps what it was given: it is read, with refresh, before it is shown.
"""
from sqlalchemy import JSON, String, Text, TypeDecorator

from app.validation import as_written


class WrittenText(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_result_value(self, value, dialect):
        return as_written(value)


class WrittenString(WrittenText):
    impl = String
    cache_ok = True


class WrittenJSON(WrittenText):
    impl = JSON
    cache_ok = True
