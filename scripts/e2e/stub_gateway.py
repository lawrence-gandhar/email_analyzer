"""A stand-in for the AI gateway, for the end-to-end check only. Answers by looking at the prompt."""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def _send(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send(200, {"data": [{"id": "stub"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        name = body["response_format"]["json_schema"]["name"]
        text = " ".join(m["content"] for m in body["messages"])
        email = body["messages"][-1]["content"]  # the email alone: the instructions mention cancelling too
        if "BOOM" in text and name == "SentimentReply":
            return self._send(500, {})
        if name == "SentimentReply":
            reply = {"label": "negative" if "refund" in text.lower() else "positive", "score": -0.6,
                     "reason": "The sender asks for money back.", "evidence": ["refund", "this quote is not in the email"]}
        elif name == "SignalsReply":
            threat = "we will cancel" in email
            reply = {"frustration": "strong" if threat else "none", "frustration_quote": "we will cancel" if threat else "",
                     "items": [{"kind": "cancellation_threat", "note": "", "quote": "we will cancel"}] if threat else [],
                     "observations": [{"kind": "trust_concern", "topic": "", "value": "", "note": "They may leave.",
                                       "quote": "we will cancel", "confidence": 0.8}] if threat else []}
            if "move to the cloud" in email:
                reply["observations"] = [{"kind": "service_interest", "value": "Cloud migration",
                                          "quote": "move to the cloud", "sale_type": "new_project",
                                          "interest": "high"}]
        elif name == "PromisesReply":
            promised = "by Friday" in email
            reply = {"promises": [{"note": "Send the credit note", "quote": "by Friday", "due": ""}] if promised else []}
        elif name == "BriefingReply":
            said = [{"text": "Stub: where things stand.", "cites": [1]}, {"text": "Stub: cites nothing.", "cites": []}]
            reply = {"where_we_stand": said, "to_raise": [], "hypotheses": []}
        elif name == "FollowUpReply":
            reply = {"subject": "Stub follow-up", "paragraphs": [{"text": "Stub: we are on it.", "cites": [1]}]}
        elif name == "SummaryReply":
            reply = {"summary": "A stub summary of the email."}
        else:
            reply = {"category": "billing" if "invoice" in text.lower() else "support", "confidence": 0.9,
                     "reason": "It mentions an invoice.", "evidence": ["invoice"]}
        self._send(200, {"model": "stub-0601", "usage": {"prompt_tokens": 100, "completion_tokens": 20},
                         "choices": [{"message": {"content": json.dumps(reply)}}]})


HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
