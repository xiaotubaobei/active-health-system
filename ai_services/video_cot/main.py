"""Real Qwen video assessment. No fabricated fallback assessments."""
from contextlib import asynccontextmanager
import asyncio
import logging
import os
from fastapi import FastAPI, HTTPException
from .assessment import AssessmentInput, evaluate, load_model

logger = logging.getLogger(__name__)
_lock = asyncio.Lock()


@asynccontextmanager
async def lifespan(app):
    if os.getenv("VIDEO_COT_BACKEND", "disabled") == "qwen":
        await asyncio.to_thread(load_model)
    yield


app = FastAPI(title="Video assessment", lifespan=lifespan)


@app.get("/health")
def health():
    return {"service": "video_cot", "backend": os.getenv("VIDEO_COT_BACKEND", "disabled"),
            "model": os.getenv("QWEN_MODEL_PATH", ""), "status": "ok"}


@app.post("/evaluate")
async def assess(body: AssessmentInput):
    if os.getenv("VIDEO_COT_BACKEND", "disabled") != "qwen":
        raise HTTPException(503, "真实视频评估尚未配置")
    async with _lock:
        try:
            return await asyncio.to_thread(evaluate, body)
        except (ValueError, FileNotFoundError) as exc:
            logger.warning("Assessment evidence/output validation failed: %s", exc)
            raise HTTPException(422, str(exc)) from exc
        except Exception as exc:
            logger.exception("Qwen assessment failed")
            raise HTTPException(503, "模型评估失败，请稍后重试；本次未生成评分") from exc
