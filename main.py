from env_loader import load_app_env

load_app_env()

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from agent.agentic_workflow import GraphBuilder
from starlette.responses import JSONResponse
import os
from typing import Any
from utils.save_to_document import save_document

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

app = FastAPI(title="WanderPlan Travel Agent")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class QueryRequest(BaseModel):
    query: str


def extract_text_from_output(output: Any) -> str:
    if output is None:
        return ""
    if isinstance(output, str):
        return output
    if isinstance(output, dict):
        if "messages" in output:
            return extract_text_from_output(output["messages"])
        if "content" in output:
            return extract_text_from_output(output["content"])
        if "output" in output:
            return extract_text_from_output(output["output"])
        return str(output)
    if isinstance(output, list):
        for item in reversed(output):
            text = extract_text_from_output(item)
            if text:
                return text
        return ""
    if hasattr(output, "content"):
        return extract_text_from_output(getattr(output, "content"))
    return str(output)


@app.get("/")
async def home():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.post("/query")
async def query_travel_agent(request: QueryRequest):
    try:
        print(request)
        graph = GraphBuilder(model_provider="groq")
        react_app = graph()

        try:
            png_graph = react_app.get_graph().draw_mermaid_png()
            with open("my_graph.png", "wb") as f:
                f.write(png_graph)
            print(f"Graph saved as 'my_graph.png' in {os.getcwd()}")
        except Exception as graph_err:
            print(f"Skipping graph image export: {graph_err}")

        messages = {"messages": [request.query]}
        output = react_app.invoke(messages)
        final_output = extract_text_from_output(output)
        save_document(final_output)

        return {"answer": final_output}
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})
