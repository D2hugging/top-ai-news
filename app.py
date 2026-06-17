import os
import logging
from fastapi import FastAPI, Request, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse
from config import reload_config
from graph_runner import build_graph, notify_discord, is_quota_error

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(message)s",
    level=logging.INFO,
    datefmt="%Y-%m-%d %H:%M:%S"
)

app = FastAPI(title="Hacker Top News")


@app.get("/")
def root():
    return JSONResponse({"status": "ok", "endpoints": ["/v1/news/fetch", "/api/ping"]})


@app.post("/v1/news/fetch")
async def run_task_endpoint(request: Request, background_tasks: BackgroundTasks):
    """api for GitHub Action call"""
    logging.info(f"API /v1/news/fetch called from {request.client.host}")

    secret_token = os.getenv("HF_TOKEN")
    auth_header = request.headers.get("Authorization")
    if secret_token and auth_header != f"Bearer {secret_token}":
        logging.warning("Unauthorized access attempt.")
        raise HTTPException(
            status_code=403, detail="Forbidden: Invalid or missing token.")

    def run_once():
        logging.info("Running the graph once for API call...")
        try:
            graph = build_graph()
            result = graph.invoke({})
            logging.info("Graph execution finished.")
            logging.info(result.get("markdown", "No markdown content generated."))
        except Exception as e:
            # Fail gracefully so the background task doesn't crash the ASGI worker.
            if is_quota_error(e):
                logging.error(f"Run aborted: Gemini quota/429 hit — {e}")
                notify_discord(
                    "⚠️ AI news digest aborted: Gemini API quota exceeded (429). "
                    "The free-tier daily limit was likely reached — try again later."
                )
            else:
                logging.exception("Run failed with an unexpected error")
                notify_discord(f"❌ AI news digest failed: {type(e).__name__}: {e}")

    background_tasks.add_task(run_once)
    return JSONResponse({"status": "accepted", "message": "Task running in background."})


@app.post("/api/reload-config")
def api_reload_config():
    """Reload config.yaml without restarting the app."""
    reload_config()
    logging.info("config.yaml reloaded")
    return JSONResponse({"status": "reloaded"})


@app.get("/api/ping")
def ping():
    """health check"""
    return JSONResponse({"status": "ok", "app": "Hacker Top News"})


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=7860)
