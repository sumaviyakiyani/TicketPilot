import json
from types import SimpleNamespace as NS
import pytest
from app.agent import run_agent, execute

def reply(content=None, calls=None):
    return NS(choices=[NS(message=NS(content=content, tool_calls=calls))], model_dump=lambda: {"content":content})
def call(oid, i="1"):
    return NS(id=i, function=NS(name="lookup_order_status", arguments=json.dumps({"order_id":oid})))
class Fake:
    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []
        self.chat = NS(completions=self)
    def create(self, **kw):
        self.seen.append(json.loads(json.dumps(kw)))
        return self.replies.pop(0)

@pytest.mark.parametrize("oid,found", [("A123",True),("ZZZ9",False)])
def test_round_trip(oid, found, capsys):
    c = Fake(reply(calls=[call(oid)]), reply("done"))
    out = run_agent("status?", c, "m")
    sent = c.seen[1]["messages"][-1]
    assert sent["tool_call_id"] == "1" and json.loads(sent["content"])["found"] is found
    assert out["final_answer"] == "done" and "RAW LLM RESPONSE" in capsys.readouterr().out
def test_multiple_calls():
    c = Fake(reply(calls=[call("A123"), call("B456","2")]), reply("ok"))
    assert len(run_agent("x", c, "m")["tool_results"]) == 2
def test_no_tool():
    assert run_agent("hi", Fake(reply("Hello")), "m")["tool_calls"] == []
@pytest.mark.parametrize("name,raw", [("os_system","{}"), ("lookup_order_status","{bad"), ("lookup_order_status","{}")])
def test_rejects(name, raw): assert "error" in execute(name, raw)[1]
def test_round_limit():
    with pytest.raises(RuntimeError):
        run_agent("x", Fake(*[reply(calls=[call("A123")]) for _ in range(4)]), "m")
