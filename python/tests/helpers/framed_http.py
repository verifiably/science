"""Scripted HTTP answers framed the way a real server frames them.

`FramedResponse` offers what the transport reads from `http.client.HTTPResponse`.
`Origin` serves one body with a validator and byte ranges, and can cut each answer."""
from __future__ import annotations

from collections import deque
from http.client import HTTPMessage
from io import BytesIO


class FramedResponse(BytesIO):
    """`ending` is raised by a read the remaining bytes cannot fill, losing them, as a
    buffered socket read does. Content-Length is the body's unless `headers` gives one."""

    def __init__(self, status=200, data=b"", headers=(), *, chunked=False, ending=None):
        super().__init__(data)
        self.status, self.chunked, self.ending = status, chunked, ending
        framing = {"Transfer-Encoding": "chunked"} if chunked else {"Content-Length": str(len(data))}
        self.headers = HTTPMessage()
        for name, value in (framing | dict(headers)).items():
            self.headers[name] = value
        self.reads = []

    def getheader(self, name):
        return self.headers.get(name)

    def getheaders(self):
        return self.headers.items()

    def read(self, amount=-1):
        self.reads.append(amount)
        chunk = super().read(amount)
        if self.ending is not None and len(chunk) < amount:
            raise self.ending
        return chunk


class Connection:
    """`answer` is a response, an exception, or a function from the request headers to either."""

    def __init__(self, answer):
        self.answer = answer

    def request(self, method, target, headers):
        assert method == "GET"
        self.headers = headers

    def getresponse(self):
        answer = self.answer(self.headers) if callable(self.answer) else self.answer
        if isinstance(answer, Exception):
            raise answer
        return answer

    def close(self):
        pass


class Origin:
    """Each contact takes the next cut: the bytes sent before a reset, or None to send the rest.
    With no cut left it sends the rest. `asked` holds the first byte each contact requested."""

    def __init__(self, body, cuts=(), tag='"v1"'):
        self.body, self.cuts, self.tag = body, deque(cuts), tag
        self.asked, self.answers = [], []

    def __call__(self, headers):
        start = 0
        if headers.get("Range") and headers.get("If-Range") == self.tag:
            start = int(headers["Range"].removeprefix("bytes=").removesuffix("-"))
        rest = self.body[start:]
        cut = self.cuts.popleft() if self.cuts else None
        sent = {"Content-Length": str(len(rest))}
        if self.tag:
            sent["ETag"] = self.tag
        if start:
            sent["Content-Range"] = f"bytes {start}-{len(self.body) - 1}/{len(self.body)}"
        answer = FramedResponse(206 if start else 200, rest[:cut], sent,
                                ending=None if cut is None else ConnectionResetError())
        self.asked.append(start)
        self.answers.append(answer)
        return answer
