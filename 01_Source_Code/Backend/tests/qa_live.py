"""Opt-in live smoke tests. Synthetic inputs only. No model or audio output logged."""
import io
import sys
import os
import time
from app import observability
from app.ai.embeddings import EmbeddingConfig, embed_texts
from app.ai.extraction import extract_complaint
from app.ai.llm import create_client
from app.ai.prompts import PRACTICE_CATEGORIES
from app.ai.speech import speech_model, speech_voice, synthesize
from app.ai.transcription import transcribe_audio, transcribe_model

def main():
    if observability.public_traces():
        raise RuntimeError("Disable public traces for QA")
    results = {}
    def check(name, fn):
        start = time.monotonic()
        try:
            results[name] = "pass" if fn() else "mismatch"
        except Exception as exc:
            cause = exc.__cause__ or exc
            results[name] = [type(cause).__name__, getattr(cause, "status_code", None),
                             getattr(cause, "code", None)]
        print(name, results[name], round(time.monotonic()-start, 2), flush=True)

    if "--trace-only" not in sys.argv:
        with create_client() as client:
            def intake(message, intent, code):
                draft = extract_complaint(message, client, os.environ["OPENAI_MODEL"],
                                           categories=list(PRACTICE_CATEGORIES))
                return draft.intent == intent and draft.category_code == code
            if "--extra" not in sys.argv:
                check("opener", lambda: intake("I want to report an issue to you", "NEEDS_DETAILS", None))
                check("leak", lambda: intake("Water pipeline leaking near bus stand", "REPORT", "water_leakage"))
                check("irrelevant", lambda: intake("Write a poem about water", "OFF_TOPIC", None))
                check("marathi", lambda: intake("पाण्याची पाईपलाईन फुटली आहे", "REPORT", "water_leakage"))
                cfg = EmbeddingConfig.from_env()
                check("embeddings", lambda: embed_texts(["Broken water pipeline"], client, cfg).shape == (1,cfg.dimensions))
            def speech():
                sound = synthesize("A water pipeline is leaking near the bus stand.",language="en",
                                   client=client,model=speech_model(),voice=speech_voice())
                assert len(sound) > 500
                result = transcribe_audio(sound, filename="sample.mp3",content_type="audio/mpeg",
                                          client=client,model=transcribe_model(),language="en")
                return "water" in result["text"].lower() and "bus" in result["text"].lower()
            if "--extra" not in sys.argv:
                check("speech_roundtrip", speech)
            def vision():
                from scripts.make_evidence_samples import road
                from app.ai.evidence_vision import describe_change
                def jpeg(patched):
                    buf = io.BytesIO()
                    road(5, patched).save(buf, format="JPEG")
                    return buf.getvalue()
                return bool(describe_change(before_jpeg=jpeg(False), after_jpeg=jpeg(True),
                             category="Pothole", client=client, model=os.environ["OPENAI_MODEL"])["changed"])
            def assistant():
                from app.ai.assistant import run_assistant
                class Catalog:
                    def list_categories(self):
                        return {"ok":True,"categories":["Water leakage","Potholes"]}
                result = run_assistant("Please list categories", client, os.environ["OPENAI_MODEL"], Catalog())
                return result.answer and any(t.name=="list_categories" for t in result.tool_results)
            def memory():
                from tests.test_case_memory import historical_case, policy, memory_request
                from app.ai.case_memory import generate_recommendation
                from app.ai.case_retriever import usable
                case = historical_case.__wrapped__()
                assert usable(case, "C003")
                answer = generate_recommendation(memory_request.__wrapped__(),policy.__wrapped__(),[case],
                                                 client,os.environ["OPENAI_MODEL"])
                return all(s.source_id==case.grievance_id for s in answer.steps)
            check("hindi", lambda: intake("पानी की पाइपलाइन फट गई है", "REPORT", "water_leakage"))
            check("mixed", lambda: intake("Water pipeline गळत आहे", "REPORT", "water_leakage"))
            check("vision",vision)
            check("assistant",assistant)
            check("memory",memory)
    def telemetry():
        with observability.trace("qa-check", trace_name="sara-synthetic-qa", input={"sample":1}) as (_, info):
            trace_id = info["trace_id"]
        observability.flush()
        assert trace_id and not info.get("public")
        for _ in range(8):
            time.sleep(2)
            response = observability.get_client().api.observations.get_many(
                trace_id=trace_id, fields="core,basic,trace_context", limit=5)
            if response.data:
                return any(r.trace_id == trace_id and r.name == "qa-check" for r in response.data)
        return False
    check("private_trace", telemetry)
    if any(v != "pass" for v in results.values()):
        raise SystemExit(1)

if __name__ == "__main__":
    main()
