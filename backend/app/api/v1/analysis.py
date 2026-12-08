import json
import time
from fastapi import APIRouter, HTTPException, status
from fastapi.responses import StreamingResponse

from app.models.schemas import (
    ChatRequest,
    ChatResponse,
    DiscoveryRequest,
    DiscoveryResponse,
    FindingFeedbackRequest,
    FindingFeedbackResponse,
    InvestigateResponse,
    ProfileReport,
    ToolExecutionRequest,
    ToolExecutionResponse,
)
from app.services.dataset_store import dataset_store
from app.services.ai_agent import ai_agent
from app.services.discovery_engine import discovery_engine
from app.services.feedback_store import feedback_store
from app.tools.registry import (
    GEMINI_FUNCTION_DECLARATIONS,
    TOOL_MAP,
    execute_tool,
)
from app.tools.profiling import profile_dataset

router = APIRouter()


@router.post("/datasets/{dataset_id}/profile", response_model=ProfileReport)
def profile_dataset_endpoint(dataset_id: str):
    """Executes full profile analysis on the specified dataset."""
    df = dataset_store.get_dataset(dataset_id)
    if df is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dataset with ID '{dataset_id}' not found.",
        )

    metadata = dataset_store.get_metadata(dataset_id)
    filename = metadata["filename"] if metadata else "dataset.csv"

    profile_data = profile_dataset(df)
    
    return ProfileReport(
        dataset_id=dataset_id,
        filename=filename,
        **profile_data,
    )

@router.post("/datasets/{dataset_id}/tools/execute", response_model=ToolExecutionResponse)
def execute_tool_endpoint(dataset_id: str, request: ToolExecutionRequest):
    """Executes a specific analytical tool on a dataset by name with arguments."""
    df = dataset_store.get_dataset(dataset_id)
    if df is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dataset with ID '{dataset_id}' not found.",
        )

    if request.tool_name not in TOOL_MAP:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Tool '{request.tool_name}' is not recognized. Available tools: {list(TOOL_MAP.keys())}",
        )

    start_time = time.perf_counter()
    try:
        result = execute_tool(df, request.tool_name, request.parameters)
        elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
        return ToolExecutionResponse(
            dataset_id=dataset_id,
            tool_name=request.tool_name,
            success=True,
            data=result,
            error=None,
            execution_time_ms=elapsed_ms,
        )
    except Exception as e:
        elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
        return ToolExecutionResponse(
            dataset_id=dataset_id,
            tool_name=request.tool_name,
            success=False,
            data=None,
            error=str(e),
            execution_time_ms=elapsed_ms,
        )

@router.post("/datasets/{dataset_id}/chat", response_model=ChatResponse)
def chat_with_dataset(dataset_id: str, request: ChatRequest):
    """Processes an analytical question using DataPilot's Gemini-driven agent loop."""
    df = dataset_store.get_dataset(dataset_id)
    if df is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dataset with ID '{dataset_id}' not found.",
        )

    try:
        chat_response = ai_agent.chat(dataset_id=dataset_id, question=request.question)
        return chat_response
    except KeyError as ke:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(ke))
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as ex:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"AI Agent error during analysis: {str(ex)}",
        )

@router.post("/datasets/{dataset_id}/investigate", response_model=InvestigateResponse)
def investigate_dataset(dataset_id: str):
    """Runs autonomous investigation across the dataset and synthesizes ranked findings."""
    df = dataset_store.get_dataset(dataset_id)
    if df is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dataset with ID '{dataset_id}' not found.",
        )

    try:
        response = ai_agent.investigate(dataset_id=dataset_id)
        return response
    except KeyError as ke:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(ke))
    except Exception as ex:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error executing investigation: {str(ex)}",
        )

@router.post("/discovery", response_model=DiscoveryResponse)
def discover_dataset_patterns(request: DiscoveryRequest):
    """Executes Questionless Dataset Discovery systematically analyzing statistical relationships."""
    df = dataset_store.get_dataset(request.dataset_id)
    if df is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dataset with ID '{request.dataset_id}' not found.",
        )

    try:
        response = discovery_engine.discover(
            dataset_id=request.dataset_id,
            max_findings=request.max_findings,
        )
        return response
    except KeyError as ke:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(ke))
    except Exception as ex:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error during dataset discovery: {str(ex)}",
        )


@router.post("/discovery/stream")
def discover_dataset_patterns_stream(request: DiscoveryRequest):
    """Streams real-time discovery progress stages and final report via Server-Sent Events (SSE)."""
    df = dataset_store.get_dataset(request.dataset_id)
    if df is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dataset with ID '{request.dataset_id}' not found.",
        )

    def event_generator():
        try:
            for event_name, payload in discovery_engine.discover_stream(
                dataset_id=request.dataset_id,
                max_findings=request.max_findings,
            ):
                yield f"event: {event_name}\ndata: {json.dumps(payload)}\n\n"
        except Exception as ex:
            yield f"event: error\ndata: {json.dumps({'detail': str(ex)})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

@router.post("/datasets/{dataset_id}/discovery", response_model=DiscoveryResponse)
def discover_dataset_by_path(dataset_id: str, max_findings: int = 5):
    """Executes Questionless Dataset Discovery for a specific dataset ID path parameter."""
    df = dataset_store.get_dataset(dataset_id)
    if df is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dataset with ID '{dataset_id}' not found.",
        )

    try:
        response = discovery_engine.discover(
            dataset_id=dataset_id,
            max_findings=max_findings,
        )
        return response
    except KeyError as ke:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(ke))
    except Exception as ex:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error during dataset discovery: {str(ex)}",
        )


@router.post("/discovery/stream")
def discover_dataset_patterns_stream(request: DiscoveryRequest):
    """Streams real-time discovery progress stages and final report via Server-Sent Events (SSE)."""
    df = dataset_store.get_dataset(request.dataset_id)
    if df is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dataset with ID '{request.dataset_id}' not found.",
        )

    def event_generator():
        try:
            for event_name, payload in discovery_engine.discover_stream(
                dataset_id=request.dataset_id,
                max_findings=request.max_findings,
            ):
                yield f"event: {event_name}\ndata: {json.dumps(payload)}\n\n"
        except Exception as ex:
            yield f"event: error\ndata: {json.dumps({'detail': str(ex)})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

@router.get("/tools")
def get_available_tools():
    """Lists all available analytical tools and their Gemini function calling definitions."""
    return {
        "tools": list(TOOL_MAP.keys()),
        "gemini_function_declarations": GEMINI_FUNCTION_DECLARATIONS,
    }


@router.post("/findings/feedback", response_model=FindingFeedbackResponse)
def submit_finding_feedback(request: FindingFeedbackRequest):
    """Records Useful / Not useful feedback for a finding signature to bias future ranking."""
    counts = feedback_store.record_vote(
        finding_type=request.finding_type,
        columns=request.columns,
        vote=request.vote,
        previous_vote=request.previous_vote,
    )
    sig = feedback_store.make_signature(request.finding_type, request.columns)
    bias = feedback_store.get_bias(request.finding_type, request.columns)
    discovery_engine.invalidate_cache()
    return FindingFeedbackResponse(
        signature=sig,
        up=counts["up"],
        down=counts["down"],
        bias=bias,
    )


@router.get("/findings/feedback")
def get_finding_feedback():
    """Returns aggregate finding feedback counts."""
    return {"feedback": feedback_store.list_all()}

