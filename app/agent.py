import json
from .tools import TOOLS, TOOL_SCHEMA
SYSTEM = ("You are TicketPilot, an order support agent. Use the tool for order questions. Ask for the ID if missing. "
 "State only facts from tool results; if not found, say so. Briefly decline unrelated requests. Reply in plain text.")
MAX_ROUNDS = 3

def log(label, data):
    print(f"\n--- {label} ---\n{json.dumps(data, indent=2, default=str)}", flush=True)

def execute(name, raw):
    if name not in TOOLS:
        return {}, {"error": "Unknown tool"}
    try:
        args = json.loads(raw)
        if not isinstance(args, dict) or set(args) != {"order_id"} or not isinstance(args["order_id"], str):
            raise ValueError
    except (ValueError, TypeError):
        return {}, {"error": "Malformed arguments"}
    return args, TOOLS[name](**args)

def run_agent(message, client, model):
    messages = [{"role":"system","content":SYSTEM},{"role":"user","content":message}]
    calls = []
    for turn in range(MAX_ROUNDS + 1):
        res = client.chat.completions.create(model=model, messages=messages, tools=[TOOL_SCHEMA],
            tool_choice="auto" if turn < MAX_ROUNDS else "none")
        log("RAW LLM RESPONSE", res.model_dump())
        msg = res.choices[0].message
        if not msg.tool_calls:
            answer = msg.content or "I couldn't produce an answer. Please try again."
            log("FINAL ANSWER", answer)
            return {"final_answer": answer, "tool_calls": calls,
                    "tool_results": [c["result"] for c in calls], "model": model}
        messages.append({"role":"assistant","content":msg.content or "","tool_calls":[
            {"id":t.id,"type":"function","function":{"name":t.function.name,"arguments":t.function.arguments}} for t in msg.tool_calls]})
        for t in msg.tool_calls:
            args, result = execute(t.function.name, t.function.arguments)
            log("TOOL EXECUTED", {"name":t.function.name,"arguments":args,"result":result})
            tool_msg = {"role":"tool","tool_call_id":t.id,"content":json.dumps(result)}
            log("SENT BACK TO LLM", tool_msg)
            messages.append(tool_msg)
            calls.append({"name":t.function.name,"arguments":args,"result":result,
                          "status":"error" if "error" in result else "success"})
    raise RuntimeError("Tool round limit reached")
